"""Bounded request orchestration for the FallbackVerdict gateway."""

from __future__ import annotations

import asyncio
import logging
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from fallback_verdict.adapters import (
    AdapterRegistry,
    ProviderError,
    ProviderResult,
    Usage,
)
from fallback_verdict.clock import Clock, SystemClock
from fallback_verdict.contracts import (
    CheckStatus,
    Precheck,
    RuntimeCheck,
    SourceDocument,
    ValidatorError,
    check_output,
    precheck_source,
    refusal_check,
)
from fallback_verdict.policy import Policy, PolicyRegistry, PolicySnapshot, Pricing
from fallback_verdict.resilience import CapacityExceeded, CapacityLimiter, CircuitBreaker
from fallback_verdict.routing import (
    ATTEMPT_LIMIT,
    FALLBACK_ACCEPTED,
    INSUFFICIENT_TIME,
    PRIMARY_ACCEPTED,
    PRIMARY_KEPT,
    decide_fallback,
    effective_timeout_ms,
)
from fallback_verdict.settings import Caller
from fallback_verdict.store import SQLiteStore, StoreError, TerminalRecord
from fallback_verdict.utils import canonical_json, utc_midnight_epoch

LOGGER = logging.getLogger(__name__)

Checker = Callable[[SourceDocument, Precheck, str], RuntimeCheck]

PROVIDER_ERROR_CODES = {"TIMEOUT", "HTTP_429", "HTTP_5XX", "CIRCUIT_OPEN", "PROVIDER_ERROR"}
CHECK_CODES = {
    CheckStatus.INVALID_JSON.value,
    CheckStatus.SCHEMA_INVALID.value,
    CheckStatus.BAD_CITATION.value,
    CheckStatus.DUE_MISMATCH.value,
}


@dataclass(frozen=True)
class HttpOutcome:
    status_code: int
    body: dict[str, Any]
    headers: dict[str, str]
    trace_id: str
    policy_id: str | None = None
    served_by: str = "none"
    stored: bool = True


@dataclass
class LaneResult:
    lane: str
    provider: str
    check: RuntimeCheck
    elapsed_ms: int
    provider_error: str | None = None
    skipped: bool = False
    time_insufficient: bool = False
    capacity_denied: bool = False
    budget_denied: str | None = None
    adapter_unavailable: bool = False
    validator_outage: bool = False
    attempt_id: str | None = None
    reserved_microusd: int = 0
    cost_microusd: int | None = None
    retry_after_seconds: int | None = None
    detail: str = ""


@dataclass
class _Terminal:
    status_code: int
    body: dict[str, Any]
    terminal_code: str
    reason_code: str
    served_by: str = "none"
    retry_after_seconds: int | None = None
    success_answer: dict[str, Any] | None = None
    had_dispatch: bool = True


def _error_body(code: str, message: str, trace_id: str) -> dict[str, Any]:
    return {"error": {"code": code, "message": message}, "trace_id": trace_id}


def _create_trace_id() -> str:
    return "tr_" + secrets.token_hex(12)


class Orchestrator:
    def __init__(
        self,
        *,
        registry: PolicyRegistry,
        store: SQLiteStore,
        adapters: AdapterRegistry,
        capacity: CapacityLimiter | None = None,
        circuit: CircuitBreaker | None = None,
        clock: Clock | None = None,
        checker: Checker | None = None,
        trace_id_factory: Callable[[], str] | None = None,
    ) -> None:
        self.registry = registry
        self.store = store
        self.adapters = adapters
        self.capacity = capacity or CapacityLimiter(queue_limit=registry.runtime_config().queue_limit)
        self.circuit = circuit or CircuitBreaker()
        self.clock: Clock = clock or SystemClock()
        self.checker: Checker = checker or check_output
        self._trace_id_factory = trace_id_factory or _create_trace_id

    # ------------------------------------------------------------------ headers
    def _headers(
        self,
        *,
        trace_id: str,
        policy_id: str,
        policy_digest: str,
        served_by: str,
        extra: dict[str, str] | None = None,
    ) -> dict[str, str]:
        headers = {
            "X-Trace-Id": trace_id,
            "X-Policy-Version": policy_id,
            "X-Policy-Digest": f"sha256:{policy_digest}",
            "X-Served-By": served_by,
        }
        if extra:
            headers.update(extra)
        return headers

    # ------------------------------------------------------------------ public entry
    async def complete(
        self,
        *,
        caller: Caller,
        task: str,
        requested_model: str,
        source: SourceDocument,
        policy: PolicySnapshot,
        idempotency_key: str,
        request_digest: str,
    ) -> HttpOutcome:
        trace_id = self._trace_id_factory()
        started = self.clock.monotonic_ms()

        if not caller.may_use_task(task):
            return self._pre_admission_error(
                trace_id=trace_id,
                policy=policy,
                status=403,
                code="POLICY_DENIED",
                message="The caller is not authorised to use this task.",
            )
        if task not in policy.policy.tasks:
            return self._pre_admission_error(
                trace_id=trace_id,
                policy=policy,
                status=403,
                code="POLICY_DENIED",
                message="The selected policy does not authorise this task.",
            )
        if policy.policy.egress == "remote_allowlist" and self.adapters.catalogue_case(task, source) is None:
            # Exact server-side content matching is the only way to qualify for a
            # remote data path. A client header cannot claim synthetic status.
            return self._pre_admission_error(
                trace_id=trace_id,
                policy=policy,
                status=403,
                code="POLICY_DENIED",
                message="The source is not an exact match for the bundled synthetic catalogue.",
            )

        try:
            admission = self.store.begin_request(
                trace_id=trace_id,
                caller_id=caller.caller_id,
                idempotency_key=idempotency_key,
                request_digest=request_digest,
                policy_id=policy.id,
                policy_digest=policy.digest,
                task=task,
                deadline_ms=policy.policy.deadline_ms,
            )
        except StoreError as exc:
            LOGGER.error("Admission failed closed: %s", exc)
            return HttpOutcome(
                status_code=503,
                body=_error_body("UNAVAILABLE", "Local persistence is unavailable.", trace_id),
                headers=self._headers(trace_id=trace_id, policy_id=policy.id, policy_digest=policy.digest, served_by="none"),
                trace_id=trace_id,
                policy_id=policy.id,
                stored=False,
            )

        if admission.kind == "replay" and admission.response is not None:
            headers = dict(admission.response.headers)
            headers["X-Idempotent-Replay"] = "true"
            return HttpOutcome(
                status_code=admission.response.http_status,
                body=admission.response.body,
                headers=headers,
                trace_id=admission.trace_id,
                policy_id=admission.policy_id,
                served_by=headers.get("X-Served-By", "none"),
                stored=True,
            )
        if admission.kind in {"conflict", "in_progress", "unknown"}:
            code = "KEY_CONFLICT" if admission.kind == "conflict" else "IN_PROGRESS"
            message = admission.message or "The idempotency key cannot be reused for this request."
            extra = {"Retry-After": "1"} if admission.kind in {"in_progress", "unknown"} else None
            policy_id = admission.policy_id or policy.id
            policy_digest = admission.policy_digest or policy.digest
            return HttpOutcome(
                status_code=409,
                body=_error_body(code, message, admission.trace_id),
                headers=self._headers(
                    trace_id=admission.trace_id,
                    policy_id=policy_id,
                    policy_digest=policy_digest,
                    served_by="none",
                    extra=extra,
                ),
                trace_id=admission.trace_id,
                policy_id=policy_id,
                stored=False,
            )
        if admission.kind != "new":
            raise RuntimeError(f"unexpected admission kind {admission.kind!r}")

        trace_id = admission.trace_id
        precheck = precheck_source(source)
        if not precheck.proceeds:
            terminal = _Terminal(
                status_code=422,
                body=_error_body("ABSTAIN", f"Request abstained before dispatch ({precheck.reason}).", trace_id),
                terminal_code="ABSTAIN",
                reason_code=precheck.reason,
                had_dispatch=False,
            )
            return self._finalize(
                trace_id=trace_id,
                policy=policy,
                requested_model=requested_model,
                task=task,
                source=source,
                precheck=precheck,
                started=started,
                terminal=terminal,
                had_dispatch=False,
            )

        try:
            terminal = await self._route(
                trace_id=trace_id,
                caller=caller,
                task=task,
                requested_model=requested_model,
                source=source,
                precheck=precheck,
                policy=policy,
                started=started,
            )
        except StoreError as exc:
            LOGGER.error("Local persistence failed during request handling: %s", exc)
            return HttpOutcome(
                status_code=503,
                body=_error_body("UNAVAILABLE", "Local persistence is unavailable; no completion was served.", trace_id),
                headers=self._headers(trace_id=trace_id, policy_id=policy.id, policy_digest=policy.digest, served_by="none"),
                trace_id=trace_id,
                policy_id=policy.id,
                stored=False,
            )
        except Exception:
            LOGGER.exception("Unhandled request orchestration failure")
            return HttpOutcome(
                status_code=503,
                body=_error_body("UNAVAILABLE", "The request could not be completed.", trace_id),
                headers=self._headers(trace_id=trace_id, policy_id=policy.id, policy_digest=policy.digest, served_by="none"),
                trace_id=trace_id,
                policy_id=policy.id,
                stored=False,
            )
        return self._finalize(
            trace_id=trace_id,
            policy=policy,
            requested_model=requested_model,
            task=task,
            source=source,
            precheck=precheck,
            started=started,
            terminal=terminal,
            had_dispatch=terminal.had_dispatch,
        )

    def _pre_admission_error(
        self,
        *,
        trace_id: str,
        policy: PolicySnapshot,
        status: int,
        code: str,
        message: str,
    ) -> HttpOutcome:
        return HttpOutcome(
            status_code=status,
            body=_error_body(code, message, trace_id),
            headers=self._headers(trace_id=trace_id, policy_id=policy.id, policy_digest=policy.digest, served_by="none"),
            trace_id=trace_id,
            policy_id=policy.id,
            stored=False,
        )

    # ------------------------------------------------------------------ routing
    async def _route(
        self,
        *,
        trace_id: str,
        caller: Caller,
        task: str,
        requested_model: str,
        source: SourceDocument,
        precheck: Precheck,
        policy: PolicySnapshot,
        started: float,
    ) -> _Terminal:
        policy_obj = policy.policy
        prompt = policy.prompts.get(task, "")
        prompt_digest = policy.prompt_digests.get(task, "")

        p_lane = await self._execute_lane(
            trace_id=trace_id,
            lane="P",
            ordinal=1,
            provider_id=policy_obj.primary,
            policy=policy_obj,
            snapshot=policy,
            source=source,
            precheck=precheck,
            prompt=prompt,
            prompt_digest=prompt_digest,
            started=started,
            external_authorisation=caller.may_use_task(task),
        )
        elapsed_after_p = self._elapsed(started)

        if p_lane.time_insufficient:
            return self._terminal(status=504, code="DEADLINE_EXCEEDED", terminal="DEADLINE_EXCEEDED", reason="DEADLINE_EXCEEDED")
        if p_lane.capacity_denied:
            return self._terminal(status=429, code="LIMIT_REACHED", terminal="LIMIT_REACHED", reason="QUEUE_FULL", retry_after=1)
        if p_lane.budget_denied:
            return self._terminal(
                status=429,
                code="LIMIT_REACHED",
                terminal="LIMIT_REACHED",
                reason=p_lane.budget_denied,
                retry_after=self._budget_retry_after(p_lane.budget_denied),
            )
        if p_lane.adapter_unavailable:
            return self._terminal(status=503, code="UNAVAILABLE", terminal="UNAVAILABLE", reason="PROVIDER_UNAVAILABLE")
        if p_lane.validator_outage:
            return self._terminal(status=503, code="UNAVAILABLE", terminal="UNAVAILABLE", reason="VALIDATOR_ERROR")
        if p_lane.check.abstained:
            return self._terminal(status=422, code="ABSTAIN", terminal="ABSTAIN", reason="PRIMARY_ABSTAINED")
        if p_lane.check.refusal:
            return self._terminal(status=422, code="SAFETY_STOP", terminal="SAFETY_STOP", reason="SAFETY_STOP")

        decision = decide_fallback(policy_obj, p_lane.check, precheck, elapsed_ms=elapsed_after_p)
        if not decision.allowed:
            if p_lane.check.valid:
                if self._elapsed(started) >= policy_obj.deadline_ms:
                    return self._terminal(status=504, code="DEADLINE_EXCEEDED", terminal="DEADLINE_EXCEEDED", reason="DEADLINE_EXCEEDED")
                return _Terminal(
                    status_code=200,
                    body={},
                    terminal_code="ANSWER",
                    reason_code=PRIMARY_ACCEPTED,
                    served_by="primary",
                    success_answer=p_lane.check.answer,
                )
            # Primary was rejected and cannot be reused.
            if self._elapsed(started) >= policy_obj.deadline_ms:
                return self._terminal(status=504, code="DEADLINE_EXCEEDED", terminal="DEADLINE_EXCEEDED", reason="DEADLINE_EXCEEDED")
            if decision.reason == INSUFFICIENT_TIME:
                return self._terminal(status=422, code="ABSTAIN", terminal="ABSTAIN", reason=INSUFFICIENT_TIME)
            if decision.reason == ATTEMPT_LIMIT and p_lane.check.status in CHECK_CODES:
                return self._terminal(status=422, code="CHECK_FAILED", terminal="CHECK_FAILED", reason=ATTEMPT_LIMIT)
            return self._terminal(
                **self._exhausted_failure(p_lane.check, None, elapsed=self._elapsed(started), policy=policy_obj)
            )

        # Recheck authorisation before F; P's output is never forwarded to F.
        if not caller.may_use_task(task):
            return self._terminal(status=403, code="POLICY_DENIED", terminal="POLICY_DENIED", reason="AUTHORIZATION_LOST")
        f_lane = await self._execute_lane(
            trace_id=trace_id,
            lane="F",
            ordinal=2,
            provider_id=policy_obj.fallback,
            policy=policy_obj,
            snapshot=policy,
            source=source,
            precheck=precheck,
            prompt=prompt,
            prompt_digest=prompt_digest,
            started=started,
            external_authorisation=caller.may_use_task(task),
        )
        elapsed_after_f = self._elapsed(started)

        if f_lane.validator_outage:
            return self._terminal(status=503, code="UNAVAILABLE", terminal="UNAVAILABLE", reason="VALIDATOR_ERROR")

        if f_lane.time_insufficient or f_lane.capacity_denied or f_lane.budget_denied or f_lane.adapter_unavailable:
            # F was optional: keep a still-valid P within the deadline.
            if p_lane.check.valid and elapsed_after_f < policy_obj.deadline_ms:
                return _Terminal(
                    status_code=200,
                    body={},
                    terminal_code="ANSWER",
                    reason_code=INSUFFICIENT_TIME if f_lane.time_insufficient else PRIMARY_KEPT,
                    served_by="primary",
                    success_answer=p_lane.check.answer,
                )
            if elapsed_after_f >= policy_obj.deadline_ms:
                return self._terminal(status=504, code="DEADLINE_EXCEEDED", terminal="DEADLINE_EXCEEDED", reason="DEADLINE_EXCEEDED")
            if f_lane.time_insufficient:
                if p_lane.check.status in CHECK_CODES:
                    return self._terminal(status=422, code="ABSTAIN", terminal="ABSTAIN", reason=INSUFFICIENT_TIME)
                return self._terminal(
                    **self._exhausted_failure(p_lane.check, None, elapsed=elapsed_after_f, policy=policy_obj)
                )
            if f_lane.budget_denied:
                return self._terminal(
                    status=429,
                    code="LIMIT_REACHED",
                    terminal="LIMIT_REACHED",
                    reason=f_lane.budget_denied,
                    retry_after=self._budget_retry_after(f_lane.budget_denied),
                )
            if f_lane.capacity_denied:
                return self._terminal(status=429, code="LIMIT_REACHED", terminal="LIMIT_REACHED", reason="QUEUE_FULL", retry_after=1)
            return self._terminal(
                **self._exhausted_failure(p_lane.check, f_lane, elapsed=elapsed_after_f, policy=policy_obj)
            )

        if elapsed_after_f >= policy_obj.deadline_ms:
            return self._terminal(status=504, code="DEADLINE_EXCEEDED", terminal="DEADLINE_EXCEEDED", reason="DEADLINE_EXCEEDED")
        if f_lane.check.valid:
            return _Terminal(
                status_code=200,
                body={},
                terminal_code="ANSWER",
                reason_code=FALLBACK_ACCEPTED,
                served_by="fallback",
                success_answer=f_lane.check.answer,
            )
        # A declared abstention or safety stop from F is honoured; P is not restored.
        if f_lane.check.abstained:
            return self._terminal(status=422, code="ABSTAIN", terminal="ABSTAIN", reason="FALLBACK_ABSTAINED")
        if f_lane.check.refusal:
            return self._terminal(status=422, code="SAFETY_STOP", terminal="SAFETY_STOP", reason="FALLBACK_SAFETY_STOP")
        if p_lane.check.valid:
            # F failed an ordinary check or was unavailable: keep P within the deadline.
            if elapsed_after_f < policy_obj.deadline_ms:
                return _Terminal(
                    status_code=200,
                    body={},
                    terminal_code="ANSWER",
                    reason_code=PRIMARY_KEPT,
                    served_by="primary",
                    success_answer=p_lane.check.answer,
                )
            return self._terminal(status=504, code="DEADLINE_EXCEEDED", terminal="DEADLINE_EXCEEDED", reason="DEADLINE_EXCEEDED")
        return self._terminal(
            **self._exhausted_failure(p_lane.check, f_lane, elapsed=elapsed_after_f, policy=policy_obj)
        )

    def _elapsed(self, started: float) -> int:
        return max(0, int(round(self.clock.monotonic_ms() - started)))

    def _terminal(
        self,
        *,
        status: int,
        code: str,
        terminal: str,
        reason: str,
        retry_after: int | None = None,
    ) -> _Terminal:
        return _Terminal(
            status_code=status,
            body={"error": {"code": code, "message": self._message_for(code)}},
            terminal_code=terminal,
            reason_code=reason,
            retry_after_seconds=retry_after,
        )

    @staticmethod
    def _message_for(code: str) -> str:
        return {
            "ABSTAIN": "No completion content was served; the request requires review.",
            "SAFETY_STOP": "The request was stopped for safety and was not escalated.",
            "CHECK_FAILED": "No model response passed the required runtime checks.",
            "LIMIT_REACHED": "The request or provider limit was reached.",
            "UNAVAILABLE": "The service could not complete the request.",
            "DEADLINE_EXCEEDED": "The request deadline was exceeded.",
            "POLICY_DENIED": "The request is not authorised under the pinned policy.",
        }.get(code, "The request could not be completed.")

    def _budget_retry_after(self, reason: str) -> int:
        if reason == "DAILY_BUDGET":
            return max(1, int(utc_midnight_epoch(self.clock.wall_time()) - self.clock.wall_time()))
        return 60

    def _exhausted_failure(
        self,
        p_check: RuntimeCheck,
        f_lane: LaneResult | None,
        *,
        elapsed: int,
        policy: Policy,
    ) -> dict[str, Any]:
        if elapsed >= policy.deadline_ms:
            return {"status": 504, "code": "DEADLINE_EXCEEDED", "terminal": "DEADLINE_EXCEEDED", "reason": "DEADLINE_EXCEEDED"}
        f_status = f_lane.check.status if f_lane is not None else None
        statuses = [p_check.status] + ([f_status] if f_status else [])
        if all(status in CHECK_CODES for status in statuses):
            return {"status": 422, "code": "CHECK_FAILED", "terminal": "CHECK_FAILED", "reason": "BOTH_REJECTED" if f_lane else "PRIMARY_REJECTED"}
        if "HTTP_429" in statuses:
            retry = f_lane.retry_after_seconds if f_lane is not None else None
            return {
                "status": 429,
                "code": "LIMIT_REACHED",
                "terminal": "LIMIT_REACHED",
                "reason": "PROVIDER_RATE_LIMITED",
                "retry_after": retry or 1,
            }
        return {"status": 503, "code": "UNAVAILABLE", "terminal": "UNAVAILABLE", "reason": "PROVIDER_UNAVAILABLE"}

    # ------------------------------------------------------------------ lane execution
    async def _execute_lane(
        self,
        *,
        trace_id: str,
        lane: str,
        ordinal: int,
        provider_id: str,
        policy: Policy,
        snapshot: PolicySnapshot,
        source: SourceDocument,
        precheck: Precheck,
        prompt: str,
        prompt_digest: str,
        started: float,
        external_authorisation: bool,
    ) -> LaneResult:
        provider_data = snapshot.providers.get(provider_id)
        if provider_data is None:
            return LaneResult(
                lane=lane,
                provider=provider_id,
                check=RuntimeCheck(status="PROVIDER_ERROR", codes=("PROVIDER_ERROR",)),
                elapsed_ms=self._elapsed(started),
                provider_error="PROVIDER_ERROR",
                adapter_unavailable=True,
            )
        elapsed_before = self._elapsed(started)
        if effective_timeout_ms(policy, ordinal - 1, elapsed_before) <= 0:
            return LaneResult(
                lane=lane,
                provider=provider_id,
                check=RuntimeCheck(status="TIMEOUT", codes=("TIMEOUT",)),
                elapsed_ms=elapsed_before,
                time_insufficient=True,
            )
        adapter = self.adapters.adapter(provider_id)
        if not adapter.available:
            return LaneResult(
                lane=lane,
                provider=provider_id,
                check=RuntimeCheck(status="PROVIDER_ERROR", codes=("PROVIDER_ERROR",), detail="Adapter is not configured."),
                elapsed_ms=elapsed_before,
                provider_error="PROVIDER_ERROR",
                adapter_unavailable=True,
                detail=adapter.unavailable_reason or "Adapter is unavailable.",
            )
        if self.circuit.is_open(provider_id):
            return LaneResult(
                lane=lane,
                provider=provider_id,
                check=RuntimeCheck(status="CIRCUIT_OPEN", codes=("CIRCUIT_OPEN",), detail="Provider circuit is open."),
                elapsed_ms=elapsed_before,
                provider_error="CIRCUIT_OPEN",
                skipped=True,
            )
        # Re-check authorisation at lane start before spending capacity or budget.
        if not external_authorisation:
            return LaneResult(
                lane=lane,
                provider=provider_id,
                check=RuntimeCheck(status="POLICY_DENIED", codes=("POLICY_DENIED",)),
                elapsed_ms=elapsed_before,
            )

        max_concurrency = int(provider_data.get("max_concurrency", 1) or 1)
        try:
            lease = await self.capacity.acquire(provider_id, max_concurrency=max_concurrency)
        except CapacityExceeded:
            return LaneResult(
                lane=lane,
                provider=provider_id,
                check=RuntimeCheck(status="CIRCUIT_OPEN", codes=("QUEUE_FULL",)),
                elapsed_ms=self._elapsed(started),
                capacity_denied=True,
            )
        try:
            elapsed_after_queue = self._elapsed(started)
            timeout = effective_timeout_ms(policy, ordinal - 1, elapsed_after_queue)
            if timeout <= 0:
                return LaneResult(
                    lane=lane,
                    provider=provider_id,
                    check=RuntimeCheck(status="TIMEOUT", codes=("TIMEOUT",)),
                    elapsed_ms=elapsed_after_queue,
                    time_insufficient=True,
                )
            pricing = self._pricing(snapshot, provider_id)
            reserved = pricing.upper_bound(
                int(provider_data.get("max_input_tokens", 1)),
                int(provider_data.get("max_output_tokens", 1)),
            )
            external = provider_data.get("destination") == "remote"
            try:
                attempt = self.store.start_attempt(
                    trace_id=trace_id,
                    ordinal=ordinal,
                    lane=lane,
                    provider=provider_id,
                    model=str(provider_data.get("model", "unknown")),
                    model_revision=str(provider_data.get("model_revision", provider_data.get("model", "unknown"))),
                    prompt_digest=prompt_digest,
                    reserved_microusd=reserved,
                    external=bool(external),
                    request_limit_microusd=policy.request_budget_microusd,
                    daily_limit_microusd=policy.daily_budget_microusd,
                    external_limit_microusd=policy.external_budget_microusd,
                    now=self.clock.wall_time(),
                )
            except StoreError as exc:
                LOGGER.error("Cannot persist attempt intent; refusing dispatch: %s", exc)
                raise
            if not attempt.ok:
                return LaneResult(
                    lane=lane,
                    provider=provider_id,
                    check=RuntimeCheck(status="LIMIT_REACHED", codes=(attempt.reason or "LIMIT_REACHED",)),
                    elapsed_ms=self._elapsed(started),
                    budget_denied=attempt.reason,
                    reserved_microusd=0,
                )
            attempt_id = attempt.attempt_id or ""
            attempt_started = self.clock.monotonic_ms()
            if not self.circuit.allow(provider_id):
                self._finish_quick(
                    attempt_id=attempt_id,
                    pricing=pricing,
                    outcome="skipped",
                    check_code="CIRCUIT_OPEN",
                    check_codes=["CIRCUIT_OPEN"],
                    detail="Provider circuit is half-open; another probe is in flight.",
                    elapsed_ms=int(round(self.clock.monotonic_ms() - attempt_started)),
                    http_status=None,
                    usage=None,
                    usage_state="unavailable",
                    settlement="release",
                    cost=None,
                )
                return LaneResult(
                    lane=lane,
                    provider=provider_id,
                    check=RuntimeCheck(status="CIRCUIT_OPEN", codes=("CIRCUIT_OPEN",)),
                    elapsed_ms=self._elapsed(started),
                    provider_error="CIRCUIT_OPEN",
                    skipped=True,
                    attempt_id=attempt_id,
                    reserved_microusd=reserved,
                )
            provider_result: ProviderResult | None = None
            provider_error: ProviderError | None = None
            try:
                provider_result = await asyncio.wait_for(
                    adapter.generate(task=source.task, source=source, system_prompt=prompt, timeout_ms=timeout),
                    timeout=max(0.001, timeout / 1000.0),
                )
            except TimeoutError:
                provider_error = ProviderError("TIMEOUT", "Provider call timed out.")
            except ProviderError as exc:
                provider_error = exc
            except asyncio.CancelledError:
                self.circuit.record_success(provider_id)
                raise
            except Exception:
                LOGGER.exception("Unexpected provider adapter failure")
                provider_error = ProviderError("PROVIDER_ERROR", "Provider adapter failed unexpectedly.")

            attempt_elapsed = max(0, int(round(self.clock.monotonic_ms() - attempt_started)))
            if provider_error is not None:
                if provider_error.transport_failure:
                    self.circuit.record_transport_failure(provider_id)
                else:
                    self.circuit.record_success(provider_id)
                actual = pricing.actual_cost(None, None)
                settlement = "settle" if actual is not None else "retain"
                outcome = "timeout" if provider_error.code == "TIMEOUT" else "provider_error"
                self._finish_attempt(
                    attempt_id=attempt_id,
                    state="failed",
                    outcome=outcome,
                    check_code=provider_error.code,
                    check_codes=[provider_error.code],
                    detail=provider_error.detail,
                    elapsed_ms=attempt_elapsed,
                    http_status=provider_error.http_status,
                    usage=None,
                    usage_state="unavailable",
                    price_revision=pricing.revision,
                    actual=actual,
                    settlement=settlement,
                )
                return LaneResult(
                    lane=lane,
                    provider=provider_id,
                    check=RuntimeCheck(
                        status=provider_error.code,
                        codes=(provider_error.code,),
                        detail=provider_error.detail,
                    ),
                    elapsed_ms=self._elapsed(started),
                    provider_error=provider_error.code,
                    attempt_id=attempt_id,
                    reserved_microusd=reserved,
                    cost_microusd=actual,
                    retry_after_seconds=provider_error.retry_after_seconds,
                    detail=provider_error.detail,
                )

            assert provider_result is not None
            self.circuit.record_success(provider_id)
            validator_outage = False
            if provider_result.refusal:
                check = refusal_check("The provider reported a safety refusal.")
            else:
                try:
                    check = self.checker(source, precheck, provider_result.content)
                    if not isinstance(check, RuntimeCheck):
                        raise ValidatorError("The validator returned an invalid result.")
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    LOGGER.error("Validator outage: %s", type(exc).__name__)
                    validator_outage = True
                    check = RuntimeCheck(
                        status=CheckStatus.VALIDATOR_ERROR.value,
                        codes=(CheckStatus.VALIDATOR_ERROR.value,),
                        detail="The validator was unavailable.",
                    )
            usage: Usage = provider_result.usage
            actual = pricing.actual_cost(usage.input_tokens, usage.output_tokens)
            settlement = "settle" if actual is not None else "retain"
            outcome = "accepted" if check.valid else ("abstain" if check.abstained else ("refusal" if check.refusal else ("validator_error" if validator_outage else "rejected")))
            self._finish_attempt(
                attempt_id=attempt_id,
                state="completed",
                outcome=outcome,
                check_code=check.status,
                check_codes=list(check.codes),
                detail=check.detail,
                elapsed_ms=attempt_elapsed,
                http_status=provider_result.http_status,
                usage=usage.as_dict(),
                usage_state=usage.state,
                price_revision=pricing.revision,
                actual=actual,
                settlement=settlement,
            )
            return LaneResult(
                lane=lane,
                provider=provider_id,
                check=check,
                elapsed_ms=self._elapsed(started),
                attempt_id=attempt_id,
                reserved_microusd=reserved,
                cost_microusd=actual,
                provider_error=None,
                validator_outage=validator_outage,
                detail=check.detail,
            )
        finally:
            await lease.release()

    @staticmethod
    def _pricing(snapshot: PolicySnapshot, provider_id: str) -> Pricing:
        raw = snapshot.providers[provider_id].get("pricing")
        try:
            return Pricing.model_validate(raw)
        except Exception as exc:  # pragma: no cover - configuration validation covers this
            raise RuntimeError(f"missing pricing for provider {provider_id!r}") from exc

    def _finish_attempt(
        self,
        *,
        attempt_id: str,
        state: str,
        outcome: str,
        check_code: str,
        check_codes: list[str],
        detail: str,
        elapsed_ms: int,
        http_status: int | None,
        usage: dict[str, Any] | None,
        usage_state: str,
        price_revision: str,
        actual: int | None,
        settlement: str,
    ) -> None:
        self.store.finish_attempt(
            attempt_id=attempt_id,
            state=state,
            outcome=outcome,
            check_code=check_code,
            check_codes=check_codes,
            check_detail=detail,
            elapsed_ms=elapsed_ms,
            http_status=http_status,
            usage=usage,
            usage_state=usage_state,
            price_revision=price_revision,
            actual_cost_microusd=actual,
            settlement=settlement,  # type: ignore[arg-type]
            now=self.clock.wall_time(),
        )

    def _finish_quick(
        self,
        *,
        attempt_id: str,
        pricing: Pricing,
        outcome: str,
        check_code: str,
        check_codes: list[str],
        detail: str,
        elapsed_ms: int,
        http_status: int | None,
        usage: dict[str, Any] | None,
        usage_state: str,
        settlement: str,
        cost: int | None,
    ) -> None:
        self._finish_attempt(
            attempt_id=attempt_id,
            state="failed",
            outcome=outcome,
            check_code=check_code,
            check_codes=check_codes,
            detail=detail,
            elapsed_ms=elapsed_ms,
            http_status=http_status,
            usage=usage,
            usage_state=usage_state,
            price_revision=pricing.revision,
            actual=cost,
            settlement=settlement,
        )

    def _deadline_terminal(self, trace_id: str) -> _Terminal:
        return _Terminal(
            status_code=504,
            body=_error_body("DEADLINE_EXCEEDED", self._message_for("DEADLINE_EXCEEDED"), trace_id),
            terminal_code="DEADLINE_EXCEEDED",
            reason_code="DEADLINE_EXCEEDED",
            served_by="none",
        )

    # ------------------------------------------------------------------ finalization
    def _finalize(
        self,
        *,
        trace_id: str,
        policy: PolicySnapshot,
        requested_model: str,
        task: str,
        source: SourceDocument,
        precheck: Precheck,
        started: float,
        terminal: _Terminal,
        had_dispatch: bool,
    ) -> HttpOutcome:
        del source, precheck
        elapsed = self._elapsed(started)
        late_terminal = self._deadline_terminal(trace_id) if had_dispatch else None
        if late_terminal is not None and elapsed >= policy.policy.deadline_ms:
            terminal = late_terminal
        headers = self._headers(
            trace_id=trace_id,
            policy_id=policy.id,
            policy_digest=policy.digest,
            served_by=terminal.served_by,
            extra={"Retry-After": str(terminal.retry_after_seconds)} if terminal.retry_after_seconds else None,
        )
        if terminal.success_answer is not None:
            body = {
                "id": "chatcmpl-" + trace_id.removeprefix("tr_"),
                "object": "chat.completion",
                "created": int(self.clock.wall_time()),
                "model": requested_model,
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {
                            "role": "assistant",
                            "content": canonical_json(terminal.success_answer),
                        },
                    }
                ],
            }
        else:
            body = _error_body(
                str(terminal.body.get("error", {}).get("code", "UNAVAILABLE")),
                str(terminal.body.get("error", {}).get("message", "The request could not be completed.")),
                trace_id,
            )
        late_headers = (
            self._headers(
                trace_id=trace_id,
                policy_id=policy.id,
                policy_digest=policy.digest,
                served_by="none",
            )
            if late_terminal is not None
            else None
        )
        late_record = (
            TerminalRecord(
                http_status=late_terminal.status_code,
                body=late_terminal.body,
                headers=late_headers or {},
                terminal_code=late_terminal.terminal_code,
                reason_code=late_terminal.reason_code,
                served_by=late_terminal.served_by,
            )
            if late_terminal is not None and late_headers is not None
            else None
        )
        try:
            self.store.complete_request(
                trace_id=trace_id,
                http_status=terminal.status_code,
                response=body,
                headers=headers,
                terminal_code=terminal.terminal_code,
                reason_code=terminal.reason_code,
                served_by=terminal.served_by,
                elapsed_ms=elapsed,
                now_fn=lambda: self.clock.wall_time(),
                deadline_ms=policy.policy.deadline_ms if late_terminal is not None else None,
                elapsed_fn=(lambda: self._elapsed(started)) if late_terminal is not None else None,
                late=late_record,
            )
        except StoreError as exc:
            LOGGER.error("Terminal commit failed; withholding success and retaining pending intent: %s", exc)
            return HttpOutcome(
                status_code=503,
                body=_error_body("UNAVAILABLE", "The local decision commit failed; no completion was served.", trace_id),
                headers=self._headers(
                    trace_id=trace_id,
                    policy_id=policy.id,
                    policy_digest=policy.digest,
                    served_by="none",
                ),
                trace_id=trace_id,
                policy_id=policy.id,
                served_by="none",
                stored=False,
            )
        # The store also enforces this while holding its lock; re-check after
        # the call so a slow final commit can never be returned as success.
        if late_terminal is not None and self._elapsed(started) >= policy.policy.deadline_ms:
            terminal = late_terminal
            headers = late_headers or headers
            body = late_terminal.body
        return HttpOutcome(
            status_code=terminal.status_code,
            body=body,
            headers=headers,
            trace_id=trace_id,
            policy_id=policy.id,
            served_by=terminal.served_by,
            stored=True,
        )
