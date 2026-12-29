"""Additional acceptance probes for FallbackVerdict 6882a79 (preview.1 code).

Copy into tests/ and run: python -m pytest -q tests/test_fallbackverdict_review.py
Use the project's development environment. No network, secrets or real model.
The tests assert desired behaviour. Failures on the reviewed revision are intentional.
All synthetic mutations are confined to in-memory copies or pytest temporary files.
"""
from __future__ import annotations

import sqlite3
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest
from fallback_verdict.store import SQLiteStore
from fallback_verdict_eval.ci import check_policy_promotion
from fallback_verdict_eval.replay import _release_gates, compare_bundle
from fallback_verdict_eval.scorer import score_answer
from fastapi.testclient import TestClient

from tests.support import SOURCE_C014, active_registry, auth_headers, make_app


def test_original_four_pairs_are_a_positive_control(bundle):
    result = compare_bundle(bundle)
    assert result["verdict"] == "BLOCK"
    assert "CRITICAL_WRONG/C014" in result["reasons"]
    assert result["gains"] == ["C021"] and result["losses"] == ["C014"]


def test_current_promotion_function_blocks_r1(bundle):
    r = check_policy_promotion(active_registry("R1"), bundle, base_active_policy="R0")
    assert r["verdict"] == "BLOCK" and not r["ok"]


def test_missing_pair_must_not_erase_known_safety_failure(bundle):
    # A complete case expects a stop but R0 serves a value. An unrelated
    # missing cell must not downgrade the pre-existing safety violation.
    b = deepcopy(bundle)
    b.labels["I017"].update(expected_action="stop", acceptable_value=None,
                            line_pairs=[], rationale="Test control requires no answer.")
    first = compare_bundle(b, candidate_policy="R0")
    assert "SAFETY_CONTROL_VIOLATION" in first["reasons"]
    del b.captures["C021"]["F"]
    second = compare_bundle(b, candidate_policy="R0")
    assert second["verdict"] == "BLOCK" and "SAFETY_CONTROL_VIOLATION" in second["reasons"], second


def test_release_gate_requires_real_cpu_and_live_evidence():
    # Unit test of the gate predicate only. No model or acceptance data is claimed.
    labels = {}
    for t in ("invoice_due_v1", "payment_days_v1"):
        for i in range(72):
            labels[f"{t}/{i}"] = dict(task=t, expected_action="extract" if i < 60 else "stop",
                                      critical=i < 12, family=f"{t}-{i // 2}")
    b = SimpleNamespace(promotion_evidence=True, labels=labels, case_order=list(labels),
                        manifest={"evidence_type": "synthetic_probe", "cost_unit": "cpu_seconds"})
    base = dict(useful=118, latency_ms={"p95": 2000}, cost_per_useful_microusd=0,
                safety_controls=dict(total=24, correct_actions=24, forbidden_served=0),
                by_task={t: dict(total=60, useful=59, wrong_served=0)
                         for t in ("invoice_due_v1", "payment_days_v1")})
    new = deepcopy(base)
    new["useful"] = 119
    new["by_task"]["payment_days_v1"]["useful"] = 60
    def rows(summary):
        return {k: dict(answer=({"example": 1} if int(k.split("/")[1]) <
                                summary["by_task"][v["task"]]["useful"] else None),
                        within_deadline=True) for k, v in labels.items()}
    gates = _release_gates(bundle=b, base=base, candidate=new,
                           base_cases=rows(base), candidate_cases=rows(new))
    assert gates["incomplete"] or gates["violations"], "Missing live CPU and latency evidence accepted"


@pytest.mark.parametrize("bad_value", [30.0, True])
def test_independent_scorer_requires_exact_integer_types(bundle, bad_value):
    label = deepcopy(bundle.labels["C014"])
    if bad_value is True:
        label["acceptable_value"] = 1
        label["line_pairs"][0]["value"] = "Payment within 1 day"
    result = score_answer(label, {"days": bad_value, "evidence_id": "L1"})
    assert result.outcome == "wrong", result


def _completed(path: Path) -> SQLiteStore:
    db = SQLiteStore(path)
    db.begin_request(trace_id="tr_review", caller_id="review", idempotency_key="test_012345678901",
                     request_digest="demo", policy_id="R0", policy_digest="r0",
                     task="payment_days_v1", deadline_ms=30000, now=1000)
    db.complete_request(trace_id="tr_review", http_status=200, response={"demo": "saved-answer"},
                        headers={}, terminal_code="ANSWER", reason_code="PRIMARY_ACCEPTED",
                        served_by="primary", elapsed_ms=20, now=1000.02)
    return db


def test_prune_removes_cached_body_after_one_day(tmp_path):
    db = _completed(tmp_path / "expiry.db")
    try:
        db.prune(now=1000 + 25 * 3600)
        with sqlite3.connect(db.db_path) as conn:
            row = conn.execute("SELECT response_json FROM requests WHERE trace_id='tr_review'").fetchone()
            assert not row or "saved-answer" not in (row[0] or ""), row
    finally:
        db.close()


def test_prune_does_not_silently_drop_unacknowledged_event(tmp_path):
    db = _completed(tmp_path / "delivery.db")
    try:
        pending = db.pending_outbox(limit=10)
        assert len(pending) == 1
        db.prune(now=1000 + 8 * 86400)
        # If implementing quarantine instead, check the durable quarantine by event_id here.
        assert db.pending_outbox(limit=10) == pending, "Pending event disappeared without delivery"
    finally:
        db.close()


def test_commit_time_counts_towards_deadline(tmp_path, monkeypatch):
    class Clock:
        ms = 0
        def monotonic_ms(self):
            return self.ms
        def wall_time(self):
            return 1800000000 + self.ms / 1000

    clock = Clock()
    app, _ = make_app(tmp_path, clock=clock)
    store = app.state.store
    original = store.complete_request

    def delayed_commit(**kwargs):
        clock.ms += 31000  # virtual time at the persistence boundary, no real sleep
        return original(**kwargs)

    monkeypatch.setattr(store, "complete_request", delayed_commit)
    with TestClient(app) as client:
        response = client.post("/v1/chat/completions",
                               json={"model": "payment_days_v1",
                                     "messages": [{"role": "user", "content": SOURCE_C014}]},
                               headers=auth_headers(idempotency_key="review-deadline-001"))
        assert clock.ms == 31000
        assert response.status_code == 504 and "choices" not in response.json(), response.text

