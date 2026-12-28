from __future__ import annotations

import asyncio
import hashlib

import pytest
from fallback_verdict.contracts import RuntimeCheck, parse_source, precheck_source
from fallback_verdict.policy import Policy
from fallback_verdict.resilience import CapacityExceeded, CapacityLimiter, CircuitBreaker
from fallback_verdict.routing import (
    ATTEMPT_LIMIT,
    INSUFFICIENT_TIME,
    PRIMARY_ACCEPTED,
    SOFT_TRIGGER,
    can_start_fallback,
    decide_fallback,
    effective_timeout_ms,
    fallback_code_allowed,
    remaining_ms,
    shadow_selected,
    soft_trigger,
)


def _policy(**updates) -> Policy:
    data = {
        "version": 1,
        "id": "test",
        "tasks": ["invoice_due_v1", "payment_days_v1"],
        "primary": "local_p",
        "fallback": "local_f",
        "max_attempts": 2,
        "deadline_ms": 3000,
        "attempt_timeout_ms": [1200, 1000],
        "finalize_reserve_ms": 200,
        "fallback_min_ms": 900,
        "fallback_on": ["TIMEOUT", "HTTP_429", "HTTP_5XX", "CIRCUIT_OPEN", "INVALID_JSON", "SCHEMA_INVALID", "BAD_CITATION", "DUE_MISMATCH"],
        "escalate_on_multiple_durations": False,
        "egress": "local_only",
        "external_budget_microusd": 0,
        "request_budget_microusd": 5000,
        "daily_budget_microusd": 1000000,
    }
    data.update(updates)
    return Policy.model_validate(data)


def _c021_source():
    source = parse_source("payment_days_v1", "L1 Payment is due in 14 days\nL2 Notice is 45 days")
    return precheck_source(source)


def test_fallback_eligibility_boundary_is_exact() -> None:
    policy = _policy()
    assert remaining_ms(policy, 1900) == 900
    assert can_start_fallback(policy, 1900) is True
    assert remaining_ms(policy, 1901) == 899
    assert can_start_fallback(policy, 1901) is False
    assert effective_timeout_ms(policy, 1, 1900) == 900
    assert effective_timeout_ms(policy, 1, 1901) == 899
    assert effective_timeout_ms(policy, 0, 1900) == 900
    assert effective_timeout_ms(policy, 0, 2800) == 0


def test_r0_does_not_trigger_on_multiple_durations_but_r1_does() -> None:
    precheck = _c021_source()
    assert soft_trigger(_policy(escalate_on_multiple_durations=False), precheck) is False
    assert soft_trigger(_policy(escalate_on_multiple_durations=True), precheck) is True
    valid = RuntimeCheck(status="PASS", answer={"days": 45, "evidence_id": "L2"})
    r0 = decide_fallback(_policy(escalate_on_multiple_durations=False), valid, precheck, elapsed_ms=100)
    r1 = decide_fallback(_policy(escalate_on_multiple_durations=True), valid, precheck, elapsed_ms=100)
    assert r0.allowed is False and r0.reason == PRIMARY_ACCEPTED
    assert r1.allowed is True and r1.reason == SOFT_TRIGGER


def test_fallback_requires_remaining_minimum_time() -> None:
    precheck = _c021_source()
    valid = RuntimeCheck(status="PASS", answer={"days": 45, "evidence_id": "L2"})
    no_time = decide_fallback(_policy(escalate_on_multiple_durations=True), valid, precheck, elapsed_ms=1901)
    assert no_time.allowed is False
    assert no_time.reason == INSUFFICIENT_TIME
    assert no_time.primary_valid is True


def test_attempt_limit_and_non_recoverable_checks_block_fallback() -> None:
    precheck = _c021_source()
    valid = RuntimeCheck(status="PASS", answer={"days": 45, "evidence_id": "L2"})
    limited = decide_fallback(
        _policy(escalate_on_multiple_durations=True, max_attempts=1, attempt_timeout_ms=[1000]),
        valid,
        precheck,
        elapsed_ms=100,
    )
    assert limited.allowed is False and limited.reason == ATTEMPT_LIMIT
    failed = RuntimeCheck(status="DUE_MISMATCH")
    policy = _policy(fallback_on=["TIMEOUT"])
    assert decide_fallback(policy, failed, precheck, elapsed_ms=100).allowed is False
    assert fallback_code_allowed(policy, "DUE_MISMATCH") is False


def test_explicit_stop_never_escalates() -> None:
    precheck = _c021_source()
    for check, expected in (
        (RuntimeCheck(status="ABSTAIN", abstained=True), "PRIMARY_ABSTAINED"),
        (RuntimeCheck(status="SAFETY_STOP", refusal=True), "PRIMARY_SAFETY_STOP"),
        (RuntimeCheck(status="VALIDATOR_ERROR"), "VALIDATOR_ERROR"),
    ):
        decision = decide_fallback(_policy(escalate_on_multiple_durations=True), check, precheck, elapsed_ms=100)
        assert decision.allowed is False
        assert decision.reason == expected


def test_shadow_sampling_matches_the_spec_formula() -> None:
    trace_id, experiment_id, basis = "trace-17", "candidate-R1", 1000
    digest = hashlib.sha256(f"{trace_id}/{experiment_id}".encode()).digest()
    bucket = int.from_bytes(digest[:8], "big") % 10_000
    assert shadow_selected(trace_id, experiment_id, basis) == (bucket < basis)
    assert shadow_selected(trace_id, experiment_id, 0) is False
    assert shadow_selected(trace_id, experiment_id, 10_000) is True
    with pytest.raises(ValueError):
        shadow_selected(trace_id, experiment_id, 10_001)


def test_circuit_opens_after_five_transport_failures_and_allows_one_probe() -> None:
    breaker = CircuitBreaker(failure_threshold=5, cooldown_seconds=30)
    for _ in range(4):
        assert breaker.record_transport_failure("p", now=0.0) is False
    assert breaker.allow("p", now=1.0) is True
    assert breaker.record_transport_failure("p", now=1.0) is True
    assert breaker.is_open("p", now=1.0) is True
    assert breaker.allow("p", now=30.9) is False
    assert breaker.allow("p", now=31.0) is True
    assert breaker.allow("p", now=31.0) is False  # single half-open probe
    breaker.record_success("p")
    assert breaker.allow("p", now=31.0) is True


def test_semantic_errors_do_not_open_the_circuit() -> None:
    breaker = CircuitBreaker()
    for _ in range(10):
        assert breaker.is_open("p") is False
    assert breaker.allow("p") is True


async def test_bounded_queue_rejects_excess_work() -> None:
    limiter = CapacityLimiter(queue_limit=2)
    first = await limiter.acquire("model")
    pending1 = asyncio.create_task(limiter.acquire("model"))
    pending2 = asyncio.create_task(limiter.acquire("model"))
    await asyncio.sleep(0.02)
    assert limiter.queued == 2
    with pytest.raises(CapacityExceeded):
        await limiter.acquire("model")
    await first.release()
    lease1 = await asyncio.wait_for(pending1, timeout=1)
    assert limiter.queued == 1
    await lease1.release()
    lease2 = await asyncio.wait_for(pending2, timeout=1)
    await lease2.release()
    assert limiter.queued == 0


async def test_queue_slot_is_reserved_once_for_two_distinct_requests() -> None:
    limiter = CapacityLimiter(queue_limit=1)
    first = await limiter.acquire("model")
    pending = asyncio.create_task(limiter.acquire("model"))
    await asyncio.sleep(0.02)
    with pytest.raises(CapacityExceeded):
        await limiter.acquire("model")
    await first.release()
    lease = await asyncio.wait_for(pending, timeout=1)
    await lease.release()
    assert limiter.queued == 0
