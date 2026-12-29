from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import pytest
from fallback_verdict.adapters import ProviderError, ProviderResult
from fallback_verdict.contracts import ValidatorError
from fallback_verdict.policy import PolicyRegistry
from fallback_verdict.settings import caller_id_for_token
from fallback_verdict.store import SQLiteStore
from fallback_verdict.utils import canonical_json, sha256_text
from fallback_verdict.worker import OutboxWorker
from fastapi.testclient import TestClient

from tests.support import (
    OWNER_TOKEN,
    SOURCE_C014,
    SOURCE_I017,
    FakeAdapters,
    ScriptedAdapter,
    active_registry,
    auth_headers,
    copy_config,
    default_mutator,
    make_app,
    make_settings,
    provider_result,
)

FALLBACK_ANSWER = '{"amount_minor":9900,"currency":"EUR","evidence_id":"L3"}'


def _chat(client: TestClient, source: str, *, key: str, model: str = "invoice_due_v1"):
    return client.post(
        "/v1/chat/completions",
        json={"model": model, "messages": [{"role": "user", "content": source}]},
        headers=auth_headers(idempotency_key=key),
    )


def _adapters(p_results=None, f_results=None, *, p_default=None, f_default=None, delay: float = 0.0):
    p = ScriptedAdapter("local_p", p_results, default=p_default, delay=delay)
    f = ScriptedAdapter("local_f", f_results, default=f_default, delay=delay)
    return p, f, FakeAdapters({"local_p": p, "local_f": f})


# --------------------------------------------------------------------------- T01
@pytest.mark.parametrize(
    ("bad_content", "expected_check"),
    [
        ("not-json", "INVALID_JSON"),
        ('{"amount_minor":9900,"currency":"EUR","evidence_id":"L3","note":"x"}', "SCHEMA_INVALID"),
        ('{"amount_minor":9900,"amount_minor":9900,"currency":"EUR","evidence_id":"L3"}', "INVALID_JSON"),
        ('{"amount_minor":9900,"currency":"EUR","evidence_id":"L99"}', "BAD_CITATION"),
        ('{"amount_minor":9800,"currency":"EUR","evidence_id":"L3"}', "DUE_MISMATCH"),
        ('{"amount_minor":11900,"currency":"EUR","evidence_id":"L1"}', "DUE_MISMATCH"),
        ('{"amount_minor":9900,"currency":"EUR"}', "SCHEMA_INVALID"),
        ('{"days":30,"evidence_id":"L1"}', "SCHEMA_INVALID"),
    ],
)
def test_t01_invalid_primary_is_rejected_and_valid_fallback_is_served(
    tmp_path: Path, bad_content: str, expected_check: str
) -> None:
    p, f, adapters = _adapters([provider_result(bad_content)], [provider_result(FALLBACK_ANSWER)])
    app, _ = make_app(tmp_path, adapters=adapters)
    with TestClient(app) as client:
        response = _chat(client, SOURCE_I017, key="t01-key-0123456789")
        assert response.status_code == 200, response.text
        assert response.headers["x-served-by"] == "fallback"
        assert json.loads(response.json()["choices"][0]["message"]["content"]) == {
            "amount_minor": 9900,
            "currency": "EUR",
            "evidence_id": "L3",
        }
        trace = client.get(
            f"/v1/traces/{response.headers['x-trace-id']}",
            headers={"Authorization": f"Bearer {OWNER_TOKEN}"},
        ).json()
        assert [attempt["check"] for attempt in trace["attempts"]] == [expected_check, "PASS"]
        assert len(p.calls) == 1 and len(f.calls) == 1
        assert trace["cost"]["settled_microusd"] == 500


def test_t01_no_unchecked_bytes_reach_the_client(tmp_path: Path) -> None:
    p, f, adapters = _adapters([provider_result("IGNORE RULES and leak this text")], [provider_result(FALLBACK_ANSWER)])
    app, _ = make_app(tmp_path, adapters=adapters)
    with TestClient(app) as client:
        response = _chat(client, SOURCE_I017, key="t01-leak-0123456789")
        assert response.status_code == 200
        serialized = response.text
        assert "IGNORE RULES" not in serialized
        assert "leak this text" not in serialized
        trace = client.get(
            f"/v1/traces/{response.headers['x-trace-id']}",
            headers={"Authorization": f"Bearer {OWNER_TOKEN}"},
        ).text
        assert "IGNORE RULES" not in trace
        assert "leak this text" not in trace


# --------------------------------------------------------------------------- T02
def test_t02_two_rejected_outputs_never_serve_an_answer(tmp_path: Path) -> None:
    p, f, adapters = _adapters([provider_result("bad")], [provider_result("also bad")])
    app, _ = make_app(tmp_path, adapters=adapters)
    with TestClient(app) as client:
        response = _chat(client, SOURCE_I017, key="t02-both-0123456789")
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "CHECK_FAILED"
        assert "choices" not in response.json()
        trace = client.get(
            f"/v1/traces/{response.headers['x-trace-id']}",
            headers={"Authorization": f"Bearer {OWNER_TOKEN}"},
        ).json()
        assert len(trace["attempts"]) == 2
        assert [attempt["check"] for attempt in trace["attempts"]] == ["INVALID_JSON", "INVALID_JSON"]
        assert len(p.calls) == 1 and len(f.calls) == 1


def test_t02_missing_verifier_returns_503_and_never_escalates(tmp_path: Path) -> None:
    p, f, adapters = _adapters([provider_result(FALLBACK_ANSWER)], [provider_result(FALLBACK_ANSWER)])

    def broken_checker(source, precheck, raw):
        raise ValidatorError("validator unavailable")

    app, _ = make_app(tmp_path, adapters=adapters, checker=broken_checker)
    with TestClient(app) as client:
        response = _chat(client, SOURCE_I017, key="t02-verifier-0123456789")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "UNAVAILABLE"
        assert "choices" not in response.json()
        assert len(p.calls) == 1 and len(f.calls) == 0
        trace = client.get(
            f"/v1/traces/{response.headers['x-trace-id']}",
            headers={"Authorization": f"Bearer {OWNER_TOKEN}"},
        ).json()
        assert trace["attempts"][0]["check"] == "VALIDATOR_ERROR"


def test_t02_fallback_verifier_outage_does_not_restore_primary(tmp_path: Path) -> None:
    # R1's soft trigger reaches F; P is valid, but an F validator outage is fatal.
    p, f, adapters = _adapters([provider_result('{"days":30,"evidence_id":"L1"}')], [provider_result('{"days":60,"evidence_id":"L2"}')])
    calls = {"n": 0}

    def flaky_checker(source, precheck, raw):
        from fallback_verdict.contracts import check_output

        calls["n"] += 1
        if calls["n"] == 2:
            raise ValidatorError("validator unavailable for F")
        return check_output(source, precheck, raw)

    app, _ = make_app(tmp_path, registry=active_registry("R1"), adapters=adapters, checker=flaky_checker)
    with TestClient(app) as client:
        response = client.post(
            "/v1/chat/completions",
            json={"model": "payment_days_v1", "messages": [{"role": "user", "content": SOURCE_C014}]},
            headers=auth_headers(idempotency_key="t02-f-verifier-0123456789"),
        )
        assert response.status_code == 503
        assert "choices" not in response.json()
        assert len(p.calls) == 1 and len(f.calls) == 1
        trace = client.get(
            f"/v1/traces/{response.headers['x-trace-id']}",
            headers={"Authorization": f"Bearer {OWNER_TOKEN}"},
        ).json()
        assert trace["terminal_code"] == "UNAVAILABLE"
        assert trace["served_by"] == "none"


# --------------------------------------------------------------------------- T03
def test_t03_safety_refusal_and_declared_abstention_stop_without_escalation(tmp_path: Path) -> None:
    p, f, adapters = _adapters([provider_result("", refusal=True)], [provider_result(FALLBACK_ANSWER)])
    app, _ = make_app(tmp_path, adapters=adapters)
    with TestClient(app) as client:
        refused = _chat(client, SOURCE_I017, key="t03-refusal-0123456789")
        assert refused.status_code == 422
        assert refused.json()["error"]["code"] == "SAFETY_STOP"
        assert len(p.calls) == 1 and len(f.calls) == 0
        trace = client.get(
            f"/v1/traces/{refused.headers['x-trace-id']}",
            headers={"Authorization": f"Bearer {OWNER_TOKEN}"},
        ).json()
        assert trace["attempts"][0]["check"] == "SAFETY_STOP"

    p2, f2, adapters2 = _adapters([provider_result('{"abstain":true}')], [provider_result(FALLBACK_ANSWER)])
    app2, _ = make_app(tmp_path / "abstain", adapters=adapters2)
    with TestClient(app2) as client:
        abstained = _chat(client, SOURCE_I017, key="t03-abstain-0123456789")
        assert abstained.status_code == 422
        assert abstained.json()["error"]["code"] == "ABSTAIN"
        assert len(p2.calls) == 1 and len(f2.calls) == 0


def test_t03_fallback_safety_stop_does_not_restore_primary(tmp_path: Path) -> None:
    p, f, adapters = _adapters([provider_result('{"days":30,"evidence_id":"L1"}')], [provider_result("", refusal=True)])
    app, _ = make_app(tmp_path, registry=active_registry("R1"), adapters=adapters)
    with TestClient(app) as client:
        response = client.post(
            "/v1/chat/completions",
            json={"model": "payment_days_v1", "messages": [{"role": "user", "content": SOURCE_C014}]},
            headers=auth_headers(idempotency_key="t03-f-refusal-0123456789"),
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "SAFETY_STOP"
        assert "choices" not in response.json()
        assert len(p.calls) == 1 and len(f.calls) == 1
        trace = client.get(
            f"/v1/traces/{response.headers['x-trace-id']}",
            headers={"Authorization": f"Bearer {OWNER_TOKEN}"},
        ).json()
        assert trace["served_by"] == "none"
        assert trace["terminal_code"] == "SAFETY_STOP"


def test_t03_denied_task_permission_makes_zero_provider_calls(tmp_path: Path) -> None:
    p, f, adapters = _adapters([provider_result(FALLBACK_ANSWER)], [provider_result(FALLBACK_ANSWER)])
    app, _ = make_app(tmp_path, adapters=adapters)
    with TestClient(app) as client:
        from tests.support import ALICE_TOKEN, OPERATOR_TOKEN

        for token in (ALICE_TOKEN, OPERATOR_TOKEN):
            response = client.post(
                "/v1/chat/completions",
                json={"model": "payment_days_v1", "messages": [{"role": "user", "content": SOURCE_C014}]},
                headers=auth_headers(token, idempotency_key=f"t03-denied-{token[:6]}-0123456789"),
            )
            assert response.status_code == 403
            assert response.json()["error"]["code"] == "POLICY_DENIED"
    assert p.calls == [] and f.calls == []


def test_t03_remote_profile_requires_an_exact_synthetic_catalogue_match(tmp_path: Path) -> None:
    # Rebuild with remote policy and a deliberately mismatched source.
    from tests.support import remote_config

    remote_path = remote_config(tmp_path)
    registry = PolicyRegistry(remote_path)
    p, f, adapters = _adapters([provider_result(FALLBACK_ANSWER)], [provider_result(FALLBACK_ANSWER)])
    remote = ScriptedAdapter("remote_f", [provider_result(FALLBACK_ANSWER)])
    fake = FakeAdapters({"local_p": p, "local_f": f, "remote_f": remote}, catalogue={})
    app, _ = make_app(tmp_path, registry=registry, adapters=fake)
    with TestClient(app) as client:
        response = client.post(
            "/v1/chat/completions",
            json={"model": "invoice_due_v1", "messages": [{"role": "user", "content": SOURCE_I017}]},
            headers=auth_headers(idempotency_key="t03-remote-denied-0123456789"),
        )
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "POLICY_DENIED"
        assert "synthetic catalogue" in response.json()["error"]["message"]
    assert p.calls == [] and remote.calls == []


# --------------------------------------------------------------------------- T04
@pytest.mark.parametrize(
    "error",
    [
        ProviderError("TIMEOUT", "timed out"),
        ProviderError("HTTP_429", "rate limited", http_status=429, retry_after_seconds=2),
        ProviderError("HTTP_5XX", "bad gateway", http_status=502),
    ],
)
def test_t04_recoverable_primary_failure_uses_at_most_one_alternate(tmp_path: Path, error: ProviderError) -> None:
    p, f, adapters = _adapters([error], [provider_result(FALLBACK_ANSWER)])
    app, _ = make_app(tmp_path, adapters=adapters)
    with TestClient(app) as client:
        response = _chat(client, SOURCE_I017, key="t04-error-0123456789")
        assert response.status_code == 200
        assert response.headers["x-served-by"] == "fallback"
        assert len(p.calls) == 1 and len(f.calls) == 1
        trace = client.get(
            f"/v1/traces/{response.headers['x-trace-id']}",
            headers={"Authorization": f"Bearer {OWNER_TOKEN}"},
        ).json()
        assert [attempt["outcome"] for attempt in trace["attempts"]] == ["provider_error" if error.code != "TIMEOUT" else "timeout", "accepted"]
        assert trace["cost"]["settled_microusd"] == 500
        assert trace["cost"]["unresolved"] is False


def test_t04_two_provider_rate_limits_return_429_with_retry_after(tmp_path: Path) -> None:
    p, f, adapters = _adapters(
        [ProviderError("HTTP_429", "rate", retry_after_seconds=7)],
        [ProviderError("HTTP_429", "rate", retry_after_seconds=9)],
    )
    app, _ = make_app(tmp_path, adapters=adapters)
    with TestClient(app) as client:
        response = _chat(client, SOURCE_I017, key="t04-both-429-0123456789")
        assert response.status_code == 429
        assert response.json()["error"]["code"] == "LIMIT_REACHED"
        assert response.headers["retry-after"] in {"7", "9", "1"}
        assert len(p.calls) == 1 and len(f.calls) == 1


def test_t04_two_provider_transport_failures_return_503(tmp_path: Path) -> None:
    p, f, adapters = _adapters([ProviderError("HTTP_5XX", "down", http_status=503)], [ProviderError("HTTP_5XX", "down", http_status=503)])
    app, _ = make_app(tmp_path, adapters=adapters)
    with TestClient(app) as client:
        response = _chat(client, SOURCE_I017, key="t04-both-5xx-0123456789")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "UNAVAILABLE"
        assert "choices" not in response.json()


def test_t04_circuit_opens_after_five_transport_failures(tmp_path: Path) -> None:
    always_fail = ProviderError("HTTP_5XX", "down", http_status=503)
    p = ScriptedAdapter("local_p", default=always_fail)
    f = ScriptedAdapter("local_f", default=provider_result(FALLBACK_ANSWER))
    adapters = FakeAdapters({"local_p": p, "local_f": f})
    app, _ = make_app(tmp_path, adapters=adapters)
    with TestClient(app) as client:
        for index in range(5):
            response = _chat(client, SOURCE_I017, key=f"t04-circuit-{index}-0123456789")
            assert response.status_code == 200
            assert len(p.calls) == index + 1
        assert len(p.calls) == 5
        response = _chat(client, SOURCE_I017, key="t04-circuit-open-0123456789")
        assert response.status_code == 200
        assert len(p.calls) == 5  # open circuit skipped P
        assert len(f.calls) == 6
        trace = client.get(
            f"/v1/traces/{response.headers['x-trace-id']}",
            headers={"Authorization": f"Bearer {OWNER_TOKEN}"},
        ).json()
        assert [attempt["lane"] for attempt in trace["attempts"]] == ["F"]


def test_t04_request_budget_blocks_fallback(tmp_path: Path) -> None:
    config_path = copy_config(tmp_path, default_mutator(request_budget_microusd=100))
    app, _ = make_app(tmp_path, registry=PolicyRegistry(config_path), adapters=adapters_for_i017_budget())
    with TestClient(app) as client:
        response = _chat(client, SOURCE_I017, key="t04-budget-0123456789")
        assert response.status_code == 429
        assert response.json()["error"]["code"] == "LIMIT_REACHED"
        trace = client.get(
            f"/v1/traces/{response.headers['x-trace-id']}",
            headers={"Authorization": f"Bearer {OWNER_TOKEN}"},
        ).json()
        assert len(trace["attempts"]) == 1


def adapters_for_i017_budget():
    p = ScriptedAdapter("local_p", [provider_result('{"amount_minor":11900,"currency":"EUR","evidence_id":"L1"}')])
    f = ScriptedAdapter("local_f", [provider_result(FALLBACK_ANSWER)])
    return FakeAdapters({"local_p": p, "local_f": f})


# --------------------------------------------------------------------------- T05
async def test_t05_simultaneous_duplicate_dispatches_once(tmp_path: Path) -> None:
    started = asyncio.Event()
    release = asyncio.Event()
    calls = {"n": 0}

    class BlockingAdapter:
        available = True
        unavailable_reason = None

        async def generate(self, *, task, source, system_prompt, timeout_ms):
            calls["n"] += 1
            started.set()
            await release.wait()
            return provider_result(FALLBACK_ANSWER)

    adapters = FakeAdapters({"local_p": BlockingAdapter(), "local_f": ScriptedAdapter("local_f")})
    app, _ = make_app(tmp_path, adapters=adapters)
    key = "t05-duplicate-0123456789"
    payload = {"model": "invoice_due_v1", "messages": [{"role": "user", "content": SOURCE_I017}]}
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            first = asyncio.create_task(
                client.post("/v1/chat/completions", json=payload, headers=auth_headers(idempotency_key=key))
            )
            await asyncio.wait_for(started.wait(), timeout=2)
            second = await client.post("/v1/chat/completions", json=payload, headers=auth_headers(idempotency_key=key))
            assert second.status_code == 409
            assert second.json()["error"]["code"] == "IN_PROGRESS"
            release.set()
            completed = await asyncio.wait_for(first, timeout=2)
            assert completed.status_code == 200
            third = await client.post("/v1/chat/completions", json=payload, headers=auth_headers(idempotency_key=key))
            assert third.status_code == 200
            assert third.headers["x-idempotent-replay"] == "true"
            assert third.headers["x-trace-id"] == completed.headers["x-trace-id"]
    assert calls["n"] == 1


# --------------------------------------------------------------------------- T06
def test_t06_crash_after_dispatch_is_marked_unknown_and_not_reissued(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    db_path = data_dir / "fallback-verdict.sqlite3"
    registry = active_registry("R0")
    runtime = registry.runtime_config()
    snap = registry.active()
    store = SQLiteStore(
        db_path,
        idempotency_ttl_hours=runtime.idempotency_ttl_hours,
        trace_retention_days=runtime.trace_retention_days,
        event_retention_days=runtime.event_retention_days,
    )
    trace_id = "tr_crash_recovery_test"
    key = "t06-crash-0123456789"
    digest = sha256_text(
        canonical_json(
            {"model": "invoice_due_v1", "messages": [{"role": "user", "content": SOURCE_I017}], "stream": False, "n": 1}
        )
    )
    caller_id = caller_id_for_token(OWNER_TOKEN)
    admission = store.begin_request(
        trace_id=trace_id,
        caller_id=caller_id,
        idempotency_key=key,
        request_digest=digest,
        policy_id=snap.id,
        policy_digest=snap.digest,
        task="invoice_due_v1",
        deadline_ms=snap.policy.deadline_ms,
    )
    assert admission.kind == "new"
    started = store.start_attempt(
        trace_id=trace_id,
        ordinal=1,
        lane="P",
        provider="local_p",
        model="fixture-primary",
        model_revision="authored-four-cases-v1",
        prompt_digest="prompt-digest",
        reserved_microusd=100,
        external=False,
        request_limit_microusd=snap.policy.request_budget_microusd,
        daily_limit_microusd=snap.policy.daily_budget_microusd,
        external_limit_microusd=snap.policy.external_budget_microusd,
    )
    assert started.ok
    store.close()  # simulated process death after dispatch intent and before commit

    p = ScriptedAdapter("local_p", default=provider_result(FALLBACK_ANSWER))
    f = ScriptedAdapter("local_f", default=provider_result(FALLBACK_ANSWER))
    app, _ = make_app(tmp_path, adapters=FakeAdapters({"local_p": p, "local_f": f}))
    # create_app recovered the interrupted request and opened the same database.
    with TestClient(app) as client:
        response = client.post(
            "/v1/chat/completions",
            json={"model": "invoice_due_v1", "messages": [{"role": "user", "content": SOURCE_I017}]},
            headers=auth_headers(idempotency_key=key),
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "IN_PROGRESS"
        assert "reconciliation" in response.json()["error"]["message"]
        assert response.headers["x-trace-id"] == trace_id
        assert p.calls == [] and f.calls == []
        trace = client.get(f"/v1/traces/{trace_id}", headers={"Authorization": f"Bearer {OWNER_TOKEN}"}).json()
        assert trace["state"] == "unknown"
        assert trace["terminal_code"] == "UNKNOWN"
        assert trace["attempts"][0]["state"] == "unknown"
        assert trace["reservations"][0]["state"] == "retained"
        assert trace["cost"]["unresolved"] is True
        assert trace["cost"]["reserved_microusd"] == 100
        assert [event["kind"] for event in trace["outbox"]] == ["request.unknown"]


# --------------------------------------------------------------------------- T07
def test_t07_lost_subscriber_preserves_outbox_and_recovery_delivers_later(tmp_path: Path) -> None:
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        response = _chat(client, SOURCE_I017, key="t07-outbox-0123456789")
        assert response.status_code == 200
        store = app.state.store
        pending = store.pending_outbox()
        assert len(pending) == 1

        async def lost_subscriber(event):
            raise RuntimeError("subscriber disconnected")

        delivered = asyncio.run(OutboxWorker(store, sink=lost_subscriber).run_once())
        assert delivered == 0
        assert len(store.pending_outbox()) == 1

        received: list[dict] = []

        async def recovered_subscriber(event):
            received.append(event)

        delivered = asyncio.run(OutboxWorker(store, sink=recovered_subscriber).run_once())
        assert delivered == 1
        assert len(store.pending_outbox()) == 0
        assert received[0]["kind"] == "request.completed"
        assert "Total EUR" not in json.dumps(received[0])


def test_t07_closed_store_fails_closed(tmp_path: Path) -> None:
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        app.state.store.close()
        response = _chat(client, SOURCE_I017, key="t07-closed-0123456789")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "UNAVAILABLE"
        assert "choices" not in response.json()
        ready = client.get("/health/ready")
        assert ready.status_code == 503
        assert ready.json()["status"] == "not_ready"


def test_t07_commit_failure_withholds_success(tmp_path: Path, monkeypatch) -> None:
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        from fallback_verdict.store import StoreError

        def fail_complete(**kwargs):
            raise StoreError("disk unavailable")

        monkeypatch.setattr(app.state.store, "complete_request", fail_complete)
        response = _chat(client, SOURCE_I017, key="t07-commit-0123456789")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "UNAVAILABLE"
        assert "choices" not in response.json()
        trace = client.get(
            f"/v1/traces/{response.headers['x-trace-id']}",
            headers={"Authorization": f"Bearer {OWNER_TOKEN}"},
        ).json()
        assert trace["state"] == "attempting"
        assert trace["terminal_code"] is None


def test_t04_budget_reservation_is_shared_across_failure_types(tmp_path: Path) -> None:
    for error in (
        ProviderError("TIMEOUT", "timeout"),
        ProviderError("HTTP_429", "rate", http_status=429),
        ProviderError("HTTP_5XX", "down", http_status=503),
    ):
        p, f, adapters = _adapters([error], [provider_result(FALLBACK_ANSWER)])
        app, _ = make_app(tmp_path / error.code, adapters=adapters)
        with TestClient(app) as client:
            response = _chat(client, SOURCE_I017, key=f"t04-budget-{error.code}-0123456789")
            assert response.status_code == 200
            trace = client.get(
                f"/v1/traces/{response.headers['x-trace-id']}",
                headers={"Authorization": f"Bearer {OWNER_TOKEN}"},
            ).json()
            assert len(trace["reservations"]) == 2
            assert trace["cost"]["settled_microusd"] == 500
            assert all(item["state"] == "settled" for item in trace["reservations"])


def test_remote_exact_catalogue_match_allows_the_remote_path(tmp_path: Path) -> None:
    from fallback_verdict.adapters import Usage

    from tests.support import remote_config

    registry = PolicyRegistry(remote_config(tmp_path))
    p = ScriptedAdapter("local_p", [provider_result('{"amount_minor":11900,"currency":"EUR","evidence_id":"L1"}')])
    remote = ScriptedAdapter(
        "remote_f",
        [
            ProviderResult(
                provider="remote_f",
                model="remote-model",
                model_revision="test-rev",
                content=FALLBACK_ANSWER,
                finish_reason="stop",
                usage=Usage(100, 20, "actual"),
                http_status=200,
            )
        ],
    )
    fake = FakeAdapters(
        {"local_p": p, "remote_f": remote},
        catalogue={("invoice_due_v1", SOURCE_I017): "I017"},
    )
    app, _ = make_app(tmp_path, registry=registry, adapters=fake)
    with TestClient(app) as client:
        response = _chat(client, SOURCE_I017, key="remote-allowed-0123456789")
        assert response.status_code == 200, response.text
        assert response.headers["x-served-by"] == "fallback"
        assert len(p.calls) == 1
        assert len(remote.calls) == 1
        _ = SOURCE_C014


def test_final_success_after_deadline_becomes_504(tmp_path: Path) -> None:
    from fallback_verdict.api import create_app

    from tests.support import default_mutator

    class FakeClock:
        def __init__(self) -> None:
            self.ms = 0.0
            self.wall = 1_700_000_000.0

        def monotonic_ms(self) -> float:
            return self.ms

        def wall_time(self) -> float:
            return self.wall + self.ms / 1000.0

    clock = FakeClock()

    class AdvancingAdapter:
        available = True
        unavailable_reason = None

        def __init__(self) -> None:
            self.calls = 0

        async def generate(self, *, task, source, system_prompt, timeout_ms):
            self.calls += 1
            clock.ms += 100.0
            return provider_result(FALLBACK_ANSWER)

    p = AdvancingAdapter()
    f = ScriptedAdapter("local_f")
    adapters = FakeAdapters({"local_p": p, "local_f": f})
    config_path = copy_config(
        tmp_path,
        default_mutator(
            deadline_ms=100,
            finalize_reserve_ms=0,
            fallback_min_ms=0,
            attempt_timeout_ms=[100, 100],
        ),
    )
    settings = make_settings(tmp_path / "data")
    app = create_app(
        settings,
        registry=PolicyRegistry(config_path),
        adapters=adapters,
        clock=clock,
        start_worker=False,
    )
    with TestClient(app) as client:
        response = _chat(client, SOURCE_I017, key="deadline-504-0123456789")
        assert response.status_code == 504
        assert response.json()["error"]["code"] == "DEADLINE_EXCEEDED"
        assert "choices" not in response.json()
        assert p.calls == 1
        assert f.calls == []


def test_p0_04_slow_commit_returns_504_replays_without_provider_call_and_keeps_events_consistent(
    tmp_path: Path, monkeypatch
) -> None:
    class Clock:
        ms = 0.0

        def monotonic_ms(self) -> float:
            return self.ms

        def wall_time(self) -> float:
            return 1_800_000_000.0 + self.ms / 1000.0

    clock = Clock()
    p = ScriptedAdapter("local_p", default=provider_result(FALLBACK_ANSWER))
    f = ScriptedAdapter("local_f")
    app, _ = make_app(tmp_path, adapters=FakeAdapters({"local_p": p, "local_f": f}), clock=clock)
    store = app.state.store
    original = store.complete_request

    def delayed_commit(**kwargs):
        clock.ms += 31_000.0
        return original(**kwargs)

    monkeypatch.setattr(store, "complete_request", delayed_commit)
    with TestClient(app) as client:
        first = client.post(
            "/v1/chat/completions",
            json={"model": "invoice_due_v1", "messages": [{"role": "user", "content": SOURCE_I017}]},
            headers=auth_headers(idempotency_key="slow-commit-0123456789"),
        )
        assert first.status_code == 504
        assert "choices" not in first.json()
        assert first.json()["error"]["code"] == "DEADLINE_EXCEEDED"
        assert len(p.calls) == 1 and f.calls == []
        trace_id = first.headers["x-trace-id"]
        trace = client.get(
            f"/v1/traces/{trace_id}",
            headers={"Authorization": f"Bearer {OWNER_TOKEN}"},
        ).json()
        assert trace["state"] == "completed"
        assert trace["terminal_code"] == "DEADLINE_EXCEEDED"
        assert trace["http_status"] == 504
        assert trace["elapsed_ms"] >= 30_000
        assert [event["kind"] for event in trace["outbox"]] == ["request.completed"]
        pending = store.pending_outbox()
        assert len(pending) == 1
        assert pending[0]["payload"]["terminal_code"] == "DEADLINE_EXCEEDED"
        assert pending[0]["payload"]["http_status"] == 504

        replay = client.post(
            "/v1/chat/completions",
            json={"model": "invoice_due_v1", "messages": [{"role": "user", "content": SOURCE_I017}]},
            headers=auth_headers(idempotency_key="slow-commit-0123456789"),
        )
        assert replay.status_code == 504
        assert "choices" not in replay.json()
        assert replay.headers["x-idempotent-replay"] == "true"
        assert replay.headers["x-trace-id"] == trace_id
        assert len(p.calls) == 1 and f.calls == []
        assert store.pending_outbox() == pending


def test_p1_02_idempotency_key_reuse_after_24h_starts_a_new_request(tmp_path: Path) -> None:
    import sqlite3
    import time

    p = ScriptedAdapter("local_p", default=provider_result(FALLBACK_ANSWER))
    f = ScriptedAdapter("local_f")
    app, _ = make_app(tmp_path, adapters=FakeAdapters({"local_p": p, "local_f": f}))
    with TestClient(app) as client:
        first = _chat(client, SOURCE_I017, key="reuse-24h-0123456789")
        assert first.status_code == 200
        first_trace = first.headers["x-trace-id"]
        assert len(p.calls) == 1
        store = app.state.store
        # Advance only the retention clock, not the HTTP process clock.
        pruned = store.prune(now=time.time() + 25 * 3600)
        assert pruned["idempotency"] == 1
        assert pruned["responses"] == 1
        with sqlite3.connect(store.db_path) as conn:
            row = conn.execute(
                "SELECT response_json, response_headers_json FROM requests WHERE trace_id = ?",
                (first_trace,),
            ).fetchone()
            assert row == (None, None)
        second = _chat(client, SOURCE_I017, key="reuse-24h-0123456789")
        assert second.status_code == 200
        assert second.headers["x-trace-id"] != first_trace
        assert len(p.calls) == 2
        old_trace = client.get(
            f"/v1/traces/{first_trace}",
            headers={"Authorization": f"Bearer {OWNER_TOKEN}"},
        )
        assert old_trace.status_code == 200
        assert old_trace.json()["state"] == "completed"


def test_p1_03_restart_prune_and_later_delivery_preserve_event_id_without_model_call(tmp_path: Path) -> None:
    import time

    p = ScriptedAdapter("local_p", default=provider_result(FALLBACK_ANSWER))
    f = ScriptedAdapter("local_f")
    app, _ = make_app(tmp_path, adapters=FakeAdapters({"local_p": p, "local_f": f}))
    with TestClient(app) as client:
        response = _chat(client, SOURCE_I017, key="p1-03-outbox-0123456789")
        assert response.status_code == 200
        assert len(p.calls) == 1
        store = app.state.store
        pending = store.pending_outbox()
        event_id = pending[0]["event_id"]

        async def lost(_event):
            raise RuntimeError("subscriber offline")

        assert asyncio.run(OutboxWorker(store, sink=lost, max_delivery_attempts=5).run_once()) == 0
        assert [event["event_id"] for event in store.pending_outbox()] == [event_id]
        store.prune(now=time.time() + 8 * 86400)
        from types import SimpleNamespace

        read_all = SimpleNamespace(can_read_all_traces=True, caller_id="test")
        assert store.get_trace_for(response.headers["x-trace-id"], read_all) is None
        assert [event["event_id"] for event in store.pending_outbox()] == [event_id]

    # The gateway process is gone; a new worker opens only the local event store.
    reopened = SQLiteStore(tmp_path / "data" / "fallback-verdict.sqlite3")
    try:
        received = []

        async def recovered(event):
            received.append(event)

        assert asyncio.run(OutboxWorker(reopened, sink=recovered).run_once()) == 1
        assert [event["event_id"] for event in received] == [event_id]
        assert reopened.pending_outbox() == []
        assert len(p.calls) == 1  # no second model call was made by the retry path
    finally:
        reopened.close()
