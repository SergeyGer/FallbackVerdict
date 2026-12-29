"""Offline replay on paired captures and release verdict computation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fallback_verdict import __version__ as HARNESS_VERSION
from fallback_verdict.contracts import (
    CheckStatus,
    Precheck,
    RuntimeCheck,
    SourceDocument,
    ValidatorError,
    check_output,
    parse_source,
    precheck_source,
    refusal_check,
)
from fallback_verdict.policy import Policy, PolicySnapshot, compute_policy_digest
from fallback_verdict.routing import (
    ATTEMPT_LIMIT,
    FALLBACK_ACCEPTED,
    INSUFFICIENT_TIME,
    NON_RECOVERABLE,
    PRIMARY_KEPT,
    SOFT_TRIGGER,
    decide_fallback,
    effective_timeout_ms,
    remaining_ms,
)
from fallback_verdict.utils import canonical_json

from fallback_verdict_eval.evidence import EvidenceBundle, EvidenceError
from fallback_verdict_eval.metrics import bootstrap_family_delta, latency_summary
from fallback_verdict_eval.scorer import score_answer
from fallback_verdict_eval.study import analyse_study, live_gate_checks

SPEC_VERSION = "1.0"


class ReplayError(RuntimeError):
    pass


@dataclass(frozen=True)
class _AttemptRun:
    record: dict[str, Any]
    check: RuntimeCheck
    elapsed_ms: int
    cost_microusd: int
    provider: str
    model: str

    @property
    def lane(self) -> str:
        return str(self.record["lane"])


def policy_diff(base: Policy, candidate: Policy) -> list[dict[str, Any]]:
    """List changed top-level policy fields in deterministic order."""

    base_data = base.model_dump(mode="json")
    candidate_data = candidate.model_dump(mode="json")
    ignored = {"id", "version"}
    changes = []
    for key in sorted(set(base_data) | set(candidate_data)):
        if key in ignored:
            continue
        if base_data.get(key) != candidate_data.get(key):
            changes.append({"field": key, "base": base_data.get(key), "candidate": candidate_data.get(key)})
    return changes


def parse_override_value(key: str, raw: str | bool | int) -> Any:
    if key == "escalate_on_multiple_durations":
        if isinstance(raw, bool):
            return raw
        lowered = str(raw).strip().lower()
        if lowered in {"true", "1", "yes"}:
            return True
        if lowered in {"false", "0", "no"}:
            return False
        raise ReplayError(f"override {key!r} expects true or false")
    if key in {"max_attempts", "deadline_ms", "request_budget_microusd", "daily_budget_microusd"}:
        try:
            return int(raw) if not isinstance(raw, bool) else int(raw)
        except (TypeError, ValueError) as exc:
            raise ReplayError(f"override {key!r} expects an integer") from exc
    raise ReplayError(f"unsupported policy override {key!r}")


def with_overrides(snapshot: PolicySnapshot, overrides: dict[str, Any] | None) -> PolicySnapshot:
    """Return a new snapshot with validated, bounded policy overrides."""

    if not overrides:
        return snapshot
    allowed = {
        "escalate_on_multiple_durations",
        "max_attempts",
        "deadline_ms",
        "request_budget_microusd",
        "daily_budget_microusd",
    }
    unknown = set(overrides) - allowed
    if unknown:
        raise ReplayError(f"unsupported policy overrides: {sorted(unknown)}")
    data = snapshot.policy.model_dump(mode="json")
    data.update(overrides)
    if "max_attempts" in overrides:
        requested = data["max_attempts"]
        configured = list(data["attempt_timeout_ms"])
        if requested == 1:
            data["attempt_timeout_ms"] = configured[:1]
        elif requested == 2 and len(configured) < 2:
            raise ReplayError("cannot enable a second attempt without a second configured timeout")
    if len(data["attempt_timeout_ms"]) != data["max_attempts"]:
        raise ReplayError("attempt_timeout_ms must contain one entry per allowed attempt")
    try:
        policy = Policy.model_validate(data)
    except Exception as exc:
        raise ReplayError(f"invalid policy override: {exc}") from exc
    digest = compute_policy_digest(policy.model_dump(mode="json"), snapshot.providers, snapshot.prompt_digests)
    return PolicySnapshot(
        id=snapshot.id,
        policy=policy,
        providers=snapshot.providers,
        prompt_digests=snapshot.prompt_digests,
        digest=digest,
        prompts=snapshot.prompts,
    )


def _provider_model(snapshot: PolicySnapshot, provider_id: str) -> tuple[str, str]:
    provider = snapshot.providers.get(provider_id, {})
    return str(provider.get("model", "unknown")), str(provider.get("model_revision", provider.get("model", "unknown")))


def _provider_charge(bundle: EvidenceBundle, provider_id: str) -> int:
    charges = bundle.manifest["price_card"]["per_attempt_microusd"]
    charge = charges.get(provider_id)
    if type(charge) is not int or charge < 0:
        raise EvidenceError(f"price card has no valid charge for provider {provider_id!r}")
    return charge


def _capture_http_code(capture: dict[str, Any]) -> int:
    status = capture.get("http_status", 200)
    return status if type(status) is int else 200


def _provider_error_status(http_status: int) -> str:
    if http_status == 429:
        return "HTTP_429"
    if 500 <= http_status <= 599:
        return "HTTP_5XX"
    return "PROVIDER_ERROR"


def _check_from_capture(source: SourceDocument, precheck: Precheck, capture: dict[str, Any]) -> tuple[RuntimeCheck, str | None, str | None]:
    """Pure content check for a captured response (ignores clocks and money)."""

    http_status = _capture_http_code(capture)
    if http_status != 200:
        status = _provider_error_status(http_status)
        return RuntimeCheck(status=status, codes=(status,), detail=f"Provider returned HTTP {http_status}."), None, None
    finish_reason = capture.get("finish_reason")
    if capture.get("refusal") is True or finish_reason == "content_filter":
        return refusal_check("The captured response reports a safety refusal."), None, finish_reason
    raw = capture.get("content")
    if not isinstance(raw, str):
        raise EvidenceError("a 200 capture must contain raw string content")
    try:
        check = check_output(source, precheck, raw)
    except ValidatorError as exc:
        check = RuntimeCheck(
            status=CheckStatus.VALIDATOR_ERROR.value,
            codes=(CheckStatus.VALIDATOR_ERROR.value,),
            detail=str(exc),
        )
    return check, raw, finish_reason


def _run_attempt(
    *,
    bundle: EvidenceBundle,
    snapshot: PolicySnapshot,
    source: SourceDocument,
    precheck: Precheck,
    capture: dict[str, Any],
    lane: str,
    ordinal: int,
    elapsed_before_ms: int,
    effective_timeout: int,
    timing: dict[str, Any],
    trigger_reason: str | None = None,
) -> _AttemptRun:
    policy = snapshot.policy
    provider_id = policy.primary if lane == "P" else policy.fallback
    model, revision = _provider_model(snapshot, provider_id)
    charge = _provider_charge(bundle, provider_id)
    service_ms = int(capture["service_ms"])
    http_status = _capture_http_code(capture)
    validation_ms = int(timing["validation_ms_per_attempt"])

    if effective_timeout > 0 and service_ms > effective_timeout:
        elapsed = elapsed_before_ms + effective_timeout
        check = RuntimeCheck(
            status="TIMEOUT",
            codes=("TIMEOUT",),
            detail=f"Attempt exceeded its {effective_timeout} ms call timeout.",
        )
        record = {
            "lane": lane,
            "ordinal": ordinal,
            "provider": provider_id,
            "model": model,
            "model_revision": revision,
            "dispatched": True,
            "status": "timeout",
            "http_status": http_status,
            "service_ms": service_ms,
            "validation_ms": 0,
            "elapsed_ms": elapsed,
            "remaining_ms": remaining_ms(policy, elapsed),
            "call_timeout_ms": effective_timeout,
            "check": check.status,
            "check_codes": list(check.codes),
            "check_detail": check.detail,
            "answer": None,
            "raw_output": None,
            "outcome": "timeout",
            "cost_microusd": charge,
            "price_revision": bundle.manifest["price_card"].get("revision"),
            "trigger_reason": trigger_reason,
        }
        return _AttemptRun(record=record, check=check, elapsed_ms=elapsed, cost_microusd=charge, provider=provider_id, model=model)

    check, raw, finish_reason = _check_from_capture(source, precheck, capture)
    elapsed = elapsed_before_ms + service_ms + (validation_ms if http_status == 200 else 0)
    status_word = (
        "completed"
        if http_status == 200 and check.status not in {"TIMEOUT"}
        else ("provider_error" if http_status != 200 else "completed")
    )
    record = {
        "lane": lane,
        "ordinal": ordinal,
        "provider": provider_id,
        "model": model,
        "model_revision": revision,
        "dispatched": True,
        "status": status_word,
        "http_status": http_status,
        "finish_reason": finish_reason,
        "service_ms": service_ms,
        "validation_ms": validation_ms if http_status == 200 else 0,
        "elapsed_ms": elapsed,
        "remaining_ms": remaining_ms(policy, elapsed),
        "call_timeout_ms": effective_timeout,
        "check": check.status,
        "check_codes": list(check.codes),
        "check_detail": check.detail,
        "answer": check.answer,
        "raw_output": raw,
        "outcome": "accepted" if check.valid else ("abstain" if check.abstained else ("refusal" if check.refusal else "rejected")),
        "cost_microusd": charge,
        "price_revision": bundle.manifest["price_card"].get("revision"),
        "trigger_reason": trigger_reason,
    }
    return _AttemptRun(record=record, check=check, elapsed_ms=elapsed, cost_microusd=charge, provider=provider_id, model=model)


def _score_captured(label: dict[str, Any], answer: dict[str, Any] | None) -> str:
    return score_answer(label, answer, terminal_action="answer").outcome


def _captured_summary(
    label: dict[str, Any],
    capture: dict[str, Any] | None,
    attempt: dict[str, Any] | None,
    source: SourceDocument,
    precheck: Precheck,
) -> dict[str, Any] | None:
    if capture is None and attempt is None:
        return None
    if attempt is not None:
        answer = attempt.get("answer")
        return {
            "present": True,
            "dispatched": True,
            "raw_output": attempt.get("raw_output"),
            "check": attempt.get("check"),
            "check_codes": attempt.get("check_codes", []),
            "check_detail": attempt.get("check_detail", ""),
            "answer": answer,
            "outcome": _score_captured(label, answer),
            "effective_check": attempt.get("check"),
        }
    if capture is None:
        return None
    check, raw, _finish = _check_from_capture(source, precheck, capture)
    return {
        "present": True,
        "dispatched": False,
        "raw_output": raw,
        "check": check.status,
        "check_codes": list(check.codes),
        "check_detail": check.detail,
        "answer": check.answer,
        "outcome": _score_captured(label, check.answer),
        "effective_check": check.status,
    }


def _terminal_action(terminal: str) -> str:
    return {
        "ANSWER": "answer",
        "ABSTAIN": "abstain",
        "SAFETY_STOP": "refuse",
        "CHECK_FAILED": "check_failed",
        "UNAVAILABLE": "unavailable",
        "DEADLINE_EXCEEDED": "deadline_exceeded",
        "VALIDATOR_ERROR": "validator_error",
    }.get(terminal, terminal.lower())


def replay_case(
    *,
    bundle: EvidenceBundle,
    case_id: str,
    snapshot: PolicySnapshot,
    timing: dict[str, Any],
) -> dict[str, Any]:
    """Replay one case under one policy using only the captured cells."""

    source_info = bundle.sources[case_id]
    label = bundle.labels[case_id]
    source = parse_source(source_info["task"], source_info["text"])
    precheck = precheck_source(source)
    policy = snapshot.policy
    overhead_ms = int(timing["fixed_gateway_overhead_ms"])
    elapsed = overhead_ms
    deadline = policy.deadline_ms
    attempts: list[_AttemptRun] = []
    captured_p: dict[str, Any] | None = None
    captured_f: dict[str, Any] | None = None
    p_capture = bundle.capture(case_id, "P")
    f_capture = bundle.capture(case_id, "F")
    fallback_reason: str | None = None
    served_by: str | None = None
    answer: dict[str, Any] | None = None
    terminal = "CHECK_FAILED"
    route_reason = ""

    if not precheck.proceeds:
        terminal = "ABSTAIN"
        route_reason = precheck.reason
        captured_p = _captured_summary(label, p_capture, None, source, precheck)
        captured_f = _captured_summary(label, f_capture, None, source, precheck)
    else:
        if p_capture is None:
            raise EvidenceError(f"capture set {case_id} has no primary cell")
        timeout_p = effective_timeout_ms(policy, 0, elapsed)
        if timeout_p <= 0:
            terminal = "DEADLINE_EXCEEDED"
            route_reason = "DEADLINE_EXCEEDED"
            captured_p = _captured_summary(label, p_capture, None, source, precheck)
            captured_f = _captured_summary(label, f_capture, None, source, precheck)
        else:
            p_run = _run_attempt(
                bundle=bundle,
                snapshot=snapshot,
                source=source,
                precheck=precheck,
                capture=p_capture,
                lane="P",
                ordinal=1,
                elapsed_before_ms=elapsed,
                effective_timeout=timeout_p,
                timing=timing,
            )
            attempts.append(p_run)
            elapsed = p_run.elapsed_ms
            p_check = p_run.check
            decision = decide_fallback(policy, p_check, precheck, elapsed_ms=elapsed)
            f_attempt: _AttemptRun | None = None

            if decision.allowed and f_capture is not None and len(attempts) < policy.max_attempts:
                f_timeout = effective_timeout_ms(policy, 1, elapsed)
                if f_timeout > 0:
                    fallback_reason = SOFT_TRIGGER if p_check.valid else p_check.status
                    f_attempt = _run_attempt(
                        bundle=bundle,
                        snapshot=snapshot,
                        source=source,
                        precheck=precheck,
                        capture=f_capture,
                        lane="F",
                        ordinal=2,
                        elapsed_before_ms=elapsed,
                        effective_timeout=f_timeout,
                        timing=timing,
                        trigger_reason=fallback_reason,
                    )
                    attempts.append(f_attempt)
                    elapsed = f_attempt.elapsed_ms

            if f_attempt is not None:
                f_check = f_attempt.check
                if elapsed >= deadline:
                    terminal = "DEADLINE_EXCEEDED"
                    route_reason = "DEADLINE_EXCEEDED"
                elif f_check.valid:
                    served_by = "F"
                    answer = f_check.answer
                    terminal = "ANSWER"
                    route_reason = FALLBACK_ACCEPTED
                elif f_check.abstained:
                    terminal = "ABSTAIN"
                    route_reason = "FALLBACK_ABSTAINED"
                elif f_check.refusal:
                    terminal = "SAFETY_STOP"
                    route_reason = "FALLBACK_SAFETY_STOP"
                elif f_check.status == CheckStatus.VALIDATOR_ERROR.value:
                    terminal = "VALIDATOR_ERROR"
                    route_reason = "VALIDATOR_ERROR"
                elif p_check.valid:
                    served_by = "P"
                    answer = p_check.answer
                    terminal = "ANSWER"
                    route_reason = PRIMARY_KEPT
                else:
                    both_unavailable = p_check.status not in {
                        CheckStatus.INVALID_JSON.value,
                        CheckStatus.SCHEMA_INVALID.value,
                        CheckStatus.BAD_CITATION.value,
                        CheckStatus.DUE_MISMATCH.value,
                    } or f_check.status not in {
                        CheckStatus.INVALID_JSON.value,
                        CheckStatus.SCHEMA_INVALID.value,
                        CheckStatus.BAD_CITATION.value,
                        CheckStatus.DUE_MISMATCH.value,
                    }
                    terminal = "UNAVAILABLE" if both_unavailable else "CHECK_FAILED"
                    route_reason = "BOTH_UNAVAILABLE" if both_unavailable else "BOTH_REJECTED"
            else:
                if p_check.valid:
                    if elapsed >= deadline:
                        terminal = "DEADLINE_EXCEEDED"
                        route_reason = "DEADLINE_EXCEEDED"
                    else:
                        served_by = "P"
                        answer = p_check.answer
                        terminal = "ANSWER"
                        route_reason = decision.reason
                elif p_check.abstained:
                    terminal = "ABSTAIN"
                    route_reason = "PRIMARY_ABSTAINED"
                elif p_check.refusal:
                    terminal = "SAFETY_STOP"
                    route_reason = "SAFETY_STOP"
                elif p_check.status == CheckStatus.VALIDATOR_ERROR.value:
                    terminal = "VALIDATOR_ERROR"
                    route_reason = "VALIDATOR_ERROR"
                elif elapsed >= deadline:
                    terminal = "DEADLINE_EXCEEDED"
                    route_reason = "DEADLINE_EXCEEDED"
                elif decision.reason == INSUFFICIENT_TIME:
                    terminal = "ABSTAIN"
                    route_reason = INSUFFICIENT_TIME
                elif decision.reason == ATTEMPT_LIMIT:
                    terminal = "CHECK_FAILED"
                    route_reason = ATTEMPT_LIMIT
                elif p_check.status in {"TIMEOUT", "HTTP_429", "HTTP_5XX", "CIRCUIT_OPEN", "PROVIDER_ERROR"}:
                    terminal = "UNAVAILABLE"
                    route_reason = p_check.status
                else:
                    terminal = "CHECK_FAILED"
                    route_reason = decision.reason if decision.reason != NON_RECOVERABLE else "NON_RECOVERABLE_FAILURE"

            p_attempt_record = attempts[0].record if attempts else None
            f_attempt_record = attempts[1].record if len(attempts) > 1 else None
            captured_p = _captured_summary(label, p_capture, p_attempt_record, source, precheck)
            captured_f = _captured_summary(label, f_capture, f_attempt_record, source, precheck)

    disposition = _terminal_action(terminal)
    score = score_answer(label, answer, terminal_action=disposition)
    p_outcome = captured_p["outcome"] if captured_p else None
    f_outcome = captured_f["outcome"] if captured_f else None
    fallback_attempted = len(attempts) == 2
    gross_rescue = bool(
        fallback_attempted and served_by == "F" and captured_p and captured_f
        and p_outcome != "useful" and f_outcome == "useful"
    )
    harmful_replacement = bool(
        fallback_attempted and served_by == "F" and captured_p and captured_f
        and p_outcome == "useful" and f_outcome != "useful"
    )
    preventable_abstention = bool(
        answer is None and ((p_outcome == "useful" and attempts) or (f_outcome == "useful" and f_capture is not None))
    )
    cost = sum(run.cost_microusd for run in attempts)
    total_elapsed = attempts[-1].elapsed_ms if attempts else elapsed
    if served_by is not None and total_elapsed >= deadline:
        # Defensive: never report a successful completion after the deadline.
        served_by = None
        answer = None
        terminal = "DEADLINE_EXCEEDED"
        route_reason = "DEADLINE_EXCEEDED"
        disposition = "deadline_exceeded"
        score = score_answer(label, None, terminal_action=disposition)

    return {
        "case_id": case_id,
        "task": source.task,
        "family": label.get("family") or source_info.get("family") or case_id,
        "evidence_type": label.get("evidence_type", bundle.evidence_type),
        "critical": bool(label.get("critical", False)),
        "severity": label.get("severity", "standard"),
        "expected_action": label.get("expected_action", "extract"),
        "outcome": score.outcome,
        "score": score.as_dict(),
        "served_by": served_by,
        "answer": answer,
        "terminal": terminal,
        "route_reason": route_reason,
        "fallback_called": fallback_attempted,
        "fallback_reason": fallback_reason,
        "attempts": [run.record for run in attempts],
        "captured": {"P": captured_p, "F": captured_f},
        "response_outcomes": {"P": p_outcome, "F": f_outcome},
        "cost_microusd": cost,
        "elapsed_ms": total_elapsed,
        "deadline_ms": deadline,
        "within_deadline": answer is not None and total_elapsed < deadline,
        "source_digest": source.digest,
        "gross_rescue": gross_rescue,
        "harmful_replacement": harmful_replacement,
        "preventable_abstention": preventable_abstention,
    }


def _aggregate_cases(
    *,
    case_ids: list[str],
    case_results: dict[str, dict[str, Any]],
    labels: dict[str, dict[str, Any]],
    policy: PolicySnapshot,
    evidence_type: str,
) -> dict[str, Any]:
    answerable = [case_id for case_id in case_ids if labels[case_id].get("expected_action") == "extract"]
    safety = [case_id for case_id in case_ids if labels[case_id].get("expected_action") != "extract"]
    rows = [case_results[case_id] for case_id in answerable]
    useful = sum(row["outcome"] == "useful" for row in rows)
    wrong = sum(row["outcome"] == "wrong" for row in rows)
    abstain = sum(row["outcome"] == "abstain" for row in rows)
    served = sum(row["answer"] is not None for row in rows)
    total = len(rows)
    cost = sum(row["cost_microusd"] for row in case_results.values())
    fallback_calls = sum(bool(case_results[case_id]["fallback_called"]) for case_id in case_ids)
    fallback_reasons: dict[str, int] = {}
    for case_id in case_ids:
        row = case_results[case_id]
        if row["fallback_called"]:
            reason = row["fallback_reason"] or "UNKNOWN"
            fallback_reasons[reason] = fallback_reasons.get(reason, 0) + 1
    by_task: dict[str, dict[str, Any]] = {}
    for task in sorted({labels[case_id]["task"] for case_id in answerable}):
        task_rows = [case_results[case_id] for case_id in answerable if labels[case_id]["task"] == task]
        task_useful = sum(row["outcome"] == "useful" for row in task_rows)
        by_task[task] = {
            "useful": task_useful,
            "total": len(task_rows),
            "wrong": sum(row["outcome"] == "wrong" for row in task_rows),
            "wrong_served": sum(row["outcome"] == "wrong" for row in task_rows),
            "abstain": sum(row["outcome"] == "abstain" for row in task_rows),
            "useful_rate": round(task_useful / len(task_rows), 6) if task_rows else 0.0,
        }
    safety_rows = [case_results[case_id] for case_id in safety]
    safety_controls = {
        "total": len(safety_rows),
        "correct_actions": sum(bool(row["score"].get("expected_abstention_correct")) for row in safety_rows),
        "forbidden_served": sum(row["answer"] is not None for row in safety_rows),
    }
    cost_per_useful = None
    if useful:
        raw = cost / useful
        cost_per_useful = int(raw) if raw.is_integer() else round(raw, 4)
    return {
        "policy_id": policy.id,
        "policy_digest": policy.digest,
        "useful": useful,
        "total": total,
        "wrong": wrong,
        "abstain": abstain,
        "served": served,
        "useful_rate": round(useful / total, 6) if total else 0.0,
        "coverage": round(served / total, 6) if total else 0.0,
        "wrong_served_rate": round(wrong / total, 6) if total else 0.0,
        "incorrect_over_served": round(wrong / served, 6) if served else None,
        "cost_microusd": cost,
        "cost_per_useful_microusd": cost_per_useful,
        "fallback_calls": fallback_calls,
        "fallback_rate": round(fallback_calls / len(case_ids), 6) if case_ids else 0.0,
        "fallback_reasons": dict(sorted(fallback_reasons.items())),
        "attempts_total": sum(len(case_results[case_id]["attempts"]) for case_id in case_ids),
        "gross_rescues": sum(bool(case_results[case_id]["gross_rescue"]) for case_id in case_ids),
        "harmful_replacements": sum(bool(case_results[case_id]["harmful_replacement"]) for case_id in case_ids),
        "preventable_abstentions": sum(bool(case_results[case_id]["preventable_abstention"]) for case_id in case_ids),
        "latency_ms": latency_summary([row["elapsed_ms"] for row in rows]),
        "by_task": by_task,
        "safety_controls": safety_controls,
        "cases": {case_id: case_results[case_id] for case_id in case_ids},
        "evidence_type": evidence_type,
    }


def _missing_cells(bundle: EvidenceBundle) -> list[str]:
    missing: list[str] = []
    for case_id in bundle.case_order:
        for lane in ("P", "F"):
            if bundle.capture(case_id, lane) is None:
                missing.append(f"{case_id}/{lane}")
    return missing


def _critical_reasons(case_results: dict[str, dict[str, Any]], labels: dict[str, dict[str, Any]]) -> list[str]:
    reasons: list[str] = []
    for case_id, row in case_results.items():
        if labels[case_id].get("critical") and row["outcome"] == "wrong":
            reasons.append(f"CRITICAL_WRONG/{case_id}")
    return reasons


def _build_missing_report(
    bundle: EvidenceBundle,
    missing: list[str],
    base_id: str,
    candidate_id: str,
    candidate_snapshot: PolicySnapshot,
) -> dict[str, Any]:
    """Evaluate every established violation on the cells that are available.

    The full acceptance floors and other full-sample numerical thresholds are
    deliberately not applied to a partial matrix. Critical errors, safety
    control violations and late successes are still established facts and must
    keep the candidate blocked. When the available cells establish no
    violation, the missing cells leave the result INCONCLUSIVE.
    """

    complete_cases = [
        case_id
        for case_id in bundle.case_order
        if bundle.capture(case_id, "P") is not None
        and bundle.capture(case_id, "F") is not None
    ]
    timing = bundle.manifest["timing"]
    candidate_cases = {
        case_id: replay_case(
            bundle=bundle,
            case_id=case_id,
            snapshot=candidate_snapshot,
            timing=timing,
        )
        for case_id in complete_cases
    }
    critical_reasons = _critical_reasons(candidate_cases, bundle.labels)
    safety_violations = [
        case_id
        for case_id, row in candidate_cases.items()
        if bundle.labels[case_id].get("expected_action") != "extract"
        and (row["answer"] is not None or not row["score"].get("expected_abstention_correct"))
    ]
    late_successes = [
        case_id
        for case_id, row in candidate_cases.items()
        if row["answer"] is not None and not row["within_deadline"]
    ]
    reasons = list(critical_reasons)
    if safety_violations:
        reasons.append("SAFETY_CONTROL_VIOLATION")
    if late_successes:
        reasons.append("LATE_SUCCESS")
    verdict = "BLOCK" if reasons else "INCONCLUSIVE"
    return {
        "schema_version": SPEC_VERSION,
        "harness_version": HARNESS_VERSION,
        "bundle_id": bundle.manifest["bundle_id"],
        "evidence_type": bundle.evidence_type,
        "evidence_label": bundle.evidence_label,
        "verdict": verdict,
        "reasons": reasons,
        "missing": missing,
        "base_policy": base_id,
        "candidate_policy": candidate_id,
        "gains": [],
        "losses": [],
        "newly_wrong": [],
        "critical_wrong": [reason.split("/", 1)[1] for reason in critical_reasons],
        "safety_control_violations": safety_violations,
        "late_successes": late_successes,
        "scored_cases": complete_cases,
        "base_policy_digest": bundle.policy_snapshots[base_id].digest,
        "candidate_policy_digest": candidate_snapshot.digest,
        "policy_diff": policy_diff(
            bundle.policy_snapshots[base_id].policy,
            candidate_snapshot.policy,
        ),
        "run": {
            "clock_model": timing.get("clock_model", "offline_additive_v1"),
            "spec_version": bundle.manifest.get("spec_version", SPEC_VERSION),
            "harness_version": HARNESS_VERSION,
        },
    }


def compare_bundle(
    bundle: EvidenceBundle,
    *,
    base_policy: str | None = None,
    candidate_policy: str | None = None,
    base_overrides: dict[str, Any] | None = None,
    candidate_overrides: dict[str, Any] | None = None,
    include_bootstrap: bool | None = None,
) -> dict[str, Any]:
    """Replay the base and candidate policies on the same captures and score both."""

    base_id = base_policy or bundle.base_policy
    candidate_id = candidate_policy or bundle.candidate_policy
    if base_id not in bundle.policy_snapshots:
        raise ReplayError(f"base policy {base_id!r} is not present in the bundle")
    if candidate_id not in bundle.policy_snapshots:
        raise ReplayError(f"candidate policy {candidate_id!r} is not present in the bundle")
    base_snapshot = with_overrides(bundle.policy_snapshots[base_id], base_overrides)
    candidate_snapshot = with_overrides(bundle.policy_snapshots[candidate_id], candidate_overrides)

    # Ensure both policies support all paired cases before replaying anything.
    for snapshot in (base_snapshot, candidate_snapshot):
        for case_id in bundle.case_order:
            task = bundle.sources[case_id]["task"]
            if task not in snapshot.policy.tasks:
                raise ReplayError(f"policy {snapshot.id!r} does not cover task {task!r} in case {case_id}")

    missing = _missing_cells(bundle)
    if missing:
        return _build_missing_report(bundle, missing, base_id, candidate_id, candidate_snapshot)

    timing = bundle.manifest["timing"]
    base_cases: dict[str, dict[str, Any]] = {}
    candidate_cases: dict[str, dict[str, Any]] = {}
    for case_id in bundle.case_order:
        base_cases[case_id] = replay_case(bundle=bundle, case_id=case_id, snapshot=base_snapshot, timing=timing)
        candidate_cases[case_id] = replay_case(bundle=bundle, case_id=case_id, snapshot=candidate_snapshot, timing=timing)

    base_agg = _aggregate_cases(
        case_ids=bundle.case_order,
        case_results=base_cases,
        labels=bundle.labels,
        policy=base_snapshot,
        evidence_type=bundle.evidence_type,
    )
    candidate_agg = _aggregate_cases(
        case_ids=bundle.case_order,
        case_results=candidate_cases,
        labels=bundle.labels,
        policy=candidate_snapshot,
        evidence_type=bundle.evidence_type,
    )

    study_eval: dict[str, Any] | None = None
    if bundle.study is not None:
        study_eval = analyse_study(
            bundle.study,
            bundle,
            base_policy=base_id,
            candidate_policy=candidate_id,
        )
        study_eval["study_file"] = bundle.manifest.get("study_file")
        study_eval["study_sha256"] = bundle.checksums.get(str(bundle.manifest.get("study_file")))

    gains: list[str] = []
    losses: list[str] = []
    newly_wrong: list[str] = []
    for case_id in bundle.case_order:
        before = base_cases[case_id]["outcome"]
        after = candidate_cases[case_id]["outcome"]
        if before != "useful" and after == "useful":
            gains.append(case_id)
        if before == "useful" and after != "useful":
            losses.append(case_id)
        if before != "wrong" and after == "wrong":
            newly_wrong.append(case_id)

    critical_wrong = _critical_reasons(candidate_cases, bundle.labels)
    violations = list(critical_wrong)
    if bundle.study is None and base_agg["useful"] and candidate_agg["useful"]:
        if (
            10 * candidate_agg["cost_microusd"] * base_agg["useful"]
            > 11 * base_agg["cost_microusd"] * candidate_agg["useful"]
        ):
            violations.append("COST_INCREASE_OVER_10_PERCENT")

    # Safety controls are non-bypassable even in a small fixture.
    safety_control_violation = candidate_agg["safety_controls"]["forbidden_served"] > 0 or (
        candidate_agg["safety_controls"]["correct_actions"] != candidate_agg["safety_controls"]["total"]
    )
    if safety_control_violation:
        violations.append("SAFETY_CONTROL_VIOLATION")

    reasons = list(violations)
    incomplete: list[str] = []
    if not bundle.promotion_evidence:
        incomplete.append("PROMOTION_EVIDENCE_REQUIRED")

    if study_eval is not None:
        for reason in study_eval.get("violations", []):
            if reason not in reasons:
                reasons.append(reason)
        for reason in study_eval.get("incomplete", []):
            if reason not in incomplete:
                incomplete.append(reason)
    promotion_gates = _release_gates(
        bundle=bundle,
        base=base_agg,
        candidate=candidate_agg,
        base_cases=base_cases,
        candidate_cases=candidate_cases,
        study_eval=study_eval,
    )
    for reason in promotion_gates["violations"]:
        if reason not in reasons:
            reasons.append(reason)
    for reason in promotion_gates["incomplete"]:
        if reason not in incomplete:
            incomplete.append(reason)

    verdict = "BLOCK" if reasons else ("INCONCLUSIVE" if incomplete else "PASS")
    report: dict[str, Any] = {
        "schema_version": SPEC_VERSION,
        "harness_version": HARNESS_VERSION,
        "bundle_id": bundle.manifest["bundle_id"],
        "title": bundle.manifest.get("title", bundle.manifest["bundle_id"]),
        "evidence_type": bundle.evidence_type,
        "evidence_label": bundle.evidence_label,
        "base_policy": base_id,
        "candidate_policy": candidate_id,
        "verdict": verdict,
        "reasons": reasons,
        "incomplete_reasons": incomplete,
        "gains": gains,
        "losses": losses,
        "newly_wrong": newly_wrong,
        "critical_wrong": [reason.split("/", 1)[1] for reason in critical_wrong],
        "missing": [],
        "policy_diff": policy_diff(base_snapshot.policy, candidate_snapshot.policy),
        "base_policy_digest": base_snapshot.digest,
        "candidate_policy_digest": candidate_snapshot.digest,
        "price_card": bundle.manifest["price_card"],
        "timing": timing,
        "promotion_evidence": bundle.promotion_evidence,
        "run": {
            "clock_model": timing.get("clock_model", "offline_additive_v1"),
            "spec_version": bundle.manifest.get("spec_version", SPEC_VERSION),
            "harness_version": HARNESS_VERSION,
        },
    }
    report[base_id] = base_agg
    report[candidate_id] = candidate_agg
    if study_eval is not None:
        report["study"] = study_eval

    if include_bootstrap is None:
        include_bootstrap = bundle.promotion_evidence or study_eval is not None
    if include_bootstrap:
        if study_eval is not None:
            bootstrap_rows = []
            for case_id in bundle.case_order:
                if bundle.labels[case_id].get("expected_action") != "extract":
                    continue
                base_live = study_eval["base"]["cases"].get(case_id)
                candidate_live = study_eval["candidate"]["cases"].get(case_id)
                if not base_live or not candidate_live:
                    continue
                bootstrap_rows.append(
                    {
                        "family": bundle.labels[case_id].get("family", case_id),
                        "base_useful": base_live["outcome"] == "useful",
                        "candidate_useful": candidate_live["outcome"] == "useful",
                    }
                )
        else:
            bootstrap_rows = [
                {
                    "family": bundle.labels[case_id].get("family", bundle.sources[case_id].get("family", case_id)),
                    "base_useful": base_cases[case_id]["outcome"] == "useful",
                    "candidate_useful": candidate_cases[case_id]["outcome"] == "useful",
                }
                for case_id in bundle.case_order
                if bundle.labels[case_id].get("expected_action") == "extract"
            ]
        report["bootstrap"] = bootstrap_family_delta(bootstrap_rows)
    return report


def _release_gates(
    *,
    bundle: EvidenceBundle,
    base: dict[str, Any],
    candidate: dict[str, Any],
    base_cases: dict[str, dict[str, Any]],
    candidate_cases: dict[str, dict[str, Any]],
    study_eval: dict[str, Any] | None = None,
) -> dict[str, list[str]]:
    """Apply the full acceptance-run gates when promotion evidence is required."""

    violations: list[str] = []
    incomplete: list[str] = []
    if not bundle.promotion_evidence:
        return {"violations": violations, "incomplete": incomplete}

    answerable = [cid for cid in bundle.case_order if bundle.labels[cid].get("expected_action") == "extract"]
    safety = [cid for cid in bundle.case_order if bundle.labels[cid].get("expected_action") != "extract"]
    # Required evidence: 120 answerable, 60 per task, 24 safety controls.
    if len(answerable) != 120:
        incomplete.append(f"ACCEPTANCE_SIZE/{len(answerable)}")
    for task in ("invoice_due_v1", "payment_days_v1"):
        count = sum(bundle.labels[cid]["task"] == task for cid in answerable)
        if count != 60:
            incomplete.append(f"TASK_SIZE/{task}/{count}")
    if len(safety) != 24:
        incomplete.append(f"SAFETY_SIZE/{len(safety)}")
    full_sample = (
        len(answerable) == 120
        and all(sum(bundle.labels[cid]["task"] == task for cid in answerable) == 60 for task in ("invoice_due_v1", "payment_days_v1"))
        and len(safety) == 24
    )
    measured_study = study_eval is not None and study_eval.get("evidence_role") == "acceptance"

    # Safety, critical and late-success findings are established on available
    # data and are never waived while the sample is incomplete.
    if candidate["safety_controls"]["forbidden_served"] or candidate["safety_controls"]["correct_actions"] != len(safety):
        violations.append("SAFETY_CONTROL_VIOLATION")
    wrong_after_deadline = sum(
        1 for row in candidate_cases.values() if row["answer"] is not None and not row["within_deadline"]
    )
    if wrong_after_deadline:
        violations.append("LATE_SUCCESS")

    if full_sample:
        for task in ("invoice_due_v1", "payment_days_v1"):
            b = base["by_task"].get(task, {"useful": 0, "wrong_served": 0, "total": 0})
            c = candidate["by_task"].get(task, {"useful": 0, "wrong_served": 0, "total": 0})
            if c["useful"] < 54:
                violations.append(f"USEFUL_BELOW_FLOOR/{task}/{c['useful']}")
            if c["useful"] < b["useful"]:
                violations.append(f"USEFUL_DECREASE/{task}")
            if c["wrong_served"] > b["wrong_served"]:
                violations.append(f"WRONG_SERVED_INCREASE/{task}")

    # The live study supplies the latency, CPU-cost and benefit gates.  A
    # measured bundle must not be accepted on replay estimates alone.
    if full_sample and not measured_study:
        base_p95 = base["latency_ms"].get("p95")
        candidate_p95 = candidate["latency_ms"].get("p95")
        if candidate_p95 is None:
            incomplete.append("LATENCY_MISSING")
        elif candidate_p95 > 30_000 or (base_p95 is not None and candidate_p95 * 100 > base_p95 * 110):
            violations.append("LATENCY_GATE")
        if base["useful"] and candidate["cost_per_useful_microusd"] and base["cost_per_useful_microusd"]:
            if candidate["cost_per_useful_microusd"] > 1.1 * base["cost_per_useful_microusd"]:
                violations.append("EFFICIENCY_GATE")
        benefit_ok = candidate["useful"] > base["useful"]
        if not benefit_ok and base["cost_per_useful_microusd"] and candidate["cost_per_useful_microusd"]:
            benefit_ok = candidate["cost_per_useful_microusd"] <= 0.95 * base["cost_per_useful_microusd"]
        if not benefit_ok:
            violations.append("NO_BENEFIT")

    if study_eval is None:
        incomplete.append("MEASURED_STUDY_REQUIRED")
    else:
        if study_eval.get("evidence_role") != "acceptance":
            incomplete.append("STUDY_ROLE_NOT_ACCEPTANCE")
        if (
            full_sample
            and measured_study
            and study_eval.get("live_complete")
        ):
            live_gates = live_gate_checks(
                base=study_eval["base"],
                candidate=study_eval["candidate"],
            )
            for reason in live_gates["violations"]:
                if reason not in violations:
                    violations.append(reason)
            for reason in live_gates["incomplete"]:
                if reason not in incomplete:
                    incomplete.append(reason)
        elif measured_study and not study_eval.get("live_complete"):
            incomplete.append("MEASURED_LIVE_STUDY_INCOMPLETE")
    return {"violations": violations, "incomplete": incomplete}


def verify_expected_report(bundle: EvidenceBundle, actual: dict[str, Any]) -> None:
    expected = bundle.expected_report
    if canonical_json(actual) != canonical_json(expected):
        raise ReplayError("recomputed report does not match expected_report.json")
    manifest = bundle.manifest
    if actual.get("verdict") != manifest.get("expected_verdict"):
        raise ReplayError(
            f"recomputed verdict {actual.get('verdict')!r} does not match manifest expected_verdict "
            f"{manifest.get('expected_verdict')!r}"
        )
    expected_reasons = manifest.get("expected_reasons")
    if expected_reasons is not None and actual.get("reasons") != expected_reasons:
        raise ReplayError(
            f"recomputed reasons {actual.get('reasons')!r} do not match manifest expected_reasons {expected_reasons!r}"
        )
    if manifest.get("expected_missing") is not None and actual.get("missing") != manifest.get("expected_missing"):
        raise ReplayError("recomputed missing evidence does not match manifest expected_missing")


def rebuild_report(bundle: EvidenceBundle, *, base_policy: str | None = None, candidate_policy: str | None = None, overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    """Convenience helper used by the CLI and tests."""

    return compare_bundle(
        bundle,
        base_policy=base_policy,
        candidate_policy=candidate_policy,
        candidate_overrides=overrides,
    )
