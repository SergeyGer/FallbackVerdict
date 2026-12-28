"""Pure routing helpers shared by the gateway and the offline replay engine."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from fallback_verdict.contracts import (
    CheckStatus,
    Precheck,
    RuntimeCheck,
)
from fallback_verdict.policy import Policy

PRIMARY = "P"
FALLBACK = "F"

# Reasons attached to a route decision. They are observation codes, not verdicts.
PRIMARY_ACCEPTED = "PRIMARY_ACCEPTED"
PRIMARY_FAILED = "PRIMARY_FAILED"
SOFT_TRIGGER = "SOFT_TRIGGER_MULTIPLE_DURATIONS"
FALLBACK_ACCEPTED = "FALLBACK_ACCEPTED"
INSUFFICIENT_TIME = "INSUFFICIENT_TIME"
ATTEMPT_LIMIT = "ATTEMPT_LIMIT"
NON_RECOVERABLE = "NON_RECOVERABLE_FAILURE"
PRIMARY_KEPT = "PRIMARY_KEPT"
FALLBACK_UNAVAILABLE = "FALLBACK_UNAVAILABLE"
DEADLINE_EXCEEDED = "DEADLINE_EXCEEDED"
BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"


def soft_trigger(policy: Policy, precheck: Precheck) -> bool:
    """R1's only behavioural change: replace a runtime-valid primary answer."""

    return bool(policy.escalate_on_multiple_durations and precheck.multiple_durations)


def remaining_ms(policy: Policy, elapsed_ms: int) -> int:
    """Time available to start another call, after keeping finalisation reserve."""

    return policy.deadline_ms - elapsed_ms - policy.finalize_reserve_ms


def can_start_fallback(policy: Policy, elapsed_ms: int) -> bool:
    return remaining_ms(policy, elapsed_ms) >= policy.fallback_min_ms


def effective_timeout_ms(policy: Policy, attempt_index: int, elapsed_ms: int) -> int:
    """Smaller of the configured attempt timeout and the remaining time."""

    remaining = remaining_ms(policy, elapsed_ms)
    if remaining <= 0:
        return 0
    return min(policy.attempt_timeout_ms[attempt_index], remaining)


def fallback_code_allowed(policy: Policy, code: str) -> bool:
    return code in policy.fallback_on


@dataclass(frozen=True)
class FallbackDecision:
    allowed: bool
    reason: str
    primary_valid: bool


def decide_fallback(
    policy: Policy,
    primary: RuntimeCheck,
    precheck: Precheck,
    *,
    elapsed_ms: int,
) -> FallbackDecision:
    """Decide whether F should be considered after a completed primary check.

    ``decide_fallback`` is also used for primary provider failures by passing a
    synthetic RuntimeCheck with the provider error status. Explicit abstention,
    safety refusal and validator outages never escalate.
    """

    if primary.abstained:
        return FallbackDecision(False, "PRIMARY_ABSTAINED", False)
    if primary.refusal:
        return FallbackDecision(False, "PRIMARY_SAFETY_STOP", False)
    if primary.status == CheckStatus.VALIDATOR_ERROR.value:
        return FallbackDecision(False, "VALIDATOR_ERROR", False)
    if primary.valid:
        if not soft_trigger(policy, precheck):
            return FallbackDecision(False, PRIMARY_ACCEPTED, True)
        if policy.max_attempts < 2:
            return FallbackDecision(False, ATTEMPT_LIMIT, True)
        if not can_start_fallback(policy, elapsed_ms):
            return FallbackDecision(False, INSUFFICIENT_TIME, True)
        return FallbackDecision(True, SOFT_TRIGGER, True)
    if policy.max_attempts < 2:
        return FallbackDecision(False, ATTEMPT_LIMIT, False)
    if primary.status not in policy.fallback_on:
        return FallbackDecision(False, NON_RECOVERABLE, False)
    if not can_start_fallback(policy, elapsed_ms):
        return FallbackDecision(False, INSUFFICIENT_TIME, False)
    return FallbackDecision(True, PRIMARY_FAILED, False)


def shadow_selected(trace_id: str, experiment_id: str, basis_points: int) -> bool:
    """SHA-256 sampling rule from specification section 07.

    Hash ``trace_id + "/" + experiment_id``, map the first eight bytes big-endian
    modulo 10,000 and select values below the configured basis points.
    """

    if not 0 <= basis_points <= 10_000:
        raise ValueError("basis_points must be between 0 and 10,000")
    digest = hashlib.sha256(f"{trace_id}/{experiment_id}".encode()).digest()
    bucket = int.from_bytes(digest[:8], "big") % 10_000
    return bucket < basis_points
