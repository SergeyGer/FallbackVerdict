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
