from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from fallback_verdict_eval.regression import export_regression, run_case_fixture


def test_exported_fixture_is_self_contained_and_replays_both_policies(bundle, tmp_path: Path) -> None:
    paths = export_regression(bundle, "C014", tmp_path)
    fixture = json.loads(paths["case"].read_text(encoding="utf-8"))
    assert fixture["case_id"] == "C014"
    assert fixture["label"]["critical"] is True
    assert fixture["responses"]["P"]["http_status"] == 200
    assert fixture["responses"]["F"]["http_status"] == 200
    assert set(fixture["policy_snapshots"]) == {"R0", "R1"}
    assert fixture["expected"]["allowed_action"] == "extract"
    assert fixture["expected"]["baseline"] == {"outcome": "useful", "served_by": "P", "terminal": "ANSWER"}
    assert fixture["expected"]["candidate_observed"]["outcome"] == "wrong"
    r0 = run_case_fixture(paths["case"], "R0")
    r1 = run_case_fixture(paths["case"], "R1")
    assert r0["outcome"] == "useful"
    assert r1["outcome"] == "wrong"
    assert r1["captured"]["F"]["check"] == "PASS"


def test_generated_pytest_passes_r0_and_fails_r1(bundle, tmp_path: Path) -> None:
    paths = export_regression(bundle, "C014", tmp_path)
    base = subprocess.run(
        [sys.executable, "-m", "pytest", str(paths["test"]), "-k", "R0", "-q", "-p", "no:cacheprovider", "-W", "ignore"],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        check=False,
    )
    candidate = subprocess.run(
        [sys.executable, "-m", "pytest", str(paths["test"]), "-k", "R1", "-q", "-p", "no:cacheprovider", "-W", "ignore"],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        check=False,
    )
    assert base.returncode == 0, base.stdout + base.stderr
    assert candidate.returncode == 1, candidate.stdout + candidate.stderr
    assert "C014 regression under policy R1" in candidate.stdout
    assert "expected 'useful', got 'wrong'" in candidate.stdout
