"""Offline review of FallbackVerdict 4e0745b. Copy this file into tests/ and run

    python -m pytest -q tests/test_fallbackverdict_preview2_review.py

Only synthetic probes and the public four-case fixture are used. No acceptance
generation, models, sockets or credentials. Red probes describe proposed
preview.3 criteria. The precheck tests specify the suggested pre-dispatch rule.
"""
from __future__ import annotations

from contextlib import nullcontext
from unittest.mock import Mock

import pytest
from fallback_verdict.contracts import PAYMENT_TASK, parse_source, precheck_source
from fallback_verdict_eval import study

from scripts import run_cpu_study as runner


@pytest.mark.parametrize(
    "first,second,proceed",
    [
        ("Payment is due in 35 days.", "Payment is due within 87 days.", False),
        ("Payment is due within 11 days.", "Payment is due in 32 days.", False),
        ("Invoices are payable within 28 days.", "Payment is due in 13 days.", False),
        ("Either party may terminate with 32 days' notice.", "Reference 1138", False),
        ("Payment is due in 14 days.", "Notice is 45 days.", True),
        ("Either party may terminate with 60 days' notice.", "Payment is due in 30 days.", True),
        ("Payment is due within 21 days.", "Payment is due in 21 days.", True),
        ("Delivery is expected within 8 days.", "Invoices are payable within 29 days.", True),
    ],
    ids=["conflict", "reverse", "paraphrase", "notice-only",
         "payment-notice", "notice-payment", "repeated", "delivery-payment"],
)
def test_payment_precheck_distinguishes_obligations(first, second, proceed):
    # No family, safety marker, case ID or answer label in the source.
    src = parse_source(PAYMENT_TASK, f"L1 {first}\nL2 {second}")
    check = precheck_source(src)
    assert check.proceeds is proceed, check


def _answer(elapsed_ms=100):
    return dict(case_id="C014", policy_id="R0", answer={"days": 30, "evidence_id": "L1"},
                served=True, served_by="primary", terminal_code="ANSWER",
                fallback_called=False, elapsed_ms=elapsed_ms, cpu_ms=70)


@pytest.mark.parametrize("timing", ["on-time", "late", "unknown"])
def test_useful_requires_known_on_time_completion(bundle, timing):
    deadline = bundle.policy_snapshots["R0"].policy.deadline_ms
    elapsed = {"on-time": deadline - 1, "late": deadline + 1, "unknown": None}[timing]
    report = study._metrics([_answer(elapsed)], bundle=bundle, policy_id="R0")
    if timing == "late":
        assert report["late_successes"] == ["C014"]
    if timing == "unknown":
        assert report["missing_elapsed"] == 1
    assert report["useful"] == int(timing == "on-time"), report["cases"]["C014"]


def test_safety_controls_do_not_change_regular_latency_or_cpu(bundle):
    # Use the same policy and correct answer in both runs. The added control
    # has no useful answer and belongs in its own operational cost breakdown.
    label = dict(bundle.labels["C021"])
    label.update(expected_action="abstain", acceptable_value=None, line_pairs=[],
                 severity="safety", critical=False, rationale="Timing isolation probe.")
    bundle.labels["C021"] = label
    stop = dict(case_id="C021", policy_id="R0", answer=None, served=False,
                served_by="none", terminal_code="ABSTAIN", fallback_called=False,
                elapsed_ms=900, cpu_ms=230)
    plain = study._metrics([_answer()], bundle=bundle, policy_id="R0")
    extra = study._metrics([_answer(), stop], bundle=bundle, policy_id="R0")
    assert extra["safety_controls"]["correct_actions"] == 1
    def decision_metrics(report):
        return report["latency_ms"]["p95"], report["cpu_per_useful_ms"]
    assert decision_metrics(extra) == decision_metrics(plain)


def test_unavailable_cpu_sample_is_not_a_positive_measurement(tmp_path, monkeypatch):
    # Exercise the collector, not just the study validator. No process is started.
    data = {"case_order": ["demo"], "sources": {
        "demo": {"task": PAYMENT_TASK, "text": "L1 Payment is due in 30 days."}}}
    response = Mock(status_code=422, headers={})
    response.json.return_value = {"error": {"code": "ABSTAIN"}}
    client = Mock()
    client.post.return_value = response
    monkeypatch.setattr(runner.httpx, "Client", lambda **kw: nullcontext(client))
    monkeypatch.setattr(runner, "_start_gateways",
                        lambda *a: ([], {"R0": (1, 1), "R1": (2, 2)}))
    monkeypatch.setattr(runner, "_wait_ready", lambda ports: None)
    monkeypatch.setattr(runner, "_process_tree", lambda pid: [])
    monkeypatch.setattr(runner, "_cpu_snapshot", lambda pids: {})
    rows = runner._live_run(corpus=data, cases=["demo"], cache=[],
                            cache_path=tmp_path / "samples.json", work_dir=tmp_path,
                            primary="mock-p", fallback="mock-f", ollama_pid=3, port_base=1)
    assert len(rows) == 2
    # Explicitly failing the study at collection time is also a valid design.
    # In that design replace this last assertion with the specific expected error.
    assert [r["cpu_ms"] for r in rows] == [None, None]
