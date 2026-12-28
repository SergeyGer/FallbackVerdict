"""Trusted CI gates used by the required pull-request workflow."""

from __future__ import annotations

from typing import Any

from fallback_verdict.policy import ConfigError, PolicyRegistry

from fallback_verdict_eval.evidence import EvidenceBundle
from fallback_verdict_eval.replay import compare_bundle


def check_policy_promotion(
    registry: PolicyRegistry,
    bundle: EvidenceBundle,
    *,
    base_active_policy: str | None,
) -> dict[str, Any]:
    """Block a change of active_policy unless the required acceptance gates PASS.

    A data-only pull request cannot promote a candidate by editing a fixture:
    the comparison reads the pinned bundle and requires an actual PASS verdict.
    """

    current_active = registry.config.active_policy
    if not base_active_policy:
        return {
            "ok": True,
            "skipped": True,
            "reason": "No protected base revision was supplied; promotion gate skipped for the initial history.",
            "base_active_policy": None,
            "current_active_policy": current_active,
        }
    if base_active_policy == current_active:
        return {
            "ok": True,
            "skipped": False,
            "reason": "Active policy is unchanged.",
            "base_active_policy": base_active_policy,
            "current_active_policy": current_active,
            "verdict": None,
        }
    for policy_id in (base_active_policy, current_active):
        if policy_id not in bundle.policy_snapshots:
            return {
                "ok": False,
                "skipped": False,
                "reason": f"Policy {policy_id!r} is not present in the frozen evidence bundle.",
                "base_active_policy": base_active_policy,
                "current_active_policy": current_active,
                "verdict": None,
            }
    report = compare_bundle(bundle, base_policy=base_active_policy, candidate_policy=current_active)
    verdict = report["verdict"]
    return {
        "ok": verdict == "PASS",
        "skipped": False,
        "reason": (
            f"Active policy would change {base_active_policy} -> {current_active}; "
            f"required comparison verdict is {verdict}."
        ),
        "base_active_policy": base_active_policy,
        "current_active_policy": current_active,
        "verdict": verdict,
        "reasons": report["reasons"],
        "incomplete_reasons": report.get("incomplete_reasons", []),
    }


def check_evidence_freshness(registry: PolicyRegistry, bundle: EvidenceBundle) -> dict[str, Any]:
    """Require config policy snapshots to match the frozen evidence snapshots."""

    mismatches: list[dict[str, Any]] = []
    checked: list[str] = []
    for policy_id, bundle_snapshot in bundle.policy_snapshots.items():
        try:
            current = registry.snapshot(policy_id)
        except ConfigError:
            mismatches.append(
                {
                    "policy_id": policy_id,
                    "field": "snapshot",
                    "bundle": bundle_snapshot.digest,
                    "current": None,
                    "message": "Policy exists in the frozen bundle but not in the current configuration.",
                }
            )
            continue
        checked.append(policy_id)
        if current.digest != bundle_snapshot.digest:
            mismatches.append(
                {
                    "policy_id": policy_id,
                    "field": "policy_snapshot",
                    "bundle": bundle_snapshot.digest,
                    "current": current.digest,
                    "message": "Policy, provider or prompt settings differ from the frozen bundle.",
                }
            )
    return {
        "ok": not mismatches,
        "checked_policies": checked,
        "mismatches": mismatches,
        "reason": (
            "Frozen evidence matches the current policy, prompt and provider snapshots."
            if not mismatches
            else "Frozen evidence is stale; recapture and review before promoting model, prompt or policy changes."
        ),
    }
