from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def _fv(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "fallback_verdict_eval", *args],
        cwd=root,
        text=True,
        capture_output=True,
        check=False,
    )


def test_replay_block_exit_code_and_human_output(root: Path) -> None:
    result = _fv(root, "replay", "--bundle", "examples/four-cases")
    assert result.returncode == 1, result.stderr
    assert "VERDICT: BLOCK" in result.stdout
    assert "CRITICAL_WRONG/C014" in result.stdout
    assert "2/4 useful" in result.stdout


def test_verify_distinguishes_faithful_block_from_replay(root: Path) -> None:
    verified = _fv(root, "verify", "--bundle", "examples/four-cases")
    assert verified.returncode == 0, verified.stderr
    assert "checksums OK" in verified.stdout
    assert "Expected report reproduced: BLOCK" in verified.stdout
    replayed = _fv(root, "replay", "--bundle", "examples/four-cases", "--json")
    assert replayed.returncode == 1


def test_control_with_trigger_disabled_restores_c014_and_inconclusive(root: Path) -> None:
    result = _fv(
        root,
        "replay",
        "--bundle",
        "examples/four-cases",
        "--candidate-override",
        "escalate_on_multiple_durations=false",
        "--json",
    )
    assert result.returncode == 2, result.stderr
    report = json.loads(result.stdout)
    assert report["verdict"] == "INCONCLUSIVE"
    assert report["reasons"] == []
    assert report["incomplete_reasons"] == ["PROMOTION_EVIDENCE_REQUIRED"]
    assert report["gains"] == [] and report["losses"] == []
    assert report["R1"]["cases"]["C014"]["outcome"] == "useful"
    assert report["R1"]["cases"]["C021"]["outcome"] == "wrong"
    assert report["R1"]["cases"]["C014"]["served_by"] == "P"


def test_explain_json_exposes_check_vs_label(root: Path) -> None:
    result = _fv(root, "explain", "--bundle", "examples/four-cases", "--case", "C014", "--json")
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["case_id"] == "C014"
    assert data["policy_order"] == ["R0", "R1"]
    assert data["policies"]["R0"]["outcome"] == "useful"
    assert data["policies"]["R1"]["outcome"] == "wrong"
    assert data["policies"]["R0"]["captured"]["F"]["check"] == "PASS"
    assert data["policies"]["R0"]["captured"]["F"]["outcome"] == "wrong"
    assert any("runtime check" in item for item in data["why"])
    assert data["case_diff"]["is_loss"] is True


def test_export_test_creates_self_contained_fixture(root: Path, tmp_path: Path) -> None:
    out = tmp_path / "regressions"
    result = _fv(root, "export-test", "--bundle", "examples/four-cases", "--case", "C014", "--out", str(out))
    assert result.returncode == 0, result.stderr
    assert (out / "C014" / "case.json").is_file()
    assert (out / "C014" / "test_C014.py").is_file()
    assert (out / "C014" / "README.md").is_file()
    fixture = json.loads((out / "C014" / "case.json").read_text(encoding="utf-8"))
    assert fixture["label"]["expected_action"] == "extract"
    assert fixture["expected"]["baseline"]["outcome"] == "useful"
    assert fixture["expected"]["candidate_observed"]["outcome"] == "wrong"
    assert fixture["policy_predicate"]["id"] == "no-harmful-replacement"


def test_unknown_case_is_an_execution_error_exit_3(root: Path) -> None:
    result = _fv(root, "explain", "--bundle", "examples/four-cases", "--case", "NOPE")
    assert result.returncode == 3
    assert "fv: error" in result.stderr


def test_unknown_override_is_rejected(root: Path) -> None:
    result = _fv(
        root,
        "replay",
        "--bundle",
        "examples/four-cases",
        "--candidate-override",
        "fallback_on=[]",
    )
    assert result.returncode == 3
    assert "unsupported policy override" in result.stderr


def test_replay_json_is_deterministic(root: Path) -> None:
    first = _fv(root, "replay", "--bundle", "examples/four-cases", "--json")
    second = _fv(root, "replay", "--bundle", "examples/four-cases", "--json")
    assert first.returncode == second.returncode == 1
    assert first.stdout == second.stdout


def test_usage_error_uses_exit_3(root: Path) -> None:
    result = _fv(root, "replay")
    assert result.returncode == 3
    assert "usage:" in result.stderr
