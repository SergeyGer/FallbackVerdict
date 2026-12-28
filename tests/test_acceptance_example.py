from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def _run(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(root / "FallbackVerdict_Acceptance_Example.py"), *args],
        cwd=root,
        text=True,
        capture_output=True,
        check=False,
    )


def test_acceptance_example_self_test(root: Path) -> None:
    result = _run(root, "--self-test")
    assert result.returncode == 0, result.stderr
    assert "OK" in result.stderr or "OK" in result.stdout


def test_acceptance_example_blocks_the_candidate(root: Path) -> None:
    result = _run(root)
    assert result.returncode == 1
    assert "2/4 useful" in result.stdout
    assert "BLOCK" in result.stdout
    assert "CRITICAL_WRONG/C014" in result.stdout


def test_acceptance_example_json_contract(root: Path) -> None:
    result = _run(root, "--json")
    assert result.returncode == 1
    report = json.loads(result.stdout)
    assert report["verdict"] == "BLOCK"
    assert (report["R0"]["useful"], report["R1"]["useful"]) == (2, 2)
    assert report["gains"] == ["C021"]
    assert report["losses"] == ["C014"]
    assert report["R0"]["simulated_cost"] == 1200
    assert report["R1"]["simulated_cost"] == 2000
