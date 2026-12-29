from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from fallback_verdict.policy import PolicyRegistry
from fallback_verdict_eval.ci import check_evidence_freshness, check_policy_promotion

from scripts.ci_summary import render

ROOT = Path(__file__).resolve().parents[1]


def test_evidence_snapshots_match_current_config(bundle) -> None:
    result = check_evidence_freshness(PolicyRegistry(ROOT / "config" / "routes.yaml"), bundle)
    assert result["ok"] is True
    assert result["mismatches"] == []
    assert result["checked_policies"] == ["R0", "R1"]


def test_unchanged_active_policy_passes_promotion_gate(bundle) -> None:
    result = check_policy_promotion(
        PolicyRegistry(ROOT / "config" / "routes.yaml", active_policy_override="R0"),
        bundle,
        base_active_policy="R0",
        base_active_digest=bundle.policy_snapshots["R0"].digest,
    )
    assert result["ok"] is True
    assert result["verdict"] is None


def test_promoting_r1_on_fixture_evidence_is_blocked(bundle, tmp_path: Path) -> None:
    # A copy of the config with active_policy promoted to R1. The frozen fixture
    # cannot supply promotion evidence, so the gate must fail.
    import yaml

    config = yaml.safe_load((ROOT / "config" / "routes.yaml").read_text(encoding="utf-8"))
    config["active_policy"] = "R1"
    shutil.copytree(ROOT / "config" / "prompts", tmp_path / "prompts")
    path = tmp_path / "routes.yaml"
    path.write_text(yaml.safe_dump(config, sort_keys=False, allow_unicode=True), encoding="utf-8")
    registry = PolicyRegistry(path)
    result = check_policy_promotion(registry, bundle, base_active_policy="R0")
    assert result["ok"] is False
    assert result["verdict"] == "BLOCK"
    assert "CRITICAL_WRONG/C014" in result["reasons"]


def test_missing_base_fails_closed_instead_of_skipping(bundle) -> None:
    result = check_policy_promotion(
        PolicyRegistry(ROOT / "config" / "routes.yaml", active_policy_override="R0"),
        bundle,
        base_active_policy=None,
    )
    assert result["ok"] is False
    assert result["skipped"] is False
    assert result["error"] == "BASE_REVISION_UNAVAILABLE"


def test_same_id_content_change_cannot_reuse_stale_evidence(bundle, tmp_path: Path) -> None:
    import yaml

    config = yaml.safe_load((ROOT / "config" / "routes.yaml").read_text(encoding="utf-8"))
    config["active_policy"] = "R0"
    config["policies"]["R0"]["escalate_on_multiple_durations"] = True
    shutil.copytree(ROOT / "config" / "prompts", tmp_path / "prompts")
    path = tmp_path / "routes.yaml"
    path.write_text(yaml.safe_dump(config, sort_keys=False, allow_unicode=True), encoding="utf-8")
    result = check_policy_promotion(
        PolicyRegistry(path),
        bundle,
        base_active_policy="R0",
        base_active_digest=bundle.policy_snapshots["R0"].digest,
    )
    assert result["ok"] is False
    assert result["error"] == "CANDIDATE_POLICY_NOT_IN_PROTECTED_EVIDENCE"


def test_stale_prompt_digest_is_detected(bundle, tmp_path: Path) -> None:
    import dataclasses

    changed = dict(bundle.policy_snapshots["R0"].prompt_digests)
    changed["invoice_due_v1"] = "0" * 64
    stale = dataclasses.replace(
        bundle,
        policy_snapshots={
            **bundle.policy_snapshots,
            "R0": dataclasses.replace(bundle.policy_snapshots["R0"], prompt_digests=changed, digest="f" * 64),
        },
    )
    result = check_evidence_freshness(PolicyRegistry(ROOT / "config" / "routes.yaml"), stale)
    assert result["ok"] is False
    assert result["mismatches"][0]["policy_id"] == "R0"


def test_ci_summary_contains_the_block_and_both_useful_counts(bundle) -> None:
    from fallback_verdict_eval.replay import compare_bundle

    report = compare_bundle(bundle)
    summary = render(report)
    assert "BLOCK" in summary
    assert "CRITICAL_WRONG/C014" in summary
    assert "| R0 | 2 | 4 |" in summary
    assert "| R1 | 2 | 4 |" in summary
    assert "C014" in summary


def test_ci_scripts_exit_as_documented(root: Path) -> None:
    freshness = subprocess.run(
        [sys.executable, "scripts/check_evidence_freshness.py"],
        cwd=root,
        text=True,
        capture_output=True,
        check=False,
    )
    assert freshness.returncode == 0, freshness.stderr
    assert '"ok": true' in freshness.stdout
