from __future__ import annotations

from pathlib import Path

from fallback_verdict_eval.evidence import load_bundle
from fallback_verdict_eval.replay import compare_bundle


def test_our_report_matches_the_attached_acceptance_example(
    bundle_path: Path, acceptance_module
) -> None:
    ours = compare_bundle(load_bundle(bundle_path))
    theirs = acceptance_module.compare(acceptance_module.CAPTURES)
    assert ours["verdict"] == theirs["verdict"] == "BLOCK"
    assert ours["gains"] == theirs["gains"] == ["C021"]
    assert ours["losses"] == theirs["losses"] == ["C014"]
    for policy in ("R0", "R1"):
        assert ours[policy]["useful"] == theirs[policy]["useful"]
        assert ours[policy]["total"] == theirs[policy]["total"]
        assert ours[policy]["fallback_calls"] == theirs[policy]["fallback_calls"]
        assert ours[policy]["cost_microusd"] == theirs[policy]["simulated_cost"]
        assert ours[policy]["cost_per_useful_microusd"] == theirs[policy]["cost_per_useful"]
        for case_id, expected in theirs[policy]["cases"].items():
            assert ours[policy]["cases"][case_id]["outcome"] == expected["outcome"]
            assert ours[policy]["cases"][case_id]["answer"] == expected["answer"]
            assert ours[policy]["cases"][case_id]["cost_microusd"] == expected["cost"]
    assert set(ours["reasons"]) == set(theirs["reasons"])
    assert "CRITICAL_WRONG/C014" in ours["reasons"]
    assert "COST_INCREASE_OVER_10_PERCENT" in ours["reasons"]


def test_c014_runtime_check_passes_but_label_fails(bundle_path: Path) -> None:
    report = compare_bundle(load_bundle(bundle_path))
    case = report["R1"]["cases"]["C014"]
    assert case["captured"]["F"]["check"] == "PASS"
    assert case["captured"]["F"]["outcome"] == "wrong"
    assert case["outcome"] == "wrong"
    assert case["answer"] == {"days": 60, "evidence_id": "L2"}
    assert case["critical"] is True


def test_i017_trace_explains_the_reconciliation(bundle_path: Path) -> None:
    report = compare_bundle(load_bundle(bundle_path))
    case = report["R0"]["cases"]["I017"]
    assert [attempt["check"] for attempt in case["attempts"]] == ["DUE_MISMATCH", "PASS"]
    assert case["attempts"][0]["answer"] is None
    assert case["answer"] == {"amount_minor": 9900, "currency": "EUR", "evidence_id": "L3"}
    assert case["outcome"] == "useful"
    assert case["gross_rescue"] is True
