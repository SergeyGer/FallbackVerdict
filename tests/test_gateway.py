from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.support import (
    ALICE_TOKEN,
    OPERATOR_TOKEN,
    OWNER_TOKEN,
    SOURCE_C014,
    SOURCE_C021,
    SOURCE_I017,
    SOURCE_I044,
    active_registry,
    auth_headers,
    make_app,
)

IDEM = "idem-key-0123456789"


def _chat(client: TestClient, source: str, model: str = "invoice_due_v1", *, headers: dict | None = None, key: str = IDEM):
    return client.post(
        "/v1/chat/completions",
        json={"model": model, "messages": [{"role": "user", "content": source}]},
        headers=headers or auth_headers(idempotency_key=key),
    )


def _trace(client: TestClient, trace_id: str, token: str = OWNER_TOKEN):
    return client.get(f"/v1/traces/{trace_id}", headers={"Authorization": f"Bearer {token}"})


def test_live_and_ready_health(tmp_path: Path) -> None:
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        live = client.get("/health/live")
        ready = client.get("/health/ready")
        assert live.status_code == 200
        assert live.json() == {"status": "alive"}
        assert ready.status_code == 200
        body = ready.json()
        assert body["status"] == "ready"
        assert body["checks"]["policy"]["id"] == "R0"
        assert body["checks"]["storage"]["ok"] is True
        assert body["checks"]["adapters"]["ok"] is True


def test_success_response_is_openai_style_and_after_commit(tmp_path: Path) -> None:
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        response = _chat(client, SOURCE_I017)
        assert response.status_code == 200
        body = response.json()
        assert body["object"] == "chat.completion"
        assert body["model"] == "invoice_due_v1"
        assert body["id"].startswith("chatcmpl-")
        assert len(body["choices"]) == 1
        assert body["choices"][0]["finish_reason"] == "stop"
        assert body["choices"][0]["message"]["role"] == "assistant"
        assert json.loads(body["choices"][0]["message"]["content"]) == {
            "amount_minor": 9900,
            "currency": "EUR",
            "evidence_id": "L3",
        }
        trace_id = response.headers["x-trace-id"]
        assert response.headers["x-policy-version"] == "R0"
        assert response.headers["x-served-by"] == "fallback"
        assert response.headers["x-policy-digest"].startswith("sha256:")
        trace = _trace(client, trace_id).json()
        assert trace["trace_id"] == trace_id
        assert trace["state"] == "completed"
        assert trace["terminal_code"] == "ANSWER"
        assert trace["reason_code"] == "FALLBACK_ACCEPTED"
        assert [attempt["lane"] for attempt in trace["attempts"]] == ["P", "F"]
        assert [attempt["check"] for attempt in trace["attempts"]] == ["DUE_MISMATCH", "PASS"]
        assert trace["cost"]["settled_microusd"] == 500
        assert trace["cost"]["unresolved"] is False
        assert trace["outbox"] and trace["outbox"][0]["delivered_at"] is None


def test_trace_is_redacted(tmp_path: Path) -> None:
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        response = _chat(client, SOURCE_I017)
        trace = _trace(client, response.headers["x-trace-id"]).json()
        serialized = json.dumps(trace)
        for forbidden in ("Total EUR 119.00", "L1 Total", "L3 Amount due", "amount_minor", "9900", OWNER_TOKEN, "Idempotency-Key", "idem-key"):
            assert forbidden not in serialized
        assert "source" not in trace
        assert "response" not in trace
        assert all("answer" not in attempt for attempt in trace["attempts"])


def test_r0_serves_primary_and_r1_replaces_it(tmp_path: Path) -> None:
    app_r0, _ = make_app(tmp_path / "r0")
    app_r1, _ = make_app(tmp_path / "r1", registry=active_registry("R1"))
    with TestClient(app_r0) as client:
        r0 = _chat(client, SOURCE_C014, model="payment_days_v1", key="idem-c014-r0-0123456789")
        assert r0.status_code == 200
        assert r0.headers["x-served-by"] == "primary"
        assert json.loads(r0.json()["choices"][0]["message"]["content"]) == {"days": 30, "evidence_id": "L1"}
    with TestClient(app_r1) as client:
        r1 = _chat(client, SOURCE_C014, model="payment_days_v1", key="idem-c014-r1-0123456789")
        assert r1.status_code == 200
        assert r1.headers["x-served-by"] == "fallback"
        # The runtime check accepts 60 days from L2; only the independent label
        # can call this wrong. The gateway must serve it and let CI block it.
        assert json.loads(r1.json()["choices"][0]["message"]["content"]) == {"days": 60, "evidence_id": "L2"}
        trace = _trace(client, r1.headers["x-trace-id"]).json()
        assert trace["reason_code"] == "FALLBACK_ACCEPTED"
        assert [attempt["check"] for attempt in trace["attempts"]] == ["PASS", "PASS"]
        assert trace["cost"]["settled_microusd"] == 500

        c021 = _chat(client, SOURCE_C021, model="payment_days_v1", key="idem-c021-r1-0123456789")
        assert c021.status_code == 200
        assert c021.headers["x-served-by"] == "fallback"
        assert json.loads(c021.json()["choices"][0]["message"]["content"]) == {"days": 14, "evidence_id": "L1"}


def test_both_rejected_returns_422_without_content(tmp_path: Path) -> None:
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        response = _chat(client, SOURCE_I044)
        assert response.status_code == 422
        body = response.json()
        assert body["error"]["code"] == "CHECK_FAILED"
        assert "choices" not in body
        assert "content" not in json.dumps(body["error"])
        trace = _trace(client, response.headers["x-trace-id"]).json()
        assert trace["terminal_code"] == "CHECK_FAILED"
        assert trace["reason_code"] == "BOTH_REJECTED"
        assert [attempt["check"] for attempt in trace["attempts"]] == ["DUE_MISMATCH", "DUE_MISMATCH"]


def test_precheck_abstains_before_dispatch(tmp_path: Path) -> None:
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        no_duration = _chat(
            client,
            "L1 Payment is due on receipt.",
            model="payment_days_v1",
            key="idem-no-duration-0123456789",
        )
        assert no_duration.status_code == 422
        assert no_duration.json()["error"]["code"] == "ABSTAIN"
        trace = _trace(client, no_duration.headers["x-trace-id"]).json()
        assert trace["attempts"] == []
        assert trace["reason_code"] == "NO_DURATION"
        assert trace["cost"]["settled_microusd"] == 0

        conflict = _chat(
            client,
            "L1 Total EUR 100.00\nL2 Paid EUR 20.00\nL3 Amount due EUR 90.00",
            model="invoice_due_v1",
            key="idem-conflict-0123456789",
        )
        assert conflict.status_code == 422
        trace = _trace(client, conflict.headers["x-trace-id"]).json()
        assert trace["attempts"] == []
        assert trace["reason_code"] == "INCONSISTENT_ARITHMETIC"


def test_auth_is_required_and_takes_precedence(tmp_path: Path) -> None:
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        no_auth = client.post(
            "/v1/chat/completions",
            json={"model": "invoice_due_v1", "messages": [{"role": "user", "content": SOURCE_I017}]},
        )
        assert no_auth.status_code == 401
        assert no_auth.headers["www-authenticate"] == "Bearer"
        assert no_auth.json()["error"]["code"] == "UNAUTHENTICATED"
        assert no_auth.headers["x-served-by"] == "none"
        wrong = client.post(
            "/v1/chat/completions",
            json={"model": "invoice_due_v1", "messages": [{"role": "user", "content": SOURCE_I017}]},
            headers={"Authorization": "Bearer wrong-token-0123456789", "Idempotency-Key": IDEM},
        )
        assert wrong.status_code == 401
        missing_idem = client.post(
            "/v1/chat/completions",
            json={"model": "invoice_due_v1", "messages": [{"role": "user", "content": SOURCE_I017}]},
            headers=auth_headers(),
        )
        assert missing_idem.status_code == 400
        assert "Idempotency-Key" in missing_idem.json()["error"]["message"]


def test_task_permissions_and_operator_are_enforced(tmp_path: Path) -> None:
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        alice_allowed = _chat(
            client,
            SOURCE_I017,
            model="invoice_due_v1",
            headers=auth_headers(ALICE_TOKEN, idempotency_key="idem-alice-ok-0123456789"),
            key="idem-alice-ok-0123456789",
        )
        assert alice_allowed.status_code == 200
        alice_denied = _chat(
            client,
            SOURCE_C014,
            model="payment_days_v1",
            headers=auth_headers(ALICE_TOKEN, idempotency_key="idem-alice-no-0123456789"),
            key="idem-alice-no-0123456789",
        )
        assert alice_denied.status_code == 403
        assert alice_denied.json()["error"]["code"] == "POLICY_DENIED"
        assert alice_denied.headers["x-policy-version"] == "R0"
        operator = _chat(
            client,
            SOURCE_C014,
            model="payment_days_v1",
            headers=auth_headers(OPERATOR_TOKEN, idempotency_key="idem-op-no-0123456789"),
            key="idem-op-no-0123456789",
        )
        assert operator.status_code == 403
        assert operator.json()["error"]["code"] == "POLICY_DENIED"


def test_cross_tenant_traces_are_hidden_but_operators_can_read(tmp_path: Path) -> None:
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        first = _chat(client, SOURCE_I017, key="idem-owner-trace-0123456789")
        trace_id = first.headers["x-trace-id"]
        assert _trace(client, trace_id, OWNER_TOKEN).status_code == 200
        assert _trace(client, trace_id, OPERATOR_TOKEN).status_code == 200
        assert _trace(client, trace_id, ALICE_TOKEN).status_code == 404
        assert _trace(client, trace_id, "not-a-token").status_code == 401
        assert _trace(client, "tr_does_not_exist", OWNER_TOKEN).status_code == 404


@pytest.mark.parametrize(
    ("payload", "expected_fragment"),
    [
        ({"model": "invoice_due_v1", "messages": [{"role": "system", "content": SOURCE_I017}]}, "role"),
        ({"model": "invoice_due_v1", "messages": []}, "messages"),
        (
            {
                "model": "invoice_due_v1",
                "messages": [
                    {"role": "user", "content": SOURCE_I017},
                    {"role": "user", "content": SOURCE_I017},
                ],
            },
            "messages",
        ),
        ({"model": "invoice_due_v1", "messages": [{"role": "user", "content": SOURCE_I017}], "tools": []}, "tools"),
        (
            {"model": "invoice_due_v1", "messages": [{"role": "user", "content": SOURCE_I017}], "policy": "R1"},
            "policy",
        ),
        (
            {"model": "invoice_due_v1", "messages": [{"role": "user", "content": SOURCE_I017}], "provider": "local_f"},
            "provider",
        ),
        (
            {"model": "invoice_due_v1", "messages": [{"role": "user", "content": [{"type": "text", "text": SOURCE_I017}]}]},
            "messages",
        ),
        ({"model": "invoice_due_v1", "messages": [{"role": "user", "content": SOURCE_I017}]}, "Idempotency-Key") if False else (
            {"model": "invoice_due_v1", "messages": [{"role": "user", "content": SOURCE_I017}], "stream": True},
            "stream",
        ),
        ({"model": "invoice_due_v1", "messages": [{"role": "user", "content": SOURCE_I017}], "n": 2}, "n"),
        ({"model": "invoice_due_v1", "messages": [{"role": "user", "content": "L1 See https://example.com"}]}, "URL"),
    ],
)
def test_unsupported_request_shapes_are_rejected(tmp_path: Path, payload: dict, expected_fragment: str) -> None:
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        response = client.post(
            "/v1/chat/completions",
            json=payload,
            headers=auth_headers(idempotency_key="idem-shape-0123456789"),
        )
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "UNSUPPORTED_REQUEST"
        assert expected_fragment.lower() in response.json()["error"]["message"].lower()


def test_unknown_model_alias_is_rejected(tmp_path: Path) -> None:
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        response = _chat(client, SOURCE_I017, model="general-chat")
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "UNSUPPORTED_REQUEST"


@pytest.mark.parametrize("key", ["short", "a" * 97, "bad key with\ttab"])
def test_invalid_idempotency_key_is_rejected(tmp_path: Path, key: str) -> None:
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        response = client.post(
            "/v1/chat/completions",
            json={"model": "invoice_due_v1", "messages": [{"role": "user", "content": SOURCE_I017}]},
            headers={"Authorization": f"Bearer {OWNER_TOKEN}", "Idempotency-Key": key},
        )
        assert response.status_code == 400


def test_request_body_size_limit_and_strict_json(tmp_path: Path) -> None:
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        big = "L1 Amount due EUR 1.00\nL2 " + ("x" * 17000)
        response = client.post(
            "/v1/chat/completions",
            json={"model": "invoice_due_v1", "messages": [{"role": "user", "content": big}]},
            headers=auth_headers(idempotency_key="idem-big-0123456789"),
        )
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "TOO_LARGE"

        duplicate = (
            '{"model":"invoice_due_v1","model":"invoice_due_v1","messages":'
            '[{"role":"user","content":"L1 Total EUR 1.00"}]}'
        )
        response = client.post(
            "/v1/chat/completions",
            content=duplicate,
            headers={**auth_headers(idempotency_key="idem-dup-0123456789"), "Content-Type": "application/json"},
        )
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "UNSUPPORTED_REQUEST"

        nonfinite = (
            '{"model":"invoice_due_v1","messages":[{"role":"user","content":"L1 Total EUR 1.00"}],"n":NaN}'
        )
        response = client.post(
            "/v1/chat/completions",
            content=nonfinite,
            headers={**auth_headers(idempotency_key="idem-nan-0123456789"), "Content-Type": "application/json"},
        )
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "UNSUPPORTED_REQUEST"


def test_idempotency_replay_and_conflict(tmp_path: Path) -> None:
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        first = _chat(client, SOURCE_I017, key="idem-replay-0123456789")
        assert first.status_code == 200
        replay = _chat(client, SOURCE_I017, key="idem-replay-0123456789")
        assert replay.status_code == 200
        assert replay.headers["x-idempotent-replay"] == "true"
        assert replay.json()["id"] == first.json()["id"]
        assert replay.headers["x-trace-id"] == first.headers["x-trace-id"]
        conflict = _chat(client, SOURCE_I044, key="idem-replay-0123456789")
        assert conflict.status_code == 409
        assert conflict.json()["error"]["code"] == "KEY_CONFLICT"
        assert conflict.headers["x-trace-id"] == first.headers["x-trace-id"]
        trace = _trace(client, first.headers["x-trace-id"]).json()
        assert trace["attempts"][0]["provider"] == "local_p"


def test_precheck_error_is_idempotent(tmp_path: Path) -> None:
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        key = "idem-precheck-0123456789"
        first = _chat(client, "L1 Payment is due on receipt.", model="payment_days_v1", key=key)
        replay = _chat(client, "L1 Payment is due on receipt.", model="payment_days_v1", key=key)
        assert first.status_code == replay.status_code == 422
        assert replay.headers["x-idempotent-replay"] == "true"
        assert replay.headers["x-trace-id"] == first.headers["x-trace-id"]


def test_reading_trace_does_not_call_adapters(tmp_path: Path) -> None:
    from tests.support import FakeAdapters, ScriptedAdapter, provider_result

    p_adapter = ScriptedAdapter("local_p", [provider_result('{"amount_minor":9900,"currency":"EUR","evidence_id":"L3"}')])
    f_adapter = ScriptedAdapter("local_f", [])
    adapters = FakeAdapters({"local_p": p_adapter, "local_f": f_adapter})
    app, _ = make_app(tmp_path, adapters=adapters)
    with TestClient(app) as client:
        health = client.get("/health/ready")
        assert health.status_code == 200
        assert len(p_adapter.calls) == 0
        response = _chat(client, SOURCE_I017)
        trace_id = response.headers["x-trace-id"]
        assert _trace(client, trace_id).status_code == 200
        assert len(p_adapter.calls) == 1
        assert len(f_adapter.calls) == 0


@pytest.mark.parametrize(
    "source,reason",
    [
        (
            "L1 Payment is due in 35 days.\nL2 Payment is due within 87 days.",
            "CONFLICTING_PAYMENT_WINDOW",
        ),
        (
            "L1 Payment is due in 32 days.\nL2 Payment is due within 11 days.",
            "CONFLICTING_PAYMENT_WINDOW",
        ),
        (
            "L1 Either party may terminate with 51 days’ notice.\nL2 Reference 1138",
            "NO_PAYMENT_WINDOW",
        ),
        (
            "L1 Either party may terminate with 23 days’ notice.\nL2 Reference 1138",
            "NO_PAYMENT_WINDOW",
        ),
        (
            "L1 Payment is due within 7 days.\nL2 Payment is due in 91 days.",
            "CONFLICTING_PAYMENT_WINDOW",
        ),
        (
            "L1 The buyer shall pay the invoice within 12 days.\n"
            "L2 The supplier requires payment within 34 days.",
            "CONFLICTING_PAYMENT_WINDOW",
        ),
        (
            "L1 Reference 9981\nL2 The supplier may terminate this agreement on 44 days' written notice.",
            "NO_PAYMENT_WINDOW",
        ),
        ("L1 Payment is due upon receipt.\nL2 Reference 5521", "NO_DURATION"),
        ("L1 The buyer shall pay the invoice within 500 days.\nL2 Reference 5521", "UNSUPPORTED_DURATION"),
    ],
    ids=[
        "preview2-23",
        "preview2-24",
        "preview2-17",
        "preview2-18",
        "new-numbers-order",
        "buyer-supplier-paraphrase",
        "reordered-termination",
        "no-duration",
        "unsupported",
    ],
)
def test_payment_obligation_precheck_abstains_without_provider_calls(tmp_path: Path, source: str, reason: str, request) -> None:
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        response = _chat(
            client,
            source,
            model="payment_days_v1",
            key=f"idem-obligation-{request.node.callspec.id}-0123456789",
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "ABSTAIN"
        trace = _trace(client, response.headers["x-trace-id"]).json()
        assert trace["attempts"] == []
        assert trace["reason_code"] == reason
        assert trace["cost"]["settled_microusd"] == 0
        assert trace["served_by"] == "none"
        assert trace["terminal_code"] == "ABSTAIN"

