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
    base_active_digest: str | None = None,
) -> dict[str, Any]:
    """Fail-closed legacy promotion helper.

    The required pull-request gate is the protected-base comparison in
    ``scripts/trusted_compare.py``.  This helper is retained for callers that
    already hold a verified base snapshot and a frozen bundle; it refuses an
    unknown base, a candidate snapshot that is not present in the protected
    evidence, and stale changed content.  It never treats a missing base as an
    initial-history skip.
    """

    current = registry.active()
    base_snapshot = bundle.policy_snapshots.get(base_active_policy) if base_active_policy else None
    result: dict[str, Any] = {
        "ok": False,
        "skipped": False,
        "base_active_policy": base_active_policy,
        "current_active_policy": current.id,
        "verdict": None,
    }
    if not base_active_policy or base_snapshot is None:
        result["reason"] = "No protected base policy snapshot is available; the promotion gate fails closed."
        result["error"] = "BASE_REVISION_UNAVAILABLE"
        return result
    if base_active_digest is not None and base_active_digest != base_snapshot.digest:
        result["reason"] = "The protected base snapshot does not match the verified base revision."
        result["error"] = "BASE_POLICY_DIGEST_MISMATCH"
        return result
    current_snapshot = bundle.policy_snapshots.get(current.id)
    if current_snapshot is None or current_snapshot.digest != current.digest:
        result["reason"] = "The candidate active policy does not match a protected evidence snapshot."
        result["error"] = "CANDIDATE_POLICY_NOT_IN_PROTECTED_EVIDENCE"
        result["verdict"] = "BLOCK"
        return result
    if base_active_policy == current.id:
        if base_active_digest is None:
            result["reason"] = "An unchanged policy id still requires the verified base snapshot digest."
            result["error"] = "BASE_POLICY_DIGEST_REQUIRED"
            return result
        result["ok"] = True
        result["reason"] = "Active policy and content are unchanged."
        result["verdict"] = None
        result["base_policy_digest"] = base_snapshot.digest
        result["candidate_policy_digest"] = current.digest
        return result
    report = compare_bundle(bundle, base_policy=base_active_policy, candidate_policy=current.id)
    verdict = report["verdict"]
    result.update(
        {
            "ok": verdict == "PASS",
            "reason": (
                f"Active policy would change {base_active_policy} -> {current.id}; "
                f"required comparison verdict is {verdict}."
            ),
            "verdict": verdict,
            "reasons": report["reasons"],
            "incomplete_reasons": report.get("incomplete_reasons", []),
            "base_policy_digest": base_snapshot.digest,
            "candidate_policy_digest": current.digest,
        }
    )
    return result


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
