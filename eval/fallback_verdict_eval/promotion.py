"""Protected-base promotion controls.

The trusted Compare job runs this module from the protected base checkout.  The
base revision supplies the evaluator, thresholds, labels, captures and frozen
policy snapshots; the candidate contributes only its configuration and prompt
text.  A candidate policy is promotable only when its active snapshot has the
same content digest as a policy already present in the protected evidence and
the full comparison returns PASS.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import yaml
from fallback_verdict.policy import ConfigError, PolicyRegistry, PolicySnapshot

from fallback_verdict_eval.evidence import EvidenceBundle, EvidenceError, load_bundle
from fallback_verdict_eval.replay import ReplayError, compare_bundle, verify_expected_report

DEMO_BUNDLE = "examples/four-cases"
ACCEPTANCE_BUNDLE = "examples/acceptance"
DEFAULT_CONFIG = "config/routes.yaml"
CANDIDATE_POLICY_NOT_IN_EVIDENCE = "CANDIDATE_POLICY_NOT_IN_PROTECTED_EVIDENCE"


class PromotionError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def is_initial_ref(ref: str | None) -> bool:
    return not ref or set(ref) == {"0"}


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        text=True,
        capture_output=True,
        check=False,
    )


def verify_base_revision(base_root: str | Path, base_ref: str) -> str | None:
    """Return the verified base commit, or None only for the initial history.

    A supplied base that cannot be resolved is an explicit error; it is never
    treated as the initial repository state.
    """

    if is_initial_ref(base_ref):
        return None
    root = Path(base_root)
    resolved = _git(root, "rev-parse", f"{base_ref}^{{commit}}")
    if resolved.returncode != 0:
        raise PromotionError(
            "BASE_REVISION_UNREADABLE",
            f"Cannot read protected base revision {base_ref!r}: {resolved.stderr.strip()}",
        )
    commit = resolved.stdout.strip()
    head = _git(root, "rev-parse", "HEAD")
    if head.returncode != 0:
        raise PromotionError("BASE_CHECKOUT_UNREADABLE", f"Cannot read base checkout HEAD: {head.stderr.strip()}")
    if head.stdout.strip() != commit:
        raise PromotionError(
            "BASE_CHECKOUT_MISMATCH",
            f"Base checkout HEAD {head.stdout.strip()[:12]} does not match protected revision {commit[:12]}.",
        )
    return commit


def select_bundle(base_root: str | Path, bundle_rel: str | None = None) -> tuple[str, Path]:
    root = Path(base_root).resolve()
    if bundle_rel:
        candidate = (root / bundle_rel).resolve()
        if root not in candidate.parents:
            raise PromotionError("BUNDLE_PATH_ESCAPES_BASE", f"Bundle path {bundle_rel!r} escapes the base checkout.")
        if not candidate.is_dir():
            raise PromotionError("BASE_BUNDLE_MISSING", f"Protected base bundle does not exist: {bundle_rel}")
        return str(candidate.relative_to(root)), candidate
    if (root / ACCEPTANCE_BUNDLE / "manifest.json").is_file():
        return ACCEPTANCE_BUNDLE, root / ACCEPTANCE_BUNDLE
    default = root / DEMO_BUNDLE
    if not default.is_dir():
        raise PromotionError("BASE_BUNDLE_MISSING", f"Protected base bundle is missing: {DEMO_BUNDLE}")
    return DEMO_BUNDLE, default


def verify_control(base_root: str | Path) -> dict[str, Any]:
    """Verify the unchanged teaching fixture still reproduces its expected BLOCK."""

    root = Path(base_root)
    try:
        bundle = load_bundle(root / DEMO_BUNDLE)
        report = compare_bundle(bundle)
        verify_expected_report(bundle, report)
    except (EvidenceError, ReplayError, OSError) as exc:
        raise PromotionError("CONTROL_FAILED", f"Protected teaching control failed: {exc}") from exc
    if report.get("verdict") != "BLOCK":
        raise PromotionError(
            "CONTROL_NOT_BLOCK",
            f"Protected teaching control must reproduce BLOCK, received {report.get('verdict')!r}.",
        )
    return report


def _within(root: Path, path: Path) -> bool:
    return path == root or root in path.parents


def validate_candidate_config(candidate_root: str | Path, config_rel: str) -> Path:
    """Validate candidate prompt paths without executing candidate code.

    The candidate tree is extracted as data.  Prompt paths must resolve inside
    that tree, so a candidate cannot point the base evaluator at arbitrary host
    files while the trusted comparison reads its configuration.
    """

    root = Path(candidate_root).resolve()
    config_path = (root / config_rel).resolve()
    if not _within(root, config_path) or not config_path.is_file():
        raise PromotionError("CANDIDATE_CONFIG_MISSING", f"Candidate configuration is missing: {config_rel}")
    if config_path.stat().st_size > 1_000_000:
        raise PromotionError("CANDIDATE_CONFIG_TOO_LARGE", "Candidate configuration exceeds 1 MB.")
    try:
        data = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise PromotionError("CANDIDATE_CONFIG_INVALID", f"Cannot parse candidate configuration: {exc}") from exc
    if not isinstance(data, dict):
        raise PromotionError("CANDIDATE_CONFIG_INVALID", "Candidate configuration must be a YAML object.")
    prompts = data.get("prompts")
    if not isinstance(prompts, dict):
        raise PromotionError("CANDIDATE_PROMPTS_INVALID", "Candidate configuration has no prompts mapping.")
    for task, relative in prompts.items():
        if not isinstance(relative, str) or not relative:
            raise PromotionError("CANDIDATE_PROMPTS_INVALID", f"Prompt path for {task!r} is not a non-empty string.")
        prompt = (config_path.parent / relative).resolve()
        if not _within(root, prompt):
            raise PromotionError(
                "CANDIDATE_PROMPT_ESCAPES_TREE",
                f"Prompt path for {task!r} resolves outside the candidate tree.",
            )
        if not prompt.is_file() or prompt.stat().st_size > 64 * 1024:
            raise PromotionError(
                "CANDIDATE_PROMPT_MISSING",
                f"Prompt for {task!r} is missing or exceeds 64 KiB.",
            )
    return config_path


def load_registry(root: str | Path, config_rel: str) -> PolicyRegistry:
    try:
        return PolicyRegistry(Path(root) / config_rel)
    except ConfigError as exc:
        raise PromotionError("CANDIDATE_CONFIG_INVALID", f"Cannot load configuration {config_rel!r}: {exc}") from exc


def _find_snapshot(bundle: EvidenceBundle, digest: str) -> PolicySnapshot | None:
    for policy_id in (bundle.base_policy, bundle.candidate_policy, *bundle.policy_snapshots):
        snapshot = bundle.policy_snapshots.get(policy_id)
        if snapshot is not None and snapshot.digest == digest:
            return snapshot
    return None


def resolve_config_rel(base_bundle: EvidenceBundle, explicit: str | None) -> str:
    if explicit:
        return explicit
    if isinstance(base_bundle.study, dict):
        profile = base_bundle.study.get("config_profile")
        if isinstance(profile, str) and profile:
            return profile
    return DEFAULT_CONFIG


def evaluate_promotion(
    base_root: str | Path,
    candidate_root: str | Path,
    *,
    base_ref: str = "",
    candidate_ref: str = "",
    bundle_rel: str | None = None,
    config_rel: str | None = None,
) -> dict[str, Any]:
    """Run the protected-base policy promotion decision.

    Returns a structured result.  A promotion that is not supported by the
    protected evidence is a blocked result (``ok=False``); unable-to-evaluate
    and base-integrity failures raise :class:`PromotionError`.
    """

    base_root_path = Path(base_root).resolve()
    candidate_root_path = Path(candidate_root).resolve()
    selected_bundle_rel, bundle_path = select_bundle(base_root_path, bundle_rel)
    try:
        base_bundle = load_bundle(bundle_path)
        base_report = compare_bundle(base_bundle)
        verify_expected_report(base_bundle, base_report)
    except (EvidenceError, ReplayError, OSError) as exc:
        raise PromotionError("BASE_EVIDENCE_INVALID", f"Protected base evidence failed verification: {exc}") from exc

    profile = resolve_config_rel(base_bundle, config_rel)
    base_registry = load_registry(base_root_path, profile)
    base_active = base_registry.active()
    base_snapshot = _find_snapshot(base_bundle, base_active.digest)
    if base_snapshot is None:
        raise PromotionError(
            "BASE_ACTIVE_POLICY_NOT_IN_EVIDENCE",
            f"Base active policy {base_active.id!r} ({base_active.digest[:12]}) is not in the protected evidence bundle.",
        )

    validate_candidate_config(candidate_root_path, profile)
    candidate_registry = load_registry(candidate_root_path, profile)
    candidate_active = candidate_registry.active()

    base_result: dict[str, Any] = {
        "ok": True,
        "promotion_required": False,
        "initial_history": is_initial_ref(base_ref),
        "base_ref": base_ref or None,
        "candidate_ref": candidate_ref or None,
        "base_bundle": selected_bundle_rel,
        "config_profile": profile,
        "base_active_policy": base_active.id,
        "base_active_policy_digest": base_active.digest,
        "candidate_active_policy": candidate_active.id,
        "candidate_active_policy_digest": candidate_active.digest,
        "content_changed": False,
        "name_changed": candidate_active.id != base_active.id,
        "base_evidence_policy": base_snapshot.id,
        "candidate_evidence_policy": None,
        "verdict": None,
        "reasons": [],
        "incomplete_reasons": [],
        "changed_case_ids": [],
        "report_file": None,
    }
    if candidate_active.digest == base_active.digest:
        return {"control": None, "promotion": base_result, "comparison_report": None}

    candidate_snapshot = _find_snapshot(base_bundle, candidate_active.digest)
    base_result.update(
        {
            "promotion_required": True,
            "content_changed": True,
            "candidate_evidence_policy": candidate_snapshot.id if candidate_snapshot is not None else None,
        }
    )
    if candidate_snapshot is None:
        base_result.update(
            {
                "ok": False,
                "verdict": "BLOCK",
                "reasons": [CANDIDATE_POLICY_NOT_IN_EVIDENCE],
                "incomplete_reasons": ["NO_CAPTURE_EVIDENCE_FOR_CANDIDATE_POLICY"],
            }
        )
        return {"control": None, "promotion": base_result, "comparison_report": None}

    try:
        report = compare_bundle(
            base_bundle,
            base_policy=base_snapshot.id,
            candidate_policy=candidate_snapshot.id,
        )
    except (ReplayError, EvidenceError) as exc:
        raise PromotionError("PROMOTION_COMPARISON_FAILED", f"Protected comparison failed: {exc}") from exc
    report["promotion"] = {
        "base_active_policy": base_active.id,
        "base_active_policy_digest": base_active.digest,
        "candidate_active_policy": candidate_active.id,
        "candidate_active_policy_digest": candidate_active.digest,
        "content_changed": True,
        "name_changed": candidate_active.id != base_active.id,
        "base_evidence_policy": base_snapshot.id,
        "candidate_evidence_policy": candidate_snapshot.id,
        "base_config": profile,
        "candidate_config": profile,
        "base_bundle": selected_bundle_rel,
        "base_ref": base_ref or None,
        "candidate_ref": candidate_ref or None,
    }
    changed_ids = sorted(
        set(report.get("gains", []))
        | set(report.get("losses", []))
        | set(report.get("newly_wrong", []))
        | set(report.get("critical_wrong", []))
    )
    base_result.update(
        {
            "ok": report["verdict"] == "PASS",
            "verdict": report["verdict"],
            "reasons": list(report.get("reasons", [])),
            "incomplete_reasons": list(report.get("incomplete_reasons", [])),
            "changed_case_ids": changed_ids,
            "report_file": "promotion-report.json",
        }
    )
    return {"control": None, "promotion": base_result, "comparison_report": report}
