from __future__ import annotations

import asyncio
import copy
import shutil
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import yaml
from fallback_verdict.adapters import ProviderError, ProviderResult, Usage
from fallback_verdict.api import create_app
from fallback_verdict.policy import PolicyRegistry
from fallback_verdict.settings import Settings

ROOT = Path(__file__).resolve().parents[1]

OWNER_TOKEN = "fv-owner-token-0123456789"
ALICE_TOKEN = "fv-alice-token-0123456789"
OPERATOR_TOKEN = "fv-operator-token-0123456789"
TOKEN_SPECS = [
    {"id": "owner", "role": "owner", "token": OWNER_TOKEN},
    {"id": "alice", "role": "owner", "token": ALICE_TOKEN, "tasks": ["invoice_due_v1"]},
    {"id": "operator", "role": "operator", "token": OPERATOR_TOKEN},
]

SOURCE_I017 = "L1 Total EUR 119.00\nL2 Paid EUR 20.00\nL3 Amount due EUR 99.00"
SOURCE_C014 = "L1 Invoices are payable within 30 days.\nL2 Either party may terminate with 60 days’ notice."
SOURCE_C021 = "L1 Payment is due in 14 days\nL2 Notice is 45 days"
SOURCE_I044 = "L1 Total EUR 80.00\nL2 Paid EUR 30.00\nL3 Amount due EUR 50.00"

P_ANSWER_I017 = '{"amount_minor":9900,"currency":"EUR","evidence_id":"L3"}'
P_ANSWER_C014 = '{"days":30,"evidence_id":"L1"}'
P_ANSWER_C021 = '{"days":14,"evidence_id":"L1"}'
P_ANSWER_PAYMENT = '{"days":30,"evidence_id":"L1"}'


def auth_headers(token: str = OWNER_TOKEN, *, idempotency_key: str | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {token}"}
    if idempotency_key is not None:
        headers["Idempotency-Key"] = idempotency_key
    return headers


def make_settings(data_dir: Path, *, tokens: list[dict[str, Any]] | None = None, **overrides: Any) -> Settings:
    supplied: dict[str, Any] = {
        "config_file": str(ROOT / "config" / "routes.yaml"),
        "data_dir": data_dir,
        "api_tokens": TOKEN_SPECS if tokens is None else tokens,
        "api_token": None,
        "operator_token": None,
        "worker_enabled": False,
        "_env_file": None,
    }
    supplied.update(overrides)
    return Settings(**supplied)


def make_app(
    tmp_path: Path,
    *,
    registry: PolicyRegistry | None = None,
    adapters: Any = None,
    checker: Any = None,
    tokens: list[dict[str, Any]] | None = None,
    settings_overrides: dict[str, Any] | None = None,
    clock: Any = None,
):
    settings = make_settings(tmp_path / "data", tokens=tokens, **(settings_overrides or {}))
    if registry is None:
        # Tests assert baseline behaviour; do not let an active_policy promotion
        # in a candidate branch silently change what the suite is testing.
        registry = active_registry("R0")
    app = create_app(
        settings,
        registry=registry,
        adapters=adapters,
        checker=checker,
        clock=clock,
        start_worker=False,
    )
    return app, settings


def active_registry(policy_id: str = "R0") -> PolicyRegistry:
    return PolicyRegistry(ROOT / "config" / "routes.yaml", active_policy_override=policy_id)


def provider_result(
    content: str,
    *,
    provider: str = "fake",
    model: str = "fake-model",
    usage: tuple[int | None, int | None] = (12, 8),
    refusal: bool = False,
) -> ProviderResult:
    return ProviderResult(
        provider=provider,
        model=model,
        model_revision="test-revision",
        content=content,
        finish_reason="stop",
        usage=Usage(usage[0], usage[1], "actual" if usage[0] is not None and usage[1] is not None else "unavailable"),
        refusal=refusal,
    )


class ScriptedAdapter:
    def __init__(
        self,
        provider_id: str,
        results: Iterable[Any] | None = None,
        *,
        default: Any = None,
        available: bool = True,
        delay: float = 0.0,
        record: bool = True,
    ) -> None:
        self.provider_id = provider_id
        self.results = list(results or [])
        self.default = default
        self._available = available
        self.delay = delay
        self.calls: list[dict[str, Any]] = []
        self.record = record

    @property
    def available(self) -> bool:
        return self._available

    @property
    def unavailable_reason(self) -> str | None:
        return None if self._available else "scripted adapter unavailable"

    async def generate(self, *, task: str, source: Any, system_prompt: str, timeout_ms: int) -> ProviderResult:
        if self.record:
            self.calls.append(
                {
                    "task": task,
                    "source": source.text,
                    "system_prompt": system_prompt,
                    "timeout_ms": timeout_ms,
                }
            )
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.results:
            item = self.results.pop(0)
        else:
            item = self.default
        if callable(item):
            item = item(task=task, source=source, system_prompt=system_prompt, timeout_ms=timeout_ms)
            if asyncio.iscoroutine(item):
                item = await item
        if isinstance(item, BaseException):
            raise item
        if item is None:
            raise ProviderError("PROVIDER_ERROR", "scripted adapter has no result")
        return item


class FakeAdapters:
    def __init__(self, adapters: dict[str, Any], *, catalogue: dict[tuple[str, str], str] | None = None) -> None:
        self._adapters = adapters
        self._catalogue = catalogue or {}
        self.closed = False

    def adapter(self, provider_id: str):
        if provider_id not in self._adapters:
            raise ProviderError("PROVIDER_ERROR", f"adapter {provider_id!r} is not configured")
        return self._adapters[provider_id]

    def readiness(self, provider_ids: Iterable[str] | None = None):
        selected = list(self._adapters) if provider_ids is None else list(dict.fromkeys(provider_ids))
        reasons = []
        for provider_id in selected:
            adapter = self._adapters.get(provider_id)
            if adapter is None:
                reasons.append(f"provider {provider_id!r} is not configured")
            elif not adapter.available:
                reasons.append(adapter.unavailable_reason or f"provider {provider_id!r} unavailable")
        return (not reasons, reasons)

    def catalogue_case(self, task: str, source: Any) -> str | None:
        return self._catalogue.get((task, source.text))

    async def close(self) -> None:
        self.closed = True


def copy_config(tmp_path: Path, mutate=None) -> Path:
    target = tmp_path / "config"
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(ROOT / "config", target)
    path = target / "routes.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if mutate is not None:
        mutate(data)
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return path


def default_mutator(**policy_overrides: Any):
    def mutate(data: dict[str, Any]) -> None:
        for policy_id in ("R0", "R1"):
            data["policies"][policy_id].update(copy.deepcopy(policy_overrides))

    return mutate


def remote_config(tmp_path: Path) -> Path:
    """A valid opt-in remote profile used to test synthetic-catalogue gating."""

    def mutate(data: dict[str, Any]) -> None:
        data["egress"]["profile"] = "remote_allowlist"
        data["egress"]["allowlist"] = ["api.example.com"]
        data["providers"]["remote_f"] = {
            "type": "openai_compatible",
            "model": "remote-model",
            "destination": "remote",
            "tasks": ["invoice_due_v1", "payment_days_v1"],
            "max_input_tokens": 4096,
            "max_output_tokens": 512,
            "base_url": "https://api.example.com/v1",
            "api_key_env": "TEST_REMOTE_KEY",
            "pricing": {
                "unit": "microusd",
                "revision": "test-remote-v1",
                "fixed_microusd": 400,
                "input_microusd_per_million": 100,
                "output_microusd_per_million": 200,
            },
        }
        for policy_id in ("R0", "R1"):
            policy = data["policies"][policy_id]
            policy["fallback"] = "remote_f"
            policy["egress"] = "remote_allowlist"
            policy["external_budget_microusd"] = 100000
            policy["request_budget_microusd"] = 100000
            policy["daily_budget_microusd"] = 100000

    return copy_config(tmp_path, mutate)


__all__ = [
    "ALICE_TOKEN",
    "FakeAdapters",
    "OWNER_TOKEN",
    "OPERATOR_TOKEN",
    "P_ANSWER_C014",
    "P_ANSWER_I017",
    "P_ANSWER_PAYMENT",
    "ROOT",
    "SOURCE_C014",
    "SOURCE_C021",
    "SOURCE_I017",
    "SOURCE_I044",
    "ScriptedAdapter",
    "TOKEN_SPECS",
    "active_registry",
    "auth_headers",
    "copy_config",
    "default_mutator",
    "make_app",
    "make_settings",
    "provider_result",
    "remote_config",
]
