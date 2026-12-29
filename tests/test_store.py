from __future__ import annotations

import threading
from pathlib import Path

import pytest
from fallback_verdict.settings import Caller, caller_id_for_token
from fallback_verdict.store import SQLiteStore, StoreError

from tests.support import OWNER_TOKEN

CALLER = Caller(
    caller_id=caller_id_for_token(OWNER_TOKEN),
    token_id="owner",
    role="owner",
    allowed_tasks=None,
)


def _store(tmp_path: Path, **kwargs) -> SQLiteStore:
    return SQLiteStore(tmp_path / "store.sqlite3", **kwargs)


def _admit(store: SQLiteStore, *, trace_id: str, key: str, digest: str = "digest-1", now: float = 1_000_000.0):
    return store.begin_request(
        trace_id=trace_id,
        caller_id=CALLER.caller_id,
        idempotency_key=key,
        request_digest=digest,
        policy_id="R0",
        policy_digest="policy-digest",
        task="invoice_due_v1",
        deadline_ms=30000,
        now=now,
    )


def _start(store: SQLiteStore, trace_id: str, *, reserved: int, day: float, daily_limit: int = 1_000, request_limit: int = 1_000, now: float | None = None):
    return store.start_attempt(
        trace_id=trace_id,
        ordinal=1,
        lane="P",
        provider="local_p",
        model="m",
        model_revision="r",
        prompt_digest="p",
        reserved_microusd=reserved,
        external=False,
        request_limit_microusd=request_limit,
        daily_limit_microusd=daily_limit,
        external_limit_microusd=0,
        now=day,
    )


def test_idempotency_window_is_24_hours_and_trace_history_survives(tmp_path: Path) -> None:
    store = _store(tmp_path, idempotency_ttl_hours=24)
    first = _admit(store, trace_id="tr_1", key="window-0123456789", now=1_000_000.0)
    assert first.kind == "new"
    conflict = _admit(store, trace_id="tr_2", key="window-0123456789", digest="different", now=1_000_000.0 + 60)
    assert conflict.kind == "conflict"
    assert conflict.trace_id == "tr_1"
    # After the 24h window, the same key can bind a new request; the old trace remains.
    later = _admit(store, trace_id="tr_3", key="window-0123456789", digest="digest-1", now=1_000_000.0 + 24 * 3600 + 1)
    assert later.kind == "new"
    assert later.trace_id == "tr_3"
    store.close()


def test_atomic_budget_reservation_reserves_the_last_slot_once(tmp_path: Path) -> None:
    store = _store(tmp_path)
    _admit(store, trace_id="tr_a", key="budget-a-0123456789", now=1_000_000.0)
    _admit(store, trace_id="tr_b", key="budget-b-0123456789", now=1_000_000.0)
    barrier = threading.Barrier(2)
    results = []

    def worker(trace_id: str):
        barrier.wait()
        results.append(
            _start(store, trace_id, reserved=100, day=1_000_000.0, daily_limit=100)
        )

    threads = [threading.Thread(target=worker, args=(trace_id,)) for trace_id in ("tr_a", "tr_b")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(results) == 2
    successes = [result for result in results if result.ok]
    failures = [result for result in results if not result.ok]
    assert len(successes) == 1
    assert len(failures) == 1
    assert failures[0].reason == "DAILY_BUDGET"
    store.close()


def test_request_budget_is_atomic_and_counts_settled_actuals(tmp_path: Path) -> None:
    store = _store(tmp_path)
    _admit(store, trace_id="tr_x", key="request-budget-0123456789", now=1_000_000.0)
    first = _start(store, "tr_x", reserved=400, day=1_000_000.0, request_limit=500, daily_limit=10_000)
    assert first.ok
    second = _start(store, "tr_x", reserved=400, day=1_000_000.0, request_limit=500, daily_limit=10_000)
    assert not second.ok and second.reason == "REQUEST_BUDGET"
    # Settle cheaper than reserved: the unused budget is released.
    store.finish_attempt(
        attempt_id=first.attempt_id,
        state="completed",
        outcome="available",
        check_code="PASS",
        check_codes=["PASS"],
        check_detail="",
        elapsed_ms=12,
        http_status=200,
        usage={"input_tokens": 10, "output_tokens": 5, "state": "actual"},
        usage_state="actual",
        price_revision="rev",
        actual_cost_microusd=100,
        settlement="settle",
        now=1_000_000.0,
    )
    third_attempt = store.start_attempt(
        trace_id="tr_x",
        ordinal=2,
        lane="F",
        provider="local_f",
        model="m",
        model_revision="r",
        prompt_digest="p",
        reserved_microusd=400,
        external=False,
        request_limit_microusd=500,
        daily_limit_microusd=10_000,
        external_limit_microusd=0,
        now=1_000_000.0,
    )
    assert third_attempt.ok  # 100 settled + 400 reserved = 500
    store.close()


def test_unresolved_attempt_is_marked_unknown_without_duplicate_billing(tmp_path: Path) -> None:
    store = _store(tmp_path)
    _admit(store, trace_id="tr_crash", key="crash-0123456789", now=1_000_000.0)
    attempt = _start(store, "tr_crash", reserved=400, day=1_000_000.0)
    assert attempt.ok
    recovered = store.recover_unresolved(now=1_000_000.0 + 10)
    assert recovered == 1
    trace = store.get_trace_for("tr_crash", CALLER)
    assert trace["state"] == "unknown"
    assert trace["attempts"][0]["state"] == "unknown"
    assert trace["reservations"][0]["state"] == "retained"
    assert trace["cost"] == {"settled_microusd": 0, "reserved_microusd": 400, "unresolved": True}
    again = _admit(store, trace_id="tr_new", key="crash-0123456789", now=1_000_000.0 + 11)
    assert again.kind == "unknown"
    assert again.trace_id == "tr_crash"
    # A second recovery pass must not add another event or refund the reservation.
    assert store.recover_unresolved(now=1_000_000.0 + 12) == 0
    trace = store.get_trace_for("tr_crash", CALLER)
    assert len(trace["attempts"]) == 1
    assert len(trace["reservations"]) == 1
    assert len(trace["outbox"]) == 1
    store.close()


def test_completion_writes_terminal_state_and_outbox_together(tmp_path: Path) -> None:
    store = _store(tmp_path)
    _admit(store, trace_id="tr_ok", key="complete-0123456789", now=1_000_000.0)
    attempt = _start(store, "tr_ok", reserved=100, day=1_000_000.0)
    store.finish_attempt(
        attempt_id=attempt.attempt_id,
        state="completed",
        outcome="accepted",
        check_code="PASS",
        check_codes=["PASS"],
        check_detail="",
        elapsed_ms=10,
        http_status=200,
        usage=None,
        usage_state="unavailable",
        price_revision="rev",
        actual_cost_microusd=100,
        settlement="settle",
        now=1_000_000.0,
    )
    event_id = store.complete_request(
        trace_id="tr_ok",
        http_status=200,
        response={"ok": True},
        headers={"X-Trace-Id": "tr_ok"},
        terminal_code="ANSWER",
        reason_code="PRIMARY_ACCEPTED",
        served_by="primary",
        elapsed_ms=12,
        now=1_000_000.0,
    )
    assert event_id.startswith("evt_")
    trace = store.get_trace_for("tr_ok", CALLER)
    assert trace["state"] == "completed"
    assert trace["terminal_code"] == "ANSWER"
    assert trace["outbox"][0]["event_id"] == event_id
    pending = store.pending_outbox()
    assert len(pending) == 1
    assert pending[0]["payload"]["served_by"] == "primary"
    assert "source" not in pending[0]["payload"]
    assert store.mark_outbox_delivered(event_id) is True
    assert store.pending_outbox() == []
    store.close()


def test_closed_store_raises_store_error(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.close()
    with pytest.raises(StoreError):
        _admit(store, trace_id="tr_closed", key="closed-0123456789")
    ok, detail = store.check_ready()
    assert ok is False
    assert "closed" in detail or "unavailable" in detail


def test_prune_removes_expired_idempotency_but_keeps_recent_trace(tmp_path: Path) -> None:
    store = _store(tmp_path, idempotency_ttl_hours=24, trace_retention_days=7)
    _admit(store, trace_id="tr_prune", key="prune-0123456789", now=1_000_000.0)
    pruned = store.prune(now=1_000_000.0 + 24 * 3600 + 1)
    assert pruned["idempotency"] == 1
    assert pruned["requests"] == 0
    assert store.get_trace_for("tr_prune", CALLER) is not None
    pruned = store.prune(now=1_000_000.0 + 7 * 86400 + 1)
    assert pruned["requests"] == 1
    assert store.get_trace_for("tr_prune", CALLER) is None
    store.close()


def _complete(
    store: SQLiteStore,
    *,
    trace_id: str,
    now: float,
    status: int = 200,
    served_by: str = "primary",
    terminal: str = "ANSWER",
    reason: str = "PRIMARY_ACCEPTED",
) -> str:
    return store.complete_request(
        trace_id=trace_id,
        http_status=status,
        response={"demo": "saved-answer"},
        headers={"X-Trace-Id": trace_id},
        terminal_code=terminal,
        reason_code=reason,
        served_by=served_by,
        elapsed_ms=20,
        now=now,
    )


def _response_body(store: SQLiteStore, trace_id: str):
    import sqlite3

    with sqlite3.connect(store.db_path) as conn:
        return conn.execute(
            "SELECT response_json, response_headers_json FROM requests WHERE trace_id = ?",
            (trace_id,),
        ).fetchone()


def test_response_body_expires_at_24h_while_trace_survives(tmp_path: Path) -> None:
    store = _store(tmp_path, idempotency_ttl_hours=24, trace_retention_days=7)
    _admit(store, trace_id="tr_body", key="body-0123456789", now=1_000_000.0)
    _complete(store, trace_id="tr_body", now=1_000_000.02)
    before = _response_body(store, "tr_body")
    assert before is not None and "saved-answer" in before[0]

    pruned = store.prune(now=1_000_000.0 + 24 * 3600 - 1)
    assert pruned["idempotency"] == 0 and pruned["responses"] == 0
    assert "saved-answer" in (_response_body(store, "tr_body")[0] or "")

    pruned = store.prune(now=1_000_000.0 + 24 * 3600)
    assert pruned["idempotency"] == 1 and pruned["responses"] == 1
    after = _response_body(store, "tr_body")
    assert after == (None, None)
    trace = store.get_trace_for("tr_body", CALLER)
    assert trace is not None and trace["state"] == "completed"
    assert trace["terminal_code"] == "ANSWER"

    later = store.prune(now=1_000_000.0 + 25 * 3600)
    assert later["idempotency"] == 0 and later["responses"] == 0
    assert store.get_trace_for("tr_body", CALLER) is not None
    store.close()


def test_response_scrub_and_idempotency_survive_restart(tmp_path: Path) -> None:
    store = _store(tmp_path, idempotency_ttl_hours=24, trace_retention_days=7)
    _admit(store, trace_id="tr_restart", key="restart-0123456789", now=1_000_000.0)
    _complete(store, trace_id="tr_restart", now=1_000_000.02)
    store.close()

    reopened = _store(tmp_path, idempotency_ttl_hours=24, trace_retention_days=7)
    assert reopened.begin_request(
        trace_id="tr_check",
        caller_id=CALLER.caller_id,
        idempotency_key="restart-0123456789",
        request_digest="other",
        policy_id="R0",
        policy_digest="policy-digest",
        task="invoice_due_v1",
        deadline_ms=30000,
        now=1_000_000.0 + 24 * 3600 + 1,
    ).kind == "new"
    pruned = reopened.prune(now=1_000_000.0 + 25 * 3600)
    assert pruned["responses"] >= 1
    assert _response_body(reopened, "tr_restart") == (None, None)
    assert reopened.get_trace_for("tr_restart", CALLER) is not None
    reopened.close()


def test_pending_outbox_survives_request_prune_and_restart(tmp_path: Path) -> None:
    store = _store(tmp_path, idempotency_ttl_hours=24, trace_retention_days=7, event_retention_days=7)
    _admit(store, trace_id="tr_event", key="event-0123456789", now=1_000_000.0)
    event_id = _complete(store, trace_id="tr_event", now=1_000_000.02)
    pending = store.pending_outbox()
    assert [event["event_id"] for event in pending] == [event_id]
    store.prune(now=1_000_000.0 + 8 * 86400)
    assert store.get_trace_for("tr_event", CALLER) is None
    assert [event["event_id"] for event in store.pending_outbox()] == [event_id]
    store.close()

    reopened = _store(tmp_path, idempotency_ttl_hours=24, trace_retention_days=7, event_retention_days=7)
    assert [event["event_id"] for event in reopened.pending_outbox()] == [event_id]
    assert reopened.mark_outbox_delivered(event_id) is True
    assert reopened.pending_outbox() == []
    reopened.close()


def test_outbox_quarantine_after_five_failures_requeue_and_delivery_keeps_id(tmp_path: Path) -> None:
    from fallback_verdict.worker import OutboxWorker

    store = _store(tmp_path, idempotency_ttl_hours=24, trace_retention_days=7)
    _admit(store, trace_id="tr_quarantine", key="quarantine-0123456789", now=1_000_000.0)
    event_id = _complete(store, trace_id="tr_quarantine", now=1_000_000.02)

    async def failing(_event):
        raise RuntimeError("subscriber offline")

    worker = OutboxWorker(store, sink=failing, max_delivery_attempts=5)
    import asyncio

    for _ in range(4):
        assert asyncio.run(worker.run_once()) == 0
        assert len(store.pending_outbox()) == 1
        assert store.quarantined_outbox() == []
    asyncio.run(worker.run_once())
    assert store.pending_outbox() == []
    quarantined = store.quarantined_outbox()
    assert len(quarantined) == 1
    assert quarantined[0]["event_id"] == event_id
    assert quarantined[0]["delivery_attempts"] == 5
    assert "subscriber offline" in quarantined[0]["last_error"]

    store.prune(now=1_000_000.0 + 8 * 86400)
    assert [event["event_id"] for event in store.quarantined_outbox()] == [event_id]
    assert store.requeue_quarantined(event_id) is True
    assert [event["event_id"] for event in store.pending_outbox()] == [event_id]

    received = []

    async def recovered(event):
        received.append(event)

    assert asyncio.run(OutboxWorker(store, sink=recovered).run_once()) == 1
    assert [event["event_id"] for event in received] == [event_id]
    assert store.pending_outbox() == []
    store.close()


def test_v1_outbox_schema_migrates_without_losing_pending_event(tmp_path: Path) -> None:
    import sqlite3

    path = tmp_path / "legacy.sqlite3"
    store = SQLiteStore(path)
    _admit(store, trace_id="tr_legacy", key="legacy-0123456789", now=1_000_000.0)
    event_id = _complete(store, trace_id="tr_legacy", now=1_000_000.02)
    store.close()

    with sqlite3.connect(path) as conn:
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute("DROP INDEX IF EXISTS idx_outbox_delivery")
        conn.execute("DROP INDEX IF EXISTS idx_outbox_quarantine")
        conn.execute("ALTER TABLE outbox RENAME TO outbox_v2")
        conn.execute(
            """
            CREATE TABLE outbox (
                event_id TEXT PRIMARY KEY,
                trace_id TEXT NOT NULL REFERENCES requests(trace_id) ON DELETE CASCADE,
                sequence INTEGER NOT NULL,
                kind TEXT NOT NULL,
                schema_version TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                created_at REAL NOT NULL,
                delivered_at REAL,
                UNIQUE(trace_id, sequence)
            )
            """
        )
        conn.execute(
            "INSERT INTO outbox(event_id, trace_id, sequence, kind, schema_version, payload_json, created_at, delivered_at) "
            "SELECT event_id, trace_id, sequence, kind, schema_version, payload_json, created_at, delivered_at FROM outbox_v2"
        )
        conn.execute("DROP TABLE outbox_v2")
        conn.execute("UPDATE schema_meta SET value = '1' WHERE key = 'schema_version'")
        conn.commit()

    migrated = SQLiteStore(path)
    assert [event["event_id"] for event in migrated.pending_outbox()] == [event_id]
    assert migrated.quarantined_outbox() == []
    with sqlite3.connect(path) as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(outbox)")}
        assert {"quarantined_at", "delivery_attempts", "last_error"} <= columns
        assert conn.execute("SELECT value FROM schema_meta WHERE key='schema_version'").fetchone()[0] == "2"
    migrated.close()


def test_outbox_cli_lists_and_requeues_quarantined_event_with_same_id(tmp_path: Path, capsys) -> None:
    import json

    from fallback_verdict_eval.cli import main as cli_main

    db_path = tmp_path / "fallback-verdict.sqlite3"
    store = SQLiteStore(db_path, idempotency_ttl_hours=24, trace_retention_days=7)
    _admit(store, trace_id="tr_cli_outbox", key="cli-outbox-0123456789", now=1_000_000.0)
    event_id = _complete(store, trace_id="tr_cli_outbox", now=1_000_000.02)
    for _ in range(5):
        store.mark_outbox_failed(event_id, error="subscriber offline", max_attempts=5)
    assert [event["event_id"] for event in store.quarantined_outbox()] == [event_id]
    store.close()

    assert cli_main(["outbox", "--data-dir", str(tmp_path), "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert [event["event_id"] for event in listed] == [event_id]

    assert cli_main(["outbox", "--data-dir", str(tmp_path), "--requeue", event_id, "--json"]) == 0
    requeued = json.loads(capsys.readouterr().out)
    assert requeued == {"event_id_preserved": True, "requeued": event_id}

    reopened = SQLiteStore(db_path, idempotency_ttl_hours=24, trace_retention_days=7)
    assert [event["event_id"] for event in reopened.pending_outbox()] == [event_id]
    assert reopened.quarantined_outbox() == []
    reopened.close()

    assert cli_main(["outbox", "--data-dir", str(tmp_path), "--requeue", "missing-event"]) == 3
    assert "nothing was re-queued" in capsys.readouterr().err
