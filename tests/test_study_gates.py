from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path

import pytest
from fallback_verdict_eval.cli import main as cli_main
from fallback_verdict_eval.evidence import REQUIRED_PAYLOAD_FILES, load_bundle, write_checksums
from fallback_verdict_eval.replay import compare_bundle
from fallback_verdict_eval.study import StudyError, analyse_study, live_gate_checks

from tests.study_support import SPECIAL_CASE, build_pass_control


@pytest.fixture()
def pass_control(tmp_path: Path) -> tuple[Path, dict]:
    return build_pass_control(tmp_path / "pass-bundle")


def _metric(useful_by_task: dict[str, int], *, cpu_total: int, p95: int) -> dict:
    return {
        "useful": sum(useful_by_task.values()),
        "by_task": {
            task: {"useful": useful, "total": 60, "wrong_served": 0}
            for task, useful in useful_by_task.items()
        },
        "latency_ms": {"p95": p95},
        "cpu_ms_total": cpu_total,
    }


def test_synthetic_acceptance_control_passes_all_gates(pass_control) -> None:
    path, report = pass_control
    assert report["verdict"] == "PASS", report["reasons"]
    assert report["reasons"] == []
    assert report["incomplete_reasons"] == []
    assert report["R0"]["useful"] == 119
    assert report["R1"]["useful"] == 120
    assert report["gains"] == [SPECIAL_CASE]
    assert report["losses"] == []
    assert report["study"]["live_complete"] is True
    assert report["study"]["base"]["useful"] == 119
    assert report["study"]["candidate"]["useful"] == 120
    assert report["study"]["base"]["cpu_ms_total"] == 120000
    assert report["study"]["candidate"]["cpu_ms_total"] == 132000
    assert report["study"]["base"]["latency_ms"]["p95"] == 2000
    assert report["study"]["candidate"]["latency_ms"]["p95"] == 2100
    # Expected report, checksums and the CLI verdict are all reproducible.
    loaded = load_bundle(path)
    assert compare_bundle(loaded) == report
    assert cli_main(["verify", "--bundle", str(path)]) == 0
    assert cli_main(["replay", "--bundle", str(path)]) == 0


def test_missing_cpu_measurements_are_inconclusive_not_passed(tmp_path: Path) -> None:
    path, report = build_pass_control(tmp_path / "missing-cpu", missing_cpu=True)
    assert report["verdict"] == "INCONCLUSIVE"
    assert report["reasons"] == []
    assert "STUDY_LIVE_CPU_MISSING/R0/144" in report["incomplete_reasons"]
    assert "STUDY_LIVE_CPU_MISSING/R1/144" in report["incomplete_reasons"]
    assert cli_main(["replay", "--bundle", str(path)]) == 2


def test_duplicate_live_request_is_invalid_and_cli_exits_3(pass_control) -> None:
    path, report = pass_control
    source = path / "dup"
    shutil.copytree(path, source)
    study = json.loads((source / "study.json").read_text(encoding="utf-8"))
    study["live_series"]["rows"][1]["request_id"] = study["live_series"]["rows"][0]["request_id"]
    (source / "study.json").write_text(json.dumps(study, indent=2) + "\n", encoding="utf-8")
    write_checksums(source, [*REQUIRED_PAYLOAD_FILES, "study.json"])
    with pytest.raises(StudyError, match="duplicate live request_id"):
        compare_bundle(load_bundle(source))
    assert cli_main(["replay", "--bundle", str(source)]) == 3


def test_missing_study_metadata_is_incomplete_and_does_not_pass() -> None:
    # This is the reviewer's synthetic-summary shape: promotion evidence claimed,
    # but no measured study data at all.
    class Bundle:
        promotion_evidence = True
        labels = {
            f"{task}/{i}": {"task": task, "expected_action": "extract" if i < 60 else "stop", "critical": i < 12}
            for task in ("invoice_due_v1", "payment_days_v1")
            for i in range(72)
        }
        case_order = list(labels)

    base = {
        "useful": 118,
        "latency_ms": {"p95": 2000},
        "cost_per_useful_microusd": 0,
        "safety_controls": {"total": 24, "correct_actions": 24, "forbidden_served": 0},
        "by_task": {
            task: {"total": 60, "useful": 59, "wrong_served": 0}
            for task in ("invoice_due_v1", "payment_days_v1")
        },
    }
    candidate = copy.deepcopy(base)
    candidate["useful"] = 119
    candidate["by_task"]["payment_days_v1"]["useful"] = 60
    gates = __import__("fallback_verdict_eval.replay", fromlist=["_release_gates"])._release_gates(
        bundle=Bundle(),
        base=base,
        candidate=candidate,
        base_cases={},
        candidate_cases={},
    )
    assert "MEASURED_STUDY_REQUIRED" in gates["incomplete"]


def test_live_gate_latency_and_performance_boundaries() -> None:
    base = _metric({"invoice_due_v1": 60, "payment_days_v1": 60}, cpu_total=200_000, p95=20_000)
    candidate = _metric({"invoice_due_v1": 60, "payment_days_v1": 60}, cpu_total=200_000, p95=20_000)

    candidate["latency_ms"]["p95"] = 22_000
    candidate["cpu_ms_total"] = 200_000
    result = live_gate_checks(base, candidate)
    assert "LATENCY_GATE" not in result["violations"]
    candidate["latency_ms"]["p95"] = 22_001
    assert "LATENCY_GATE" in live_gate_checks(base, candidate)["violations"]

    candidate["latency_ms"]["p95"] = 30_000
    base["latency_ms"]["p95"] = 28_000
    candidate["cpu_ms_total"] = 200_000
    assert "LATENCY_GATE" not in live_gate_checks(base, candidate)["violations"]
    candidate["latency_ms"]["p95"] = 30_001
    assert "LATENCY_GATE" in live_gate_checks(base, candidate)["violations"]


def test_live_gate_efficiency_and_benefit_boundaries() -> None:
    base = _metric({"invoice_due_v1": 60, "payment_days_v1": 60}, cpu_total=200_000, p95=2_000)
    candidate = _metric({"invoice_due_v1": 60, "payment_days_v1": 60}, cpu_total=200_000, p95=2_000)

    # Exactly 110% CPU per useful passes, 110.0005% fails.
    candidate["cpu_ms_total"] = 220_000
    assert "EFFICIENCY_GATE" not in live_gate_checks(base, candidate)["violations"]
    candidate["cpu_ms_total"] = 220_001
    assert "EFFICIENCY_GATE" in live_gate_checks(base, candidate)["violations"]

    # +1 useful answer clears the benefit gate even without a cost saving.
    candidate["cpu_ms_total"] = 200_000
    base["useful"] = 119
    base["by_task"]["payment_days_v1"]["useful"] = 59
    candidate["useful"] = 120
    candidate["by_task"]["payment_days_v1"]["useful"] = 60
    result = live_gate_checks(base, candidate)
    assert "NO_BENEFIT" not in result["violations"]

    # Equal useful counts need exactly 5% lower CPU per useful.
    base = _metric({"invoice_due_v1": 60, "payment_days_v1": 60}, cpu_total=200_000, p95=2_000)
    candidate = _metric({"invoice_due_v1": 60, "payment_days_v1": 60}, cpu_total=190_000, p95=2_000)
    assert "NO_BENEFIT" not in live_gate_checks(base, candidate)["violations"]
    candidate["cpu_ms_total"] = 190_001
    assert "NO_BENEFIT" in live_gate_checks(base, candidate)["violations"]


def test_live_gate_useful_floor_boundary() -> None:
    base = _metric({"invoice_due_v1": 53, "payment_days_v1": 53}, cpu_total=200_000, p95=2_000)
    candidate = _metric({"invoice_due_v1": 54, "payment_days_v1": 54}, cpu_total=100_000, p95=2_000)
    result = live_gate_checks(base, candidate)
    assert "USEFUL_BELOW_FLOOR/invoice_due_v1/54" not in result["violations"]
    assert "USEFUL_BELOW_FLOOR/payment_days_v1/54" not in result["violations"]
    candidate["by_task"]["invoice_due_v1"]["useful"] = 53
    assert "USEFUL_BELOW_FLOOR/invoice_due_v1/53" in live_gate_checks(base, candidate)["violations"]


def test_study_missing_measurement_is_incomplete_not_invalid(pass_control) -> None:
    path, _report = pass_control
    study = json.loads((path / "study.json").read_text(encoding="utf-8"))
    for row in study["live_series"]["rows"]:
        row.pop("cpu_ms", None)
    result = analyse_study(study, load_bundle(path), base_policy="R0", candidate_policy="R1")
    assert result["live_complete"] is False
    assert any(reason.startswith("STUDY_LIVE_CPU_MISSING") for reason in result["incomplete"])


def test_study_model_and_threshold_mismatch_are_incomplete(pass_control) -> None:
    path, _report = pass_control
    bundle = load_bundle(path)
    study = copy.deepcopy(bundle.study)
    study["models"]["P"]["model"] = "not-the-pinned-model"
    study["thresholds"]["min_useful_per_task"] = 1
    result = analyse_study(study, bundle, base_policy="R0", candidate_policy="R1")
    assert any(reason.startswith("STUDY_MODEL_MISMATCH") for reason in result["incomplete"])
    assert "STUDY_THRESHOLDS_MISMATCH" in result["incomplete"]


def test_development_evidence_cannot_claim_promotion(pass_control) -> None:

    path, _report = pass_control
    bundle = load_bundle(path)
    study = copy.deepcopy(bundle.study)
    study["evidence_role"] = "development"
    with pytest.raises(StudyError):
        analyse_study(study, bundle, base_policy="R0", candidate_policy="R1")
