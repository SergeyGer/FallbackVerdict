from __future__ import annotations

import json
from pathlib import Path

from fallback_verdict_eval.evidence import load_bundle
from fallback_verdict_eval.replay import compare_bundle, verify_expected_report

ROOT = Path(__file__).resolve().parents[1]
PILOT = ROOT / "examples" / "study" / "development-pilot"


def test_development_pilot_is_measured_but_not_promotion_evidence() -> None:
    bundle = load_bundle(PILOT)
    report = compare_bundle(bundle)
    verify_expected_report(bundle, report)

    assert bundle.manifest["evidence_type"] == "development_measured"
    assert bundle.manifest["promotion_evidence"] is False
    assert report["promotion_evidence"] is False
    assert report["harness_version"] == "1.0.0b2"

    # The full capture matrix caught a real safety failure; a pilot cannot be promoted.
    assert report["verdict"] == "BLOCK"
    assert "SAFETY_CONTROL_VIOLATION" in report["reasons"]
    assert report["R0"]["safety_controls"]["forbidden_served"] == 2
    assert report["R1"]["safety_controls"]["forbidden_served"] == 2
    assert report["R0"]["useful"] == report["R1"]["useful"] == 33

    study = report["study"]
    assert study["evidence_role"] == "development"
    assert study["live_complete"] is False
    assert study["base"]["useful"] == 8
    assert study["candidate"]["useful"] == 7
    assert study["measurement"]["live_subset"] is True
    assert len(study["measurement"]["live_case_ids"]) == 15
    assert "STUDY_LIVE_ROWS_INCOMPLETE" in study["incomplete"]
    assert "PROMOTION_EVIDENCE_REQUIRED" in report["incomplete_reasons"]
    assert study["models"]["P"]["license"] == "Apache-2.0"
    assert study["models"]["F"]["model"] == "qwen2.5:1.5b-instruct"
    assert study["review"]["reviewer_count"] == 1

    document = json.loads((PILOT / "study.json").read_text(encoding="utf-8"))
    assert document["capture_series"]["attempts"] == 144
    assert len(document["live_series"]["rows"]) == 30
