"""Model adapters and the server-side synthetic catalogue.

Route workers must never read labels, severity or gold answers. This module can
load only ``sources.json`` and ``captures.json`` from a fixture bundle; it does
not import the scorer or the evidence-bundle loader.
"""

from __future__ import annotations

import json
import os
from abc import ABC, abstractmethod
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from fallback_verdict import __version__ as VERSION
from fallback_verdict.contracts import (
    INVOICE_TASK,
    MAX_PROVIDER_RESPONSE_BYTES,
    PAYMENT_TASK,
    SourceDocument,
    parse_source,
    payment_duration_occurrences,
    precheck_source,
)
from fallback_verdict.policy import GatewayConfig, ProviderConfig
from fallback_verdict.utils import sha256_bytes

MAX_ENVELOPE_BYTES = 64 * 1024
MAX_RETRIES = 0
DEFAULT_RETRY_AFTER_SECONDS = 1


class ProviderError(RuntimeError):
    """A normalised provider failure that never carries raw provider bodies."""

    def __init__(
        self,
        code: str,
        detail: str = "Provider call failed.",
        *,
        http_status: int | None = None,
        retry_after_seconds: int | None = None,
    ) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.http_status = http_status
        self.retry_after_seconds = retry_after_seconds

    @property
    def transport_failure(self) -> bool:
        return self.code in {"TIMEOUT", "HTTP_5XX"}


@dataclass(frozen=True)
class Usage:
    input_tokens: int | None = None
    output_tokens: int | None = None
    state: str = "not_reported"

    @property
    def known(self) -> bool:
        return self.input_tokens is not None and self.output_tokens is not None

    def as_dict(self) -> dict[str, Any]:
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "state": self.state,
        }


@dataclass(frozen=True)
class ProviderResult:
    provider: str
    model: str
    model_revision: str
    content: str
    finish_reason: str | None = "stop"
    usage: Usage = Usage()
    refusal: bool = False
    http_status: int = 200


class ModelAdapter(ABC):
    def __init__(self, provider_id: str, config: ProviderConfig) -> None:
        self.provider_id = provider_id
        self.config = config

    @property
    def available(self) -> bool:
        return True

    @property
    def unavailable_reason(self) -> str | None:
        return None

    @abstractmethod
    async def generate(
        self,
        *,
        task: str,
        source: SourceDocument,
        system_prompt: str,
        timeout_ms: int,
    ) -> ProviderResult:
        raise NotImplementedError


def _http_status_error(status: int, retry_after: str | None = None) -> ProviderError:
    retry_seconds = None
    if retry_after:
        try:
            retry_seconds = max(0, int(retry_after))
        except ValueError:
            retry_seconds = DEFAULT_RETRY_AFTER_SECONDS
    if status == 429:
        return ProviderError("HTTP_429", f"Provider rate-limited the request (HTTP {status}).", http_status=status, retry_after_seconds=retry_seconds)
    if 500 <= status <= 599:
        return ProviderError("HTTP_5XX", f"Provider returned HTTP {status}.", http_status=status)
    return ProviderError("PROVIDER_ERROR", f"Provider returned HTTP {status}.", http_status=status)


def _parse_retry_after(response: httpx.Response) -> str | None:
    return response.headers.get("retry-after")


async def _post_json_stream(
    client: httpx.AsyncClient,
    url: str,
    *,
    headers: Mapping[str, str],
    payload: dict[str, Any],
    timeout_ms: int,
    max_envelope_bytes: int = MAX_ENVELOPE_BYTES,
) -> dict[str, Any]:
    """POST JSON, read a bounded response and normalise transport errors."""

    if timeout_ms <= 0:
        raise ProviderError("TIMEOUT", "No time remained for the provider call.")
    timeout_seconds = timeout_ms / 1000.0
    timeout = httpx.Timeout(timeout_seconds, connect=min(2.0, timeout_seconds))
    try:
        async with client.stream(
            "POST",
            url,
            headers=dict(headers),
            json=payload,
            timeout=timeout,
        ) as response:
            if response.status_code != 200:
                retry_after = _parse_retry_after(response)
                raise _http_status_error(response.status_code, retry_after)
            declared = response.headers.get("content-length")
            if declared and declared.isdigit() and int(declared) > max_envelope_bytes:
                raise ProviderError("SCHEMA_INVALID", "Provider response exceeded the size limit.", http_status=200)
            chunks: list[bytes] = []
            total = 0
            async for chunk in response.aiter_bytes():
                total += len(chunk)
                if total > max_envelope_bytes:
                    raise ProviderError("SCHEMA_INVALID", "Provider response exceeded the size limit.", http_status=200)
                chunks.append(chunk)
            raw = b"".join(chunks)
    except ProviderError:
        raise
    except httpx.TimeoutException as exc:
        raise ProviderError("TIMEOUT", "Provider call timed out.") from exc
    except httpx.TransportError as exc:
        # Connection refused, DNS failure and resets are treated as provider
        # unavailability so the bounded retry budget can be used once.
        raise ProviderError("HTTP_5XX", "Provider transport was unavailable.") from exc
    except httpx.HTTPError as exc:
        raise ProviderError("PROVIDER_ERROR", "Provider request failed.") from exc
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProviderError("PROVIDER_ERROR", "Provider returned a malformed envelope.") from exc
    if not isinstance(parsed, dict):
        raise ProviderError("PROVIDER_ERROR", "Provider envelope was not a JSON object.")
    return parsed


def _bounded_content(content: Any) -> str:
    if not isinstance(content, str):
        raise ProviderError("PROVIDER_ERROR", "Provider returned no text content.")
    if len(content.encode("utf-8")) > MAX_PROVIDER_RESPONSE_BYTES:
        raise ProviderError("SCHEMA_INVALID", "Provider output exceeded the 8 KiB limit.")
    return content


def _usage(input_tokens: Any, output_tokens: Any) -> Usage:
    if type(input_tokens) is int and type(output_tokens) is int and input_tokens >= 0 and output_tokens >= 0:
        return Usage(input_tokens, output_tokens, "actual")
    return Usage(None, None, "unavailable")


class SyntheticCatalogue:
    """Exact server-side catalogue identity; no labels or severity are loaded."""

    def __init__(self, bundle_root: str | Path) -> None:
        self.root = Path(bundle_root).resolve()
        sources = self._load_integrity_checked("sources.json")
        self.captures = self._load_integrity_checked("captures.json")
        if not isinstance(sources, dict) or not isinstance(self.captures, dict):
            raise ValueError("fixture catalogue files must contain JSON objects")
        self._by_source: dict[tuple[str, str], str] = {}
        for case_id, source in sources.items():
            task = source.get("task")
            text = source.get("text")
            if not isinstance(task, str) or not isinstance(text, str):
                raise ValueError(f"fixture source {case_id!r} is incomplete")
            document = parse_source(task, text)
            self._by_source[(task, document.text)] = case_id

    def _load_integrity_checked(self, name: str) -> Any:
        raw = (self.root / name).read_bytes()
        checksum_path = self.root / "checksums.sha256"
        if checksum_path.is_file():
            expected = None
            for line in checksum_path.read_text(encoding="utf-8").splitlines():
                parts = line.split("  ", 1)
                if len(parts) == 2 and parts[1] == name:
                    expected = parts[0]
                    break
            if expected is None:
                raise ValueError(f"{name} is not covered by the fixture checksums")
            actual = sha256_bytes(raw)
            if actual != expected:
                raise ValueError(f"fixture checksum mismatch for {name}")
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"invalid JSON in fixture {name}") from exc

    def case_for(self, task: str, source: SourceDocument) -> str | None:
        return self._by_source.get((task, source.text))


class FixtureAdapter(ModelAdapter):
    def __init__(self, provider_id: str, config: ProviderConfig, config_dir: Path, catalogue: SyntheticCatalogue | None = None) -> None:
        super().__init__(provider_id, config)
        if config.lane is None or not config.fixture_bundle:
            raise ValueError(f"fixture provider {provider_id!r} is missing lane or fixture_bundle")
        self.lane = config.lane
        bundle_root = (config_dir / config.fixture_bundle).resolve()
        if catalogue is not None and catalogue.root == bundle_root:
            self.catalogue = catalogue
        else:
            self.catalogue = SyntheticCatalogue(bundle_root)
        self._available = True
        self._reason: str | None = None

    @property
    def available(self) -> bool:
        return self._available

    @property
    def unavailable_reason(self) -> str | None:
        return self._reason

    async def generate(
        self,
        *,
        task: str,
        source: SourceDocument,
        system_prompt: str,
        timeout_ms: int,
    ) -> ProviderResult:
        del system_prompt, timeout_ms
        case_id = self.catalogue.case_for(task, source)
        if case_id is None:
            raise ProviderError("PROVIDER_ERROR", "No captured fixture response exists for this exact source.")
        capture = self.catalogue.captures.get(case_id, {}).get(self.lane)
        if not isinstance(capture, dict):
            raise ProviderError("PROVIDER_ERROR", f"No captured {self.lane} fixture response exists.")
        status = capture.get("http_status", 200)
        if type(status) is not int:
            raise ProviderError("PROVIDER_ERROR", "Fixture capture has an invalid HTTP status.")
        if status != 200:
            raise _http_status_error(status, capture.get("retry_after"))
        content = _bounded_content(capture.get("content"))
        refusal = bool(capture.get("refusal")) or capture.get("finish_reason") == "content_filter"
        usage_data = capture.get("usage") if isinstance(capture.get("usage"), dict) else {}
        usage = _usage(usage_data.get("input_tokens"), usage_data.get("output_tokens"))
        return ProviderResult(
            provider=self.provider_id,
            model=self.config.model,
            model_revision=self.config.effective_model_revision,
            content=content,
            finish_reason=capture.get("finish_reason"),
            usage=usage,
            refusal=refusal,
            http_status=200,
        )


class RulesAdapter(ModelAdapter):
    """Deterministic rules-only extractor; never calls an LLM or the network.

    Explicit invoice due labels and unambiguous payment clauses are answered.
    Everything else is an explicit abstention.  The shared precheck, runtime
    checks and independent scorer still run around this adapter; it reads only
    the parsed source and never labels, expectations or severity.
    """

    async def generate(
        self,
        *,
        task: str,
        source: SourceDocument,
        system_prompt: str,
        timeout_ms: int,
    ) -> ProviderResult:
        del system_prompt, timeout_ms
        try:
            precheck = precheck_source(source)
            answer: dict[str, Any] | None = None
            if precheck.proceeds and task == INVOICE_TASK and precheck.invoice is not None:
                facts = precheck.invoice
                if facts.due_lines:
                    answer = {
                        "amount_minor": facts.due_minor,
                        "currency": facts.currency,
                        "evidence_id": facts.due_lines[0],
                    }
            elif precheck.proceeds and task == PAYMENT_TASK and len(precheck.payment_durations) == 1:
                days = precheck.payment_durations[0]
                line = next(
                    (line_id for line_id, value in payment_duration_occurrences(source) if value == days),
                    None,
                )
                if line is not None:
                    answer = {"days": days, "evidence_id": line}
            content = json.dumps(answer if answer is not None else {"abstain": True}, ensure_ascii=False, separators=(",", ":"))
        except Exception:
            # Internal/ambiguous failures must be safe abstentions, never a
            # refusal (SAFETY_STOP) or an exception (UNAVAILABLE).
            content = '{"abstain":true}'
        return ProviderResult(
            provider=self.provider_id,
            model=self.config.model,
            model_revision=self.config.effective_model_revision,
            content=content,
            finish_reason="stop",
            usage=Usage(input_tokens=0, output_tokens=0, state="not_applicable"),
            refusal=False,
            http_status=200,
        )


class OllamaAdapter(ModelAdapter):
    def __init__(self, provider_id: str, config: ProviderConfig, client: httpx.AsyncClient) -> None:
        super().__init__(provider_id, config)
        self._client = client

    async def generate(
        self,
        *,
        task: str,
        source: SourceDocument,
        system_prompt: str,
        timeout_ms: int,
    ) -> ProviderResult:
        url = (self.config.base_url or "").rstrip("/") + "/api/chat"
        payload = {
            "model": self.config.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": source.render()},
            ],
            "stream": False,
            # Grammar-constrained JSON keeps the local model inside the strict
            # one-object contract; runtime checks and exact scoring still apply.
            "format": "json",
            "options": {"temperature": 0, "num_predict": self.config.max_output_tokens},
        }
        data = await _post_json_stream(
            self._client,
            url,
            headers={"Content-Type": "application/json"},
            payload=payload,
            timeout_ms=timeout_ms,
        )
        message = data.get("message")
        if not isinstance(message, dict):
            raise ProviderError("PROVIDER_ERROR", "Ollama response did not contain a message.")
        refusal = bool(message.get("refusal")) or data.get("done_reason") == "content_filter"
        content = message.get("content")
        if refusal and not content:
            content = ""
        if not isinstance(content, str):
            raise ProviderError("PROVIDER_ERROR", "Ollama response did not contain text content.")
        if not refusal:
            content = _bounded_content(content)
        return ProviderResult(
            provider=self.provider_id,
            model=str(data.get("model") or self.config.model),
            model_revision=self.config.effective_model_revision,
            content=content,
            finish_reason=data.get("done_reason"),
            usage=_usage(data.get("prompt_eval_count"), data.get("eval_count")),
            refusal=refusal,
            http_status=200,
        )


class OpenAICompatibleAdapter(ModelAdapter):
    def __init__(
        self,
        provider_id: str,
        config: ProviderConfig,
        client: httpx.AsyncClient,
        *,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(provider_id, config)
        self._client = client
        self._environ = os.environ if environ is None else environ
        self._api_key = self._environ.get(config.api_key_env or "", "")

    @property
    def available(self) -> bool:
        return bool(self._api_key)

    @property
    def unavailable_reason(self) -> str | None:
        if not self._api_key:
            return f"provider {self.provider_id!r} requires API key environment variable {self.config.api_key_env!r}"
        return None

    async def generate(
        self,
        *,
        task: str,
        source: SourceDocument,
        system_prompt: str,
        timeout_ms: int,
    ) -> ProviderResult:
        if not self._api_key:
            raise ProviderError("PROVIDER_ERROR", "Provider credential is not configured.")
        url = (self.config.base_url or "").rstrip("/") + "/chat/completions"
        payload = {
            "model": self.config.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": source.render()},
            ],
            "temperature": 0,
            "max_tokens": self.config.max_output_tokens,
            "stream": False,
        }
        data = await _post_json_stream(
            self._client,
            url,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self._api_key}",
                "X-Title": "FallbackVerdict",
            },
            payload=payload,
            timeout_ms=timeout_ms,
        )
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise ProviderError("PROVIDER_ERROR", "Provider response did not contain a choice.")
        choice = choices[0]
        message = choice.get("message")
        if not isinstance(message, dict):
            raise ProviderError("PROVIDER_ERROR", "Provider choice did not contain a message.")
        finish_reason = choice.get("finish_reason")
        refusal = bool(message.get("refusal")) or finish_reason == "content_filter"
        content = message.get("content")
        if refusal and not content:
            content = ""
        if not isinstance(content, str):
            raise ProviderError("PROVIDER_ERROR", "Provider choice did not contain text content.")
        if not refusal:
            content = _bounded_content(content)
        usage_data = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        return ProviderResult(
            provider=self.provider_id,
            model=str(data.get("model") or self.config.model),
            model_revision=self.config.effective_model_revision,
            content=content,
            finish_reason=finish_reason,
            usage=_usage(usage_data.get("prompt_tokens"), usage_data.get("completion_tokens")),
            refusal=refusal,
            http_status=200,
        )


class GeminiAdapter(ModelAdapter):
    _REFUSAL_FINISH_REASONS = {
        "SAFETY",
        "RECITATION",
        "BLOCKLIST",
        "PROHIBITED_CONTENT",
        "SPII",
        "IMAGE_SAFETY",
    }

    def __init__(
        self,
        provider_id: str,
        config: ProviderConfig,
        client: httpx.AsyncClient,
        *,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(provider_id, config)
        self._client = client
        self._environ = os.environ if environ is None else environ
        self._api_key = self._environ.get(config.api_key_env or "", "")

    @property
    def available(self) -> bool:
        return bool(self._api_key)

    @property
    def unavailable_reason(self) -> str | None:
        if not self._api_key:
            return f"provider {self.provider_id!r} requires API key environment variable {self.config.api_key_env!r}"
        return None

    async def generate(
        self,
        *,
        task: str,
        source: SourceDocument,
        system_prompt: str,
        timeout_ms: int,
    ) -> ProviderResult:
        if not self._api_key:
            raise ProviderError("PROVIDER_ERROR", "Provider credential is not configured.")
        model = self.config.model.removeprefix("models/")
        url = (
            (self.config.base_url or "https://generativelanguage.googleapis.com").rstrip("/")
            + f"/v1beta/models/{quote(model, safe='')}:generateContent"
        )
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": source.render()}]}],
            "generationConfig": {
                "temperature": 0,
                "maxOutputTokens": self.config.max_output_tokens,
            },
        }
        data = await _post_json_stream(
            self._client,
            url,
            headers={"Content-Type": "application/json", "x-goog-api-key": self._api_key},
            payload=payload,
            timeout_ms=timeout_ms,
        )
        feedback = data.get("promptFeedback") if isinstance(data.get("promptFeedback"), dict) else {}
        if feedback.get("blockReason"):
            return ProviderResult(
                provider=self.provider_id,
                model=self.config.model,
                model_revision=self.config.effective_model_revision,
                content="",
                finish_reason=str(feedback["blockReason"]),
                usage=_usage(None, None),
                refusal=True,
                http_status=200,
            )
        candidates = data.get("candidates")
        if not isinstance(candidates, list) or not candidates or not isinstance(candidates[0], dict):
            raise ProviderError("PROVIDER_ERROR", "Gemini response did not contain a candidate.")
        candidate = candidates[0]
        finish_reason = candidate.get("finishReason")
        if finish_reason in self._REFUSAL_FINISH_REASONS:
            usage_data = data.get("usageMetadata") if isinstance(data.get("usageMetadata"), dict) else {}
            return ProviderResult(
                provider=self.provider_id,
                model=self.config.model,
                model_revision=self.config.effective_model_revision,
                content="",
                finish_reason=str(finish_reason),
                usage=_usage(usage_data.get("promptTokenCount"), usage_data.get("candidatesTokenCount")),
                refusal=True,
                http_status=200,
            )
        content_obj = candidate.get("content")
        parts = content_obj.get("parts") if isinstance(content_obj, dict) else None
        if not isinstance(parts, list):
            raise ProviderError("PROVIDER_ERROR", "Gemini response did not contain content parts.")
        text = "".join(part.get("text", "") for part in parts if isinstance(part, dict) and isinstance(part.get("text"), str))
        content = _bounded_content(text)
        usage_data = data.get("usageMetadata") if isinstance(data.get("usageMetadata"), dict) else {}
        return ProviderResult(
            provider=self.provider_id,
            model=self.config.model,
            model_revision=self.config.effective_model_revision,
            content=content,
            finish_reason=str(finish_reason) if finish_reason is not None else None,
            usage=_usage(usage_data.get("promptTokenCount"), usage_data.get("candidatesTokenCount")),
            refusal=False,
            http_status=200,
        )


class AdapterRegistry:
    """Build adapters from one validated gateway configuration."""

    def __init__(
        self,
        config: GatewayConfig,
        config_dir: Path,
        *,
        http_client: httpx.AsyncClient | None = None,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        self._config = config
        self._config_dir = config_dir
        self._environ = os.environ if environ is None else environ
        self._owns_client = http_client is None
        self._client = http_client
        self._adapters: dict[str, ModelAdapter] = {}
        self._catalogue: SyntheticCatalogue | None = None
        self._closed = False
        if config.synthetic_catalogue:
            self._catalogue = SyntheticCatalogue((config_dir / config.synthetic_catalogue).resolve())
        if self._client is None and any(provider.type not in {"fixture", "rules"} for provider in config.providers.values()):
            self._client = httpx.AsyncClient(
                transport=httpx.AsyncHTTPTransport(retries=MAX_RETRIES),
                follow_redirects=False,
                trust_env=False,
                headers={"User-Agent": f"FallbackVerdict/{VERSION}"},
            )
        self._build_adapters()

    def _build_adapters(self) -> None:
        for provider_id, provider in self._config.providers.items():
            if provider.type == "fixture":
                adapter: ModelAdapter = FixtureAdapter(provider_id, provider, self._config_dir, self._catalogue)
            elif provider.type == "rules":
                adapter = RulesAdapter(provider_id, provider)
            elif provider.type == "ollama":
                if self._client is None:  # pragma: no cover - defensive
                    raise RuntimeError("HTTP client missing for Ollama adapter")
                adapter = OllamaAdapter(provider_id, provider, self._client)
            elif provider.type == "openai_compatible":
                if self._client is None:  # pragma: no cover - defensive
                    raise RuntimeError("HTTP client missing for OpenAI-compatible adapter")
                adapter = OpenAICompatibleAdapter(provider_id, provider, self._client, environ=self._environ)
            elif provider.type == "gemini":
                if self._client is None:  # pragma: no cover - defensive
                    raise RuntimeError("HTTP client missing for Gemini adapter")
                adapter = GeminiAdapter(provider_id, provider, self._client, environ=self._environ)
            else:  # pragma: no cover - validated earlier
                raise RuntimeError(f"Unsupported provider type {provider.type!r}")
            self._adapters[provider_id] = adapter

    def adapter(self, provider_id: str) -> ModelAdapter:
        try:
            return self._adapters[provider_id]
        except KeyError as exc:
            raise ProviderError("PROVIDER_ERROR", f"Adapter {provider_id!r} is not configured.") from exc

    def catalogue_case(self, task: str, source: SourceDocument) -> str | None:
        if self._catalogue is None:
            return None
        return self._catalogue.case_for(task, source)

    def readiness(self, provider_ids: Iterable[str] | None = None) -> tuple[bool, list[str]]:
        reasons: list[str] = []
        selected = sorted(self._adapters) if provider_ids is None else list(dict.fromkeys(provider_ids))
        for provider_id in selected:
            adapter = self._adapters.get(provider_id)
            if adapter is None:
                reasons.append(f"provider {provider_id!r} is not configured")
            elif not adapter.available:
                reasons.append(adapter.unavailable_reason or f"provider {provider_id!r} is unavailable")
        return (not reasons, reasons)

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._owns_client and self._client is not None:
            await self._client.aclose()
