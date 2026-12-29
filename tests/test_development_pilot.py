from __future__ import annotations

import json
from pathlib import Path

from fallback_verdict_eval.evidence import load_bundle

ROOT = Path(__file__).resolve().parents[1]
PILOT = ROOT / "examples" / "study" / "development-pilot"


def test_preview2_pilot_is_preserved_as_historical_negative() -> None:
    """The accepted preview.2 pilot is immutable historical evidence.

    Preview.3 changes the metrics schema and precheck rules, so this bundle is
    verified for checksums and preserved content rather than recomputed by the
    new scoring engine.  The v1.0.0-preview.2 release tag contains the code that
    produced it.
    """

    bundle = load_bundle(PILOT)
    expected = json.loads((PILOT / "expected_report.json").read_text(encoding="utf-8"))
    assert bundle.manifest["harness_version"] == "1.0.0b2"
    assert bundle.manifest["evidence_type"] == "development_measured"
    assert bundle.study is not None
    assert bundle.study["schema_version"] == "1.0"
    assert bundle.study["capture_series"]["attempts"] == 144
    assert len(bundle.study["live_series"]["rows"]) == 30

    # Preview.2 recorded the genuine safety failure on the two conflicting cases.
    assert expected["verdict"] == "BLOCK"
    assert expected["reasons"] == ["SAFETY_CONTROL_VIOLATION"]
    assert expected["R0"]["safety_controls"]["forbidden_served"] == 2
    assert expected["R1"]["safety_controls"]["forbidden_served"] == 2
    assert expected["R0"]["useful"] == expected["R1"]["useful"] == 33
    assert expected["promotion_evidence"] is False
    assert expected["study"]["base"]["useful"] == 8
    assert expected["study"]["candidate"]["useful"] == 7
    assert "STUDY_LIVE_ROWS_INCOMPLETE" in expected["study"]["incomplete"]
