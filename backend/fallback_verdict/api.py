"""FastAPI application for the bounded FallbackVerdict gateway."""

import asyncio
import json
import logging
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from fallback_verdict import __version__ as VERSION
from fallback_verdict.adapters import AdapterRegistry
from fallback_verdict.clock import Clock
from fallback_verdict.contracts import SourceInputError, parse_source
from fallback_verdict.orchestrator import Checker, HttpOutcome, Orchestrator
from fallback_verdict.policy import ConfigError, PolicyRegistry
from fallback_verdict.resilience import CapacityLimiter, CircuitBreaker
from fallback_verdict.settings import Caller, Settings
from fallback_verdict.store import SQLiteStore, StoreError
from fallback_verdict.utils import canonical_json, is_safe_ascii_header, project_root, sha256_text
from fallback_verdict.worker import OutboxWorker

LOGGER = logging.getLogger(__name__)

MAX_REQUEST_BYTES = 16 * 1024


class AuthenticationRequired(Exception):
    """Raised by the auth dependency so it runs before parameter validation."""


class ChatMessage(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    role: Literal["user"]
    content: str = Field(min_length=1)


class ChatCompletionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    model: str = Field(min_length=1, max_length=200)
    messages: list[ChatMessage] = Field(min_length=1, max_length=1)
    stream: Literal[False] = False
    n: Literal[1] = 1


class AssistantMessage(BaseModel):
    role: Literal["assistant"] = "assistant"
    content: str


class ChatChoice(BaseModel):
    index: int
    finish_reason: str
    message: AssistantMessage


class ChatCompletionResponse(BaseModel):
    id: str
    object: Literal["chat.completion"] = "chat.completion"
    created: int
    model: str
    choices: list[ChatChoice]


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorEnvelope(BaseModel):
    error: ErrorDetail
    trace_id: str


class LiveResponse(BaseModel):
    status: str


class ReadyResponse(BaseModel):
    status: str
    checks: dict[str, Any]


class TraceUsage(BaseModel):
    input_tokens: int | None = None
    output_tokens: int | None = None
    state: str | None = None


class TraceAttempt(BaseModel):
    attempt_id: str
    ordinal: int
    lane: str
    provider: str
    model: str
    model_revision: str
    prompt_digest: str
    state: str
    started_at: str | None
    finished_at: str | None
    elapsed_ms: int | None
    http_status: int | None
    check: str | None
    check_codes: list[str]
    check_detail: str | None
    outcome: str | None
    usage: TraceUsage | None
    usage_state: str | None
    cost_microusd: int | None
    price_revision: str | None


class TraceReservation(BaseModel):
    reservation_id: str
    provider: str
    reserved_microusd: int
    actual_microusd: int | None
    state: str
    external: bool
    day: str
    created_at: str | None
    settled_at: str | None


class TraceOutboxEvent(BaseModel):
    event_id: str
    sequence: int
    kind: str
    schema_version: str
    created_at: str | None
    delivered_at: str | None


class TraceCost(BaseModel):
    settled_microusd: int
    reserved_microusd: int
    unresolved: bool


class TraceResponse(BaseModel):
    trace_id: str
    task: str
    policy_id: str
    policy_digest: str
    state: str
    terminal_code: str | None
    reason_code: str | None
    http_status: int | None
    served_by: str | None
    admitted_at: str | None
    completed_at: str | None
    elapsed_ms: int | None
    deadline_ms: int
    attempts: list[TraceAttempt]
    reservations: list[TraceReservation]
    outbox: list[TraceOutboxEvent]
    cost: TraceCost


# --------------------------------------------------------------------------- request guard
def _new_trace_id() -> str:
    return "tr_" + secrets.token_hex(12)


def _error_body(code: str, message: str, trace_id: str) -> dict[str, Any]:
    return {"error": {"code": code, "message": message}, "trace_id": trace_id}


def _raw_error_response(
    *,
    status: int,
    code: str,
    message: str,
    trace_id: str,
    extra_headers: dict[str, str] | None = None,
) -> JSONResponse:
    headers = {
        "X-Trace-Id": trace_id,
        "X-Served-By": "none",
        "Cache-Control": "no-store",
    }
    if extra_headers:
        headers.update(extra_headers)
    return JSONResponse(status_code=status, content=_error_body(code, message, trace_id), headers=headers)


def _strict_json_loads(raw: bytes) -> Any:
    def no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result

    def reject_constant(value: str) -> None:
        raise ValueError(f"non-finite JSON constant {value}")

    text = raw.decode("utf-8")
    return json.loads(text, object_pairs_hook=no_duplicates, parse_constant=reject_constant)


async def _send_json_error(send: Send, *, status: int, code: str, message: str, trace_id: str) -> None:
    response = _raw_error_response(status=status, code=code, message=message, trace_id=trace_id)
    await response(
        {"type": "http", "method": "POST", "path": "/v1/chat/completions", "headers": []},
        _empty_receive,
        send,
    )


async def _empty_receive() -> Message:
    return {"type": "http.disconnect"}


class ChatRequestGuard:
    """Bound and strictly parse the chat request body before FastAPI sees it.

    The guard caps the decoded request at 16 KiB, rejects compressed bodies,
    enforces a JSON content type, rejects duplicate keys and non-finite numbers,
    and then replays the buffered bytes to the application. Authentication and
    schema validation remain in the route and its handlers.
    """

    def __init__(self, app: ASGIApp, *, max_bytes: int = MAX_REQUEST_BYTES) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http" or scope.get("path") != "/v1/chat/completions" or scope.get("method") != "POST":
            await self.app(scope, receive, send)
            return
        headers: dict[str, str] = {}
        for raw_key, raw_value in scope.get("headers", []):
            headers[raw_key.decode("latin-1").lower()] = raw_value.decode("latin-1")
        trace_id = _new_trace_id()
        encoding = headers.get("content-encoding", "").strip().lower()
        if encoding and encoding != "identity":
            await _send_json_error(send, status=400, code="UNSUPPORTED_REQUEST", message="Content-Encoding is not supported; send an uncompressed JSON request.", trace_id=trace_id)
            return
        content_type = headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if content_type not in {"application/json"} and not content_type.endswith("+json"):
            await _send_json_error(send, status=400, code="UNSUPPORTED_REQUEST", message="Content-Type must be application/json.", trace_id=trace_id)
            return
        declared = headers.get("content-length", "")
        if declared.isdigit() and int(declared) > self.max_bytes:
            await _send_json_error(send, status=413, code="TOO_LARGE", message="The request body exceeds 16 KiB.", trace_id=trace_id)
            return
        chunks: list[bytes] = []
        total = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            if message["type"] != "http.request":
                continue
            chunk = message.get("body", b"")
            total += len(chunk)
            if total > self.max_bytes:
                await _send_json_error(send, status=413, code="TOO_LARGE", message="The request body exceeds 16 KiB.", trace_id=trace_id)
                return
            chunks.append(chunk)
            if not message.get("more_body", False):
                break
        raw = b"".join(chunks)
        try:
            parsed = _strict_json_loads(raw)
        except (UnicodeDecodeError, ValueError, json.JSONDecodeError):
            await _send_json_error(send, status=400, code="UNSUPPORTED_REQUEST", message="The request body must be one strict JSON object.", trace_id=trace_id)
            return
        if not isinstance(parsed, dict):
            await _send_json_error(send, status=400, code="UNSUPPORTED_REQUEST", message="The request body must be a JSON object.", trace_id=trace_id)
            return

        sent = False

        async def replay_receive() -> Message:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": raw, "more_body": False}
            return {"type": "http.disconnect"}

        await self.app(scope, replay_receive, send)


# --------------------------------------------------------------------------- app factory
bearer_scheme = HTTPBearer(
    auto_error=False,
    scheme_name="BearerAuth",
    description="Bearer API token configured by the operator (FV_API_TOKEN or FV_API_TOKENS).",
)


def _resolve_config_path(settings: Settings) -> Path:
    path = Path(settings.config_file)
    if path.is_absolute() or path.exists():
        return path
    candidate = project_root() / path
    return candidate if candidate.exists() else path


def _resolve_data_dir(settings: Settings) -> Path:
    path = Path(settings.data_dir)
    if path.is_absolute():
        return path
    return Path.cwd() / path


def create_app(
    settings: Settings | None = None,
    *,
    registry: PolicyRegistry | None = None,
    adapters: AdapterRegistry | None = None,
    store: SQLiteStore | None = None,
    clock: Clock | None = None,
    checker: Checker | None = None,
    capacity: CapacityLimiter | None = None,
    circuit: CircuitBreaker | None = None,
    start_worker: bool | None = None,
) -> FastAPI:
    """Build the application and initialise the local store eagerly.

    Eager initialisation makes readiness and crash recovery deterministic and
    lets embedding tests exercise the API without a separate server process.
    """

    settings = settings or Settings()
    auth = settings.auth_registry()
    if len(auth) == 0:
        raise RuntimeError(
            "No API tokens configured. Set FV_API_TOKEN, FV_OPERATOR_TOKEN or FV_API_TOKENS."
        )
    if registry is None:
        registry = PolicyRegistry(_resolve_config_path(settings), active_policy_override=settings.active_policy)
    runtime = registry.runtime_config()
    if store is None:
        db_path = _resolve_data_dir(settings) / "fallback-verdict.sqlite3"
        store = SQLiteStore(
            db_path,
            idempotency_ttl_hours=runtime.idempotency_ttl_hours,
            trace_retention_days=runtime.trace_retention_days,
            event_retention_days=runtime.event_retention_days,
        )
        store.recover_unresolved()
        store.prune()
    if adapters is None:
        adapters = AdapterRegistry(registry.config, registry.config_dir)
    capacity = capacity or CapacityLimiter(queue_limit=runtime.queue_limit)
    circuit = circuit or CircuitBreaker()
    orchestrator = Orchestrator(
        registry=registry,
        store=store,
        adapters=adapters,
        capacity=capacity,
        circuit=circuit,
        clock=clock,
        checker=checker,
    )
    worker_enabled = bool(settings.worker_enabled) if start_worker is None else start_worker

    async def _prune_loop() -> None:
        # Retention cleanup is independent of outbox delivery: an unavailable
        # subscriber must not keep response bodies past the response TTL.
        while True:
            await asyncio.sleep(3600)
            try:
                store.prune()
            except StoreError as exc:
                LOGGER.error("Periodic retention prune failed: %s", exc)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        worker_task: asyncio.Task[None] | None = None
        prune_task = asyncio.create_task(_prune_loop(), name="fallback-verdict-prune")
        if worker_enabled:
            worker = OutboxWorker(
                store,
                poll_interval_seconds=settings.outbox_poll_ms / 1000.0,
            )
            worker_task = asyncio.create_task(worker.run_forever(), name="fallback-verdict-outbox")
        try:
            yield
        finally:
            if worker_task is not None:
                worker_task.cancel()
                try:
                    await worker_task
                except (asyncio.CancelledError, Exception):
                    pass
            prune_task.cancel()
            try:
                await prune_task
            except (asyncio.CancelledError, Exception):
                pass
            await adapters.close()
            store.close()

    app = FastAPI(
        title="FallbackVerdict Gateway",
        version=VERSION,
        description=(
            "Bounded, non-streaming evaluation gateway for two extraction tasks. "
            "Only an OpenAI-style chat completion subset is supported; no tools, "
            "streaming, client-selected system prompts, policies or providers."
        ),
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.auth = auth
    app.state.registry = registry
    app.state.store = store
    app.state.adapters = adapters
    app.state.capacity = capacity
    app.state.circuit = circuit
    app.state.orchestrator = orchestrator
    app.state.worker_enabled = worker_enabled
    app.add_middleware(ChatRequestGuard, max_bytes=MAX_REQUEST_BYTES)

    # ------------------------------------------------------------------ dependencies and handlers
    async def authenticate(
        request: Request,
        _credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)] = None,
    ) -> Caller:
        caller = auth.authenticate(request.headers.get("authorization"))
        if caller is None:
            raise AuthenticationRequired()
        return caller

    @app.exception_handler(AuthenticationRequired)
    async def authentication_handler(request: Request, exc: AuthenticationRequired) -> JSONResponse:
        del request, exc
        trace_id = _new_trace_id()
        return _raw_error_response(
            status=401,
            code="UNAUTHENTICATED",
            message="A valid bearer token is required.",
            trace_id=trace_id,
            extra_headers={"WWW-Authenticate": "Bearer"},
        )

    @app.exception_handler(RequestValidationError)
    async def request_validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        trace_id = _new_trace_id()
        details = []
        for error in exc.errors():
            location = ".".join(str(part) for part in error.get("loc", ()) if part not in {"body", "query", "path", "header"})
            message = str(error.get("msg", "invalid value"))
            details.append(f"{location}: {message}" if location else message)
        detail = "; ".join(details)[:360] or "Invalid request."
        if request.url.path == "/v1/chat/completions":
            return _raw_error_response(
                status=400,
                code="UNSUPPORTED_REQUEST",
                message=f"Unsupported request: {detail}",
                trace_id=trace_id,
            )
        return _raw_error_response(status=400, code="UNSUPPORTED_REQUEST", message=detail, trace_id=trace_id)

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        LOGGER.exception("Unhandled API error on %s", request.url.path)
        del exc
        trace_id = _new_trace_id()
        return _raw_error_response(
            status=503,
            code="UNAVAILABLE",
            message="The service could not complete the request.",
            trace_id=trace_id,
        )

    # ------------------------------------------------------------------ health
    @app.get("/health/live", response_model=LiveResponse, tags=["health"])
    async def health_live() -> dict[str, Any]:
        return {"status": "alive"}

    @app.get("/health/ready", response_model=ReadyResponse, tags=["health"])
    async def health_ready() -> JSONResponse:
        try:
            snapshot = registry.active()
            store_ok, store_detail = store.check_ready()
            adapter_ok, adapter_reasons = adapters.readiness(
                [snapshot.policy.primary, snapshot.policy.fallback]
            )
            checks = {
                "policy": {"ok": True, "id": snapshot.id, "digest": snapshot.digest},
                "storage": {"ok": store_ok, "detail": store_detail},
                "adapters": {"ok": adapter_ok, "detail": adapter_reasons},
            }
            ready = bool(store_ok and adapter_ok)
            return JSONResponse(
                status_code=200 if ready else 503,
                content={"status": "ready" if ready else "not_ready", "checks": checks},
                headers={"Cache-Control": "no-store"},
            )
        except Exception as exc:  # pragma: no cover - defensive readiness boundary
            LOGGER.error("Readiness check failed: %s", type(exc).__name__)
            return JSONResponse(
                status_code=503,
                content={"status": "not_ready", "checks": {"service": {"ok": False, "detail": "readiness check failed"}}},
                headers={"Cache-Control": "no-store"},
            )

    # ------------------------------------------------------------------ chat completions
    @app.post(
        "/v1/chat/completions",
        response_model=ChatCompletionResponse,
        tags=["gateway"],
        summary="Extract one answer for an authorised task alias",
        responses={
            400: {"model": ErrorEnvelope, "description": "Unsupported request"},
            401: {"model": ErrorEnvelope, "description": "Missing or invalid bearer token"},
            403: {"model": ErrorEnvelope, "description": "Task, data path or policy denied"},
            409: {"model": ErrorEnvelope, "description": "Idempotency conflict or request in progress"},
            413: {"model": ErrorEnvelope, "description": "Request exceeds 16 KiB"},
            422: {"model": ErrorEnvelope, "description": "Abstention, safety stop or failed checks"},
            429: {"model": ErrorEnvelope, "description": "Limit reached"},
            503: {"model": ErrorEnvelope, "description": "Service unavailable"},
            504: {"model": ErrorEnvelope, "description": "Deadline exceeded"},
        },
    )
    async def chat_completions(
        request: Request,
        payload: ChatCompletionRequest,
        caller: Annotated[Caller, Depends(authenticate)],
        idempotency_key: Annotated[str, Header(alias="Idempotency-Key", description="Required: 16–96 printable ASCII characters; scoped to caller for 24 hours")],
    ) -> JSONResponse:
        del request
        trace_id = _new_trace_id()
        if not is_safe_ascii_header(idempotency_key, minimum=16, maximum=96):
            return _raw_error_response(
                status=400,
                code="UNSUPPORTED_REQUEST",
                message="Idempotency-Key must be 16–96 printable ASCII characters.",
                trace_id=trace_id,
            )
        try:
            task = registry.resolve_model(payload.model)
        except ConfigError:
            return _raw_error_response(
                status=400,
                code="UNSUPPORTED_REQUEST",
                message="Unknown model or task alias.",
                trace_id=trace_id,
            )
        content = payload.messages[0].content
        try:
            source = parse_source(task, content)
        except SourceInputError as exc:
            status = 413 if exc.code == "TOO_LARGE" else 400
            code = "TOO_LARGE" if status == 413 else "UNSUPPORTED_REQUEST"
            return _raw_error_response(status=status, code=code, message=exc.message, trace_id=trace_id)
        request_digest = sha256_text(
            canonical_json(
                {
                    "model": payload.model,
                    "messages": [{"role": payload.messages[0].role, "content": content}],
                    "stream": payload.stream,
                    "n": payload.n,
                }
            )
        )
        snapshot = registry.active()
        outcome: HttpOutcome = await app.state.orchestrator.complete(
            caller=caller,
            task=task,
            requested_model=payload.model,
            source=source,
            policy=snapshot,
            idempotency_key=idempotency_key,
            request_digest=request_digest,
        )
        return JSONResponse(status_code=outcome.status_code, content=outcome.body, headers=outcome.headers)

    # ------------------------------------------------------------------ traces
    @app.get(
        "/v1/traces/{trace_id}",
        response_model=TraceResponse,
        tags=["operator"],
        summary="Read a redacted timeline for the trace owner or an authorised operator",
        responses={
            401: {"model": ErrorEnvelope, "description": "Missing or invalid bearer token"},
            404: {"model": ErrorEnvelope, "description": "Trace not found or not owned by the caller"},
            503: {"model": ErrorEnvelope, "description": "Storage unavailable"},
        },
    )
    async def get_trace(
        trace_id: str,
        request: Request,
        caller: Annotated[Caller, Depends(authenticate)],
    ) -> JSONResponse:
        del request
        error_trace = trace_id if trace_id.startswith("tr_") else _new_trace_id()
        try:
            trace = store.get_trace_for(trace_id, caller)
        except StoreError:
            return _raw_error_response(status=503, code="UNAVAILABLE", message="Local trace storage is unavailable.", trace_id=error_trace)
        if trace is None:
            return _raw_error_response(status=404, code="NOT_FOUND", message="Trace not found.", trace_id=error_trace)
        headers = {
            "Cache-Control": "no-store",
            "X-Trace-Id": trace_id,
            "X-Policy-Version": trace["policy_id"],
            "X-Policy-Digest": f"sha256:{trace['policy_digest']}",
            "X-Served-By": trace["served_by"] or "none",
        }
        return JSONResponse(status_code=200, content=trace, headers=headers)

    return app
