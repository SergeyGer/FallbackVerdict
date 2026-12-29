from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from fallback_verdict_eval.promotion import (
    CANDIDATE_POLICY_NOT_IN_EVIDENCE,
    PromotionError,
    evaluate_promotion,
    verify_base_revision,
    verify_control,
)

from tests.study_support import build_pass_control
from tests.support import ROOT, copy_config


def _config_variant(tmp_path: Path, mutate) -> Path:
    copy_config(tmp_path, mutate)
    return tmp_path


def _set_active(policy_id: str):
    def mutate(data: dict) -> None:
        data["active_policy"] = policy_id

    return mutate


def _pinned_base(tmp_path: Path) -> Path:
    """A frozen protected-base root with R0 active, independent of the candidate branch."""

    base = tmp_path / "base"
    shutil.copytree(ROOT / "config", base / "config")
    config_path = base / "config" / "routes.yaml"
    data = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    data["active_policy"] = "R0"
    config_path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    shutil.copytree(ROOT / "examples" / "four-cases", base / "examples" / "four-cases")
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=base, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=base, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.invalid"], cwd=base, check=True)
    subprocess.run(["git", "add", "-A"], cwd=base, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "protected base"], cwd=base, check=True)
    return base


def test_unchanged_active_policy_is_not_a_promotion(tmp_path: Path) -> None:
    candidate = _config_variant(tmp_path / "candidate", _set_active("R0"))
    result = evaluate_promotion(_pinned_base(tmp_path), candidate, base_ref="base", candidate_ref="head")
    promotion = result["promotion"]
    assert promotion["ok"] is True
    assert promotion["promotion_required"] is False
    assert promotion["content_changed"] is False
    assert promotion["base_active_policy"] == promotion["candidate_active_policy"] == "R0"
    assert result["comparison_report"] is None


def test_promoting_r1_on_four_case_fixture_is_blocked(tmp_path: Path) -> None:
    candidate = _config_variant(tmp_path / "candidate", _set_active("R1"))
    result = evaluate_promotion(_pinned_base(tmp_path), candidate, base_ref="base", candidate_ref="head")
    promotion = result["promotion"]
    assert promotion["ok"] is False
    assert promotion["promotion_required"] is True
    assert promotion["verdict"] == "BLOCK"
    assert "CRITICAL_WRONG/C014" in promotion["reasons"]
    assert promotion["changed_case_ids"] == ["C014", "C021"]
    assert promotion["base_evidence_policy"] == "R0"
    assert promotion["candidate_evidence_policy"] == "R1"
    assert result["comparison_report"]["promotion"]["base_active_policy"] == "R0"


def test_modified_rule_with_same_policy_id_is_blocked(tmp_path: Path) -> None:
    def mutate(data: dict) -> None:
        data["active_policy"] = "R0"
        data["policies"]["R0"]["escalate_on_multiple_durations"] = True

    candidate = _config_variant(tmp_path / "candidate", mutate)
    result = evaluate_promotion(_pinned_base(tmp_path), candidate, base_ref="base", candidate_ref="head")
    promotion = result["promotion"]
    assert promotion["ok"] is False
    assert promotion["promotion_required"] is True
    assert promotion["base_active_policy"] == promotion["candidate_active_policy"] == "R0"
    assert promotion["content_changed"] is True
    assert promotion["verdict"] == "BLOCK"
    assert CANDIDATE_POLICY_NOT_IN_EVIDENCE in promotion["reasons"]


def test_stale_prompt_is_blocked(tmp_path: Path) -> None:
    candidate = _config_variant(tmp_path / "candidate", _set_active("R0"))
    prompt = candidate / "config" / "prompts" / "default" / "invoice_due_v1.txt"
    prompt.write_text(prompt.read_text(encoding="utf-8") + "\nExtra instruction.\n", encoding="utf-8")
    result = evaluate_promotion(_pinned_base(tmp_path), candidate, base_ref="base", candidate_ref="head")
    promotion = result["promotion"]
    assert promotion["ok"] is False
    assert promotion["base_active_policy"] == promotion["candidate_active_policy"] == "R0"
    assert CANDIDATE_POLICY_NOT_IN_EVIDENCE in promotion["reasons"]


def test_fully_consistent_acceptance_control_passes_promotion(tmp_path: Path) -> None:
    base = tmp_path / "base"
    _path, report = build_pass_control(base)
    assert report["verdict"] == "PASS"
    payload = base / "examples" / "acceptance"
    payload.mkdir(parents=True)
    for name in (
        "manifest.json",
        "sources.json",
        "captures.json",
        "labels.json",
        "policies.json",
        "study.json",
        "expected_report.json",
        "checksums.sha256",
    ):
        shutil.move(str(base / name), str(payload / name))
    shutil.copytree(ROOT / "examples" / "four-cases", base / "examples" / "four-cases")

    candidate = tmp_path / "candidate"
    shutil.copytree(base / "ollama-config", candidate / "ollama-config")
    config_path = candidate / "ollama-config" / "routes.yaml"
    data = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    data["active_policy"] = "R1"
    config_path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")

    assert verify_control(base)["verdict"] == "BLOCK"
    result = evaluate_promotion(base, candidate, bundle_rel="examples/acceptance")
    promotion = result["promotion"]
    assert promotion["ok"] is True, promotion
    assert promotion["promotion_required"] is True
    assert promotion["verdict"] == "PASS"
    assert promotion["base_active_policy"] == "R0"
    assert promotion["candidate_active_policy"] == "R1"
    assert promotion["candidate_evidence_policy"] == "R1"
    assert result["comparison_report"]["study"]["evidence_role"] == "acceptance"


def test_trusted_compare_extracts_candidate_config_from_git_archive(tmp_path: Path) -> None:
    reports = tmp_path / "reports"
    base = _pinned_base(tmp_path)
    completed = subprocess.run(
        [
            sys.executable,
            "scripts/trusted_compare.py",
            "--base-root",
            str(base),
            "--base-ref",
            "HEAD",
            "--candidate-ref",
            "HEAD",
            "--report-dir",
            str(reports),
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr + completed.stdout
    result = json.loads((reports / "promotion-result.json").read_text(encoding="utf-8"))
    assert result["ok"] is True
    assert result["promotion_required"] is False
    assert result["base_active_policy"] == "R0"
    assert result["candidate_active_policy"] == "R0"
    assert (reports / "compare-report.json").is_file()


def test_current_candidate_is_checked_against_frozen_four_case() -> None:
    from fallback_verdict.policy import PolicyRegistry
    from fallback_verdict_eval.ci import check_policy_promotion
    from fallback_verdict_eval.evidence import load_bundle

    registry = PolicyRegistry(ROOT / "config" / "routes.yaml")
    bundle = load_bundle(ROOT / "examples" / "four-cases")
    result = check_policy_promotion(
        registry,
        bundle,
        base_active_policy="R0",
        base_active_digest=bundle.policy_snapshots["R0"].digest,
    )
    if registry.active().id == "R0":
        assert result["ok"] is True
    else:
        assert result["ok"] is False
        assert result["verdict"] == "BLOCK"


def test_unreadable_base_revision_is_an_explicit_error() -> None:
    with pytest.raises(PromotionError) as exc:
        verify_base_revision(ROOT, "f" * 40)
    assert exc.value.code == "BASE_REVISION_UNREADABLE"
    assert verify_base_revision(ROOT, "0" * 40) is None


def test_trusted_compare_script_writes_reports_on_blocked_and_invalid(tmp_path: Path) -> None:
    candidate = _config_variant(tmp_path / "candidate", _set_active("R1"))
    base = _pinned_base(tmp_path)
    reports = tmp_path / "reports"
    completed = subprocess.run(
        [
            sys.executable,
            "scripts/trusted_compare.py",
            "--base-root",
            str(base),
            "--base-ref",
            "HEAD",
            "--candidate-config-dir",
            str(candidate),
            "--report-dir",
            str(reports),
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 1, completed.stderr
    result = json.loads((reports / "promotion-result.json").read_text(encoding="utf-8"))
    assert result["ok"] is False and result["verdict"] == "BLOCK"
    assert "CRITICAL_WRONG/C014" in result["reasons"]
    assert result["changed_case_ids"] == ["C014", "C021"]
    assert (reports / "promotion-report.json").is_file()
    assert json.loads((reports / "promotion-report.json").read_text(encoding="utf-8"))["verdict"] == "BLOCK"
    assert json.loads((reports / "compare-report.json").read_text(encoding="utf-8"))["verdict"] == "BLOCK"
    assert (reports / "summary.md").is_file()

    bad = subprocess.run(
        [
            sys.executable,
            "scripts/trusted_compare.py",
            "--base-root",
            str(base),
            "--base-ref",
            "f" * 40,
            "--candidate-config-dir",
            str(candidate),
            "--report-dir",
            str(tmp_path / "bad"),
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    assert bad.returncode == 3
    error = json.loads((tmp_path / "bad" / "promotion-result.json").read_text(encoding="utf-8"))
    assert error["error"]["code"] == "BASE_REVISION_UNREADABLE"
