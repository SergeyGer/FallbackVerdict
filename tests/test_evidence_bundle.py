from __future__ import annotations

import dataclasses
import json
import shutil
from pathlib import Path

import pytest
from fallback_verdict_eval.evidence import (
    REQUIRED_PAYLOAD_FILES,
    EvidenceError,
    load_bundle,
    strict_loads,
    verify_checksums,
    write_checksums,
)
from fallback_verdict_eval.replay import ReplayError, compare_bundle, verify_expected_report


def test_bundle_checksums_and_expected_report_verify(bundle_path: Path) -> None:
    bundle = load_bundle(bundle_path)
    assert set(bundle.checksums) == set(REQUIRED_PAYLOAD_FILES)
    report = compare_bundle(bundle)
    verify_expected_report(bundle, report)
    assert bundle.manifest["expected_verdict"] == "BLOCK"


def test_tampered_labels_fail_checksum(bundle_path: Path, tmp_path: Path) -> None:
    target = tmp_path / "four-cases"
    shutil.copytree(bundle_path, target)
    labels = target / "labels.json"
    labels.write_text(labels.read_text(encoding="utf-8").replace('"acceptable_value": 30', '"acceptable_value": 60'), encoding="utf-8")
    with pytest.raises(EvidenceError, match="checksum mismatch for labels.json"):
        load_bundle(target)


def test_tampered_expected_report_fails_semantic_verification_even_with_new_checksums(
    bundle_path: Path, tmp_path: Path
) -> None:
    target = tmp_path / "four-cases"
    shutil.copytree(bundle_path, target)
    report_path = target / "expected_report.json"
    report = strict_loads(report_path.read_text(encoding="utf-8"))
    report["reasons"] = ["NO_REGRESSION"]
    report["verdict"] = "PASS"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    write_checksums(target, list(REQUIRED_PAYLOAD_FILES))
    bundle = load_bundle(target)  # checksums now agree with the modified file
    recomputed = compare_bundle(bundle)
    with pytest.raises(ReplayError):
        verify_expected_report(bundle, recomputed)


def test_manifest_expected_verdict_is_checked(bundle_path: Path, tmp_path: Path) -> None:
    target = tmp_path / "four-cases"
    shutil.copytree(bundle_path, target)
    manifest = strict_loads((target / "manifest.json").read_text(encoding="utf-8"))
    manifest["expected_verdict"] = "PASS"
    (target / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    write_checksums(target, list(REQUIRED_PAYLOAD_FILES))
    bundle = load_bundle(target)
    with pytest.raises(ReplayError, match="expected_verdict"):
        verify_expected_report(bundle, compare_bundle(bundle))


def test_missing_unrelated_cell_does_not_hide_known_block(bundle) -> None:
    captures = {case: dict(lanes) for case, lanes in bundle.captures.items()}
    del captures["C021"]["P"]
    damaged = dataclasses.replace(bundle, captures=captures)
    report = compare_bundle(damaged)
    assert report["verdict"] == "BLOCK"
    assert report["missing"] == ["C021/P"]
    assert report["reasons"] == ["CRITICAL_WRONG/C014"]


def test_missing_critical_cell_makes_result_inconclusive(bundle) -> None:
    captures = {case: dict(lanes) for case, lanes in bundle.captures.items()}
    del captures["C014"]["F"]
    damaged = dataclasses.replace(bundle, captures=captures)
    report = compare_bundle(damaged)
    assert report["schema_version"] == "1.0"
    assert report["harness_version"] == "1.0.0b3"
    assert report["bundle_id"] == "four-cases"
    assert report["evidence_type"] == "authored_fixture"
    assert report["verdict"] == "INCONCLUSIVE"
    assert report["reasons"] == []
    assert report["missing"] == ["C014/F"]
    assert report["critical_wrong"] == []
    assert report["safety_control_violations"] == []
    assert report["scored_cases"] == ["I017", "C021", "I044"]
    assert report["gains"] == []
    assert report["losses"] == []
    assert report["newly_wrong"] == []


def test_strict_json_loads_rejects_duplicates_and_nonfinite() -> None:
    with pytest.raises(ValueError):
        strict_loads('{"a": 1, "a": 2}')
    with pytest.raises(ValueError):
        strict_loads('{"a": NaN}')


def test_verify_checksums_detects_missing_file(bundle_path: Path, tmp_path: Path) -> None:
    target = tmp_path / "four-cases"
    shutil.copytree(bundle_path, target)
    (target / "captures.json").unlink()
    with pytest.raises(EvidenceError, match="missing"):
        verify_checksums(target)
