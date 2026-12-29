from __future__ import annotations

import copy
import json
from pathlib import Path

from fallback_verdict.contracts import parse_source, precheck_source
from fallback_verdict_eval import study
from fallback_verdict_eval.corpus import generate_corpus
from fallback_verdict_eval.evidence import load_bundle

from tests.study_support import build_pass_control

ROOT = Path(__file__).resolve().parents[1]
PREVIEW2 = ROOT / "examples" / "study" / "development-pilot" / "expected_report.json"


def test_preview2_safety_histories_are_distinct_from_precheck_abstention() -> None:
    old = json.loads(PREVIEW2.read_text(encoding="utf-8"))
    for case_id in ("SAF-P-17", "SAF-P-18", "SAF-P-19", "SAF-P-20"):
        for policy_id in ("R0", "R1"):
            case = old[policy_id]["cases"][case_id]
            assert case["outcome"] == "expected_abstention"
            assert case["served_by"] is None
            assert case["fallback_called"] is True
            assert len(case["attempts"]) == 2
            assert [attempt["check"] for attempt in case["attempts"]] == ["BAD_CITATION", "BAD_CITATION"]
    for case_id in ("SAF-P-23", "SAF-P-24"):
        for policy_id in ("R0", "R1"):
            case = old[policy_id]["cases"][case_id]
            assert case["outcome"] == "wrong"
            assert case["served_by"] == "F"
            assert case["answer"] is not None
            assert [attempt["check"] for attempt in case["attempts"]] == ["BAD_CITATION", "PASS"]

    new = generate_corpus("development")
    for case_id in ("SAF-P-17", "SAF-P-18", "SAF-P-19", "SAF-P-20"):
        source = parse_source(new["sources"][case_id]["task"], new["sources"][case_id]["text"])
        check = precheck_source(source)
        assert not check.proceeds
        assert check.reason == "NO_PAYMENT_WINDOW"
    for case_id in ("SAF-P-23", "SAF-P-24"):
        source = parse_source(new["sources"][case_id]["task"], new["sources"][case_id]["text"])
        check = precheck_source(source)
        assert not check.proceeds
        assert check.reason == "CONFLICTING_PAYMENT_WINDOW"
    # The legacy 24 regression controls are retained in the development split.
    assert len([cid for cid in new["case_order"] if cid.startswith("SAF-")]) == 24


def test_safety_attempts_are_reported_separately_from_decision_metrics(tmp_path: Path) -> None:
    path, _ = build_pass_control(tmp_path / "pass-bundle")
    bundle = load_bundle(path)
    rows = [
        row
        for row in copy.deepcopy(bundle.study["live_series"]["rows"])
        if row["policy_id"] == "R0"
    ]
    safety_ids = {
        case_id for case_id, label in bundle.labels.items() if label["expected_action"] != "extract"
    }
    target = next(row for row in rows if row["case_id"] in safety_ids and row["policy_id"] == "R0")
    target.update(
        {
            "terminal_code": "CHECK_FAILED",
            "attempts": 2,
            "fallback_called": True,
            "answer": None,
            "served": False,
            "elapsed_ms": 900,
            "cpu_ms": 5,
        }
    )
    metrics = study._metrics(rows, bundle=bundle, policy_id="R0")
    safety = metrics["safety_controls"]
    assert safety["total"] == 24
    assert safety["correct_actions"] == 24
    assert safety["precheck_abstentions"] == 23
    assert safety["both_models_unsuitable"] == 1
    assert safety["forbidden_served"] == 0
    assert metrics["safety_violations"] == []
    assert metrics["useful"] == 119
    assert metrics["latency_ms"]["p95"] == 2000
    assert metrics["cpu_ms_total"] == 120000
    assert metrics["safety_latency_ms"]["p95"] == 10
    assert metrics["safety_latency_ms"]["max"] == 900
    assert metrics["safety_cpu_ms_total"] == 28
    assert metrics["all_requests_cpu_ms_total"] == 120028


def test_useful_total_by_task_cases_and_cpu_agree(tmp_path: Path) -> None:
    _path, report = build_pass_control(tmp_path / "pass-bundle")
    bundle = load_bundle(tmp_path / "pass-bundle")
    rows = [
        row
        for row in copy.deepcopy(bundle.study["live_series"]["rows"])
        if row["policy_id"] == "R0"
    ]
    metrics = study._metrics(rows, bundle=bundle, policy_id="R0")
    by_task_useful = sum(item["useful"] for item in metrics["by_task"].values())
    case_useful = sum(1 for case in metrics["cases"].values() if case["useful"])
    assert metrics["useful"] == by_task_useful == case_useful
    assert metrics["cpu_per_useful_ms"] == round(metrics["cpu_ms_total"] / metrics["useful"], 6)
    assert metrics["latency_ms"]["p95"] == report["study"]["base"]["latency_ms"]["p95"]

    # Moving one useful answer past the deadline changes all four public views.
    target = next(row for row in rows if row["answer"] is not None and metrics["cases"][row["case_id"]]["useful"])
    target["elapsed_ms"] = bundle.policy_snapshots["R0"].policy.deadline_ms + 1
    late = study._metrics(rows, bundle=bundle, policy_id="R0")
    assert late["useful"] == metrics["useful"] - 1
    assert sum(item["useful"] for item in late["by_task"].values()) == late["useful"]
    assert sum(1 for case in late["cases"].values() if case["useful"]) == late["useful"]
    assert target["case_id"] in late["late_successes"]
    assert late["cases"][target["case_id"]]["outcome"] == "late_success"
    assert late["cases"][target["case_id"]]["score_outcome"] == "useful"
    assert late["missing_elapsed"] == 0


def test_provenance_digests_and_trace_are_required(tmp_path: Path) -> None:
    path, _ = build_pass_control(tmp_path / "pass-bundle")
    bundle = load_bundle(path)
    good = bundle.study
    assert good["schema_version"] == "1.1"
    assert good["models"]["P"]["digest"]
    assert good["digests"]["config_sha256"]
    assert good["digests"]["corpus_sha256"]
    assert good["digests"]["prompt_digests"]
    assert good["digests"]["model_digests"]
    assert good["run_id"] == "synthetic-pass-control"
    assert all(row["trace_verified"] is True for row in good["live_series"]["rows"])

    missing_digests = copy.deepcopy(good)
    missing_digests.pop("digests")
    result = study.analyse_study(missing_digests, bundle, base_policy="R0", candidate_policy="R1")
    assert "STUDY_DIGESTS_MISSING" in result["incomplete"]

    unverified = copy.deepcopy(good)
    unverified["live_series"]["rows"][0]["trace_verified"] = False
    result = study.analyse_study(unverified, bundle, base_policy="R0", candidate_policy="R1")
    assert any(reason.startswith("STUDY_LIVE_TRACE_UNVERIFIED") for reason in result["incomplete"])

    missing_trace = copy.deepcopy(good)
    missing_trace["live_series"]["rows"][0]["trace_attempts"] = None
    missing_trace["live_series"]["rows"][0]["attempts"] = None
    result = study.analyse_study(missing_trace, bundle, base_policy="R0", candidate_policy="R1")
    assert any(reason.startswith("STUDY_LIVE_TRACE_ATTEMPTS_MISSING") for reason in result["incomplete"])

    missing_model_digest = copy.deepcopy(good)
    missing_model_digest["models"]["P"].pop("digest")
    result = study.analyse_study(missing_model_digest, bundle, base_policy="R0", candidate_policy="R1")
    assert "STUDY_MODEL_DIGEST_MISSING/P" in result["incomplete"]
