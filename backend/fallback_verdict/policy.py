"""Strict configuration loading and immutable policy snapshots."""

from __future__ import annotations

import logging
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from fallback_verdict.contracts import TASKS
from fallback_verdict.utils import (
    canonical_json_bytes,
    expand_env_recursive,
    sha256_bytes,
    sha256_text,
)

LOGGER = logging.getLogger(__name__)

RECOVERABLE_CODES = (
    "TIMEOUT",
    "HTTP_429",
    "HTTP_5XX",
    "CIRCUIT_OPEN",
    "INVALID_JSON",
    "SCHEMA_INVALID",
    "BAD_CITATION",
    "DUE_MISMATCH",
)

_NAME_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,63}$")


class ConfigError(RuntimeError):
    """Configuration is invalid; startup or reload must fail closed."""


class DuplicateKeyError(yaml.YAMLError):
    pass


class _UniqueKeyLoader(yaml.SafeLoader):
    """SafeLoader that rejects duplicate mapping keys instead of overwriting."""


def _construct_mapping(loader: _UniqueKeyLoader, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
    mapping: dict[Any, Any] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            line = key_node.start_mark.line + 1
            raise DuplicateKeyError(f"Duplicate YAML mapping key {key!r} at line {line}.")
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping)


def _strict_yaml_load(path: Path) -> dict[str, Any]:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"Cannot read configuration file {path}: {exc}") from exc
    try:
        loaded = yaml.load(raw, Loader=_UniqueKeyLoader)  # noqa: S506 - SafeLoader subclass
    except DuplicateKeyError as exc:
        raise ConfigError(str(exc)) from exc
    except yaml.YAMLError as exc:
        raise ConfigError(f"Invalid YAML in {path}: {exc}") from exc
    if not isinstance(loaded, dict):
        raise ConfigError(f"Configuration file {path} must contain one YAML mapping.")
    try:
        return expand_env_recursive(loaded, source=str(path))
    except ValueError as exc:
        raise ConfigError(str(exc)) from exc


class Pricing(BaseModel):
    model_config = ConfigDict(extra="forbid")

    unit: Literal["microusd", "simulated_microusd"] = "microusd"
    revision: str = Field(min_length=1, max_length=120)
    fixed_microusd: int = Field(default=0, ge=0)
    input_microusd_per_million: int = Field(default=0, ge=0)
    output_microusd_per_million: int = Field(default=0, ge=0)

    @staticmethod
    def _ceil_div(numerator: int, denominator: int) -> int:
        return (numerator + denominator - 1) // denominator

    def upper_bound(self, max_input_tokens: int, max_output_tokens: int) -> int:
        return (
            self.fixed_microusd
            + self._ceil_div(max_input_tokens * self.input_microusd_per_million, 1_000_000)
            + self._ceil_div(max_output_tokens * self.output_microusd_per_million, 1_000_000)
        )

    def actual_cost(self, input_tokens: int | None, output_tokens: int | None) -> int | None:
        token_rates_zero = self.input_microusd_per_million == 0 and self.output_microusd_per_million == 0
        if token_rates_zero:
            return self.fixed_microusd
        if input_tokens is None or output_tokens is None:
            return None
        return (
            self.fixed_microusd
            + self._ceil_div(input_tokens * self.input_microusd_per_million, 1_000_000)
            + self._ceil_div(output_tokens * self.output_microusd_per_million, 1_000_000)
        )


class ProviderConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["fixture", "ollama", "openai_compatible", "gemini", "rules"]
    model: str = Field(min_length=1, max_length=200)
    model_revision: str | None = Field(default=None, max_length=200)
    destination: Literal["local", "remote"]
    tasks: list[str] = Field(min_length=1)
    max_input_tokens: int = Field(gt=0, le=1_000_000)
    max_output_tokens: int = Field(gt=0, le=131_072)
    max_concurrency: int = Field(default=1, ge=1, le=64)
    pricing: Pricing
    lane: Literal["P", "F"] | None = None
    fixture_bundle: str | None = None
    base_url: str | None = None
    api_key_env: str | None = None

    @field_validator("tasks")
    @classmethod
    def _tasks_unique(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("provider tasks must not contain duplicates")
        unknown = [task for task in value if task not in TASKS]
        if unknown:
            raise ValueError(f"unknown provider tasks: {unknown}")
        return value

    @field_validator("api_key_env")
    @classmethod
    def _env_name(cls, value: str | None) -> str | None:
        if value is not None and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", value):
            raise ValueError("api_key_env must be an environment variable name")
        return value

    @model_validator(mode="after")
    def _provider_type_rules(self) -> ProviderConfig:
        if self.type == "fixture":
            if self.lane is None or not self.fixture_bundle:
                raise ValueError("fixture providers require lane and fixture_bundle")
            if self.base_url or self.api_key_env:
                raise ValueError("fixture providers cannot set base_url or api_key_env")
        elif self.type == "rules":
            if self.destination != "local" or self.lane is not None:
                raise ValueError("rules providers must be local and must not set lane")
            if self.fixture_bundle or self.base_url or self.api_key_env:
                raise ValueError("rules providers cannot set fixture_bundle, base_url or api_key_env")
            if (
                self.pricing.fixed_microusd
                or self.pricing.input_microusd_per_million
                or self.pricing.output_microusd_per_million
            ):
                raise ValueError("rules providers must have zero pricing")
        elif self.type == "ollama":
            if self.destination != "local" or self.lane is not None:
                raise ValueError("ollama providers must be local and must not set lane")
            if not self.base_url:
                raise ValueError("ollama providers require base_url")
            if self.api_key_env:
                raise ValueError("ollama providers do not use api_key_env")
        elif self.type == "openai_compatible":
            if self.destination != "remote" or self.lane is not None:
                raise ValueError("openai_compatible providers must be remote and must not set lane")
            if not self.base_url or not self.api_key_env:
                raise ValueError("openai_compatible providers require base_url and api_key_env")
        else:  # gemini
            if self.destination != "remote" or self.lane is not None:
                raise ValueError("gemini providers must be remote and must not set lane")
            if not self.api_key_env:
                raise ValueError("gemini providers require api_key_env")
            if not self.base_url:
                self.base_url = "https://generativelanguage.googleapis.com"
        if self.destination == "remote" and self.pricing.unit != "microusd":
            raise ValueError("remote providers must use the real microusd price unit")
        if self.destination == "local" and self.pricing.unit == "microusd" and self.pricing.fixed_microusd > 0:
            # A local model may carry a simulated fixed charge for tests/demo only.
            if self.type != "ollama":
                raise ValueError("only simulated or zero local charges are allowed for local providers")
        if self.destination == "remote":
            if not self.base_url:
                raise ValueError("remote providers require base_url")
            parsed = urlparse(self.base_url)
            if parsed.scheme not in {"http", "https"} or not parsed.hostname:
                raise ValueError("provider base_url must be an absolute http(s) URL")
        return self

    @property
    def effective_model_revision(self) -> str:
        return self.model_revision or self.model


class EgressConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile: Literal["local_only", "remote_allowlist"] = "local_only"
    allowlist: list[str] = Field(default_factory=list)
    local_hosts: list[str] = Field(
        default_factory=lambda: ["127.0.0.1", "localhost", "::1", "ollama", "host.docker.internal"]
    )

    @field_validator("allowlist", "local_hosts")
    @classmethod
    def _clean_hosts(cls, value: list[str]) -> list[str]:
        cleaned = []
        for host in value:
            candidate = host.strip().lower()
            if not candidate or "/" in candidate or " " in candidate:
                raise ValueError(f"invalid egress host {host!r}")
            cleaned.append(candidate)
        if len(set(cleaned)) != len(cleaned):
            raise ValueError("egress host lists must not contain duplicates")
        return cleaned

    @model_validator(mode="after")
    def _profile_rules(self) -> EgressConfig:
        if self.profile == "local_only" and self.allowlist:
            raise ValueError("allowlist must be empty when egress profile is local_only")
        return self


class GatewayRuntimeConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    queue_limit: int = Field(default=8, ge=1, le=1000)
    idempotency_ttl_hours: int = Field(default=24, ge=1, le=168)
    trace_retention_days: int = Field(default=7, ge=1, le=90)
    event_retention_days: int = Field(default=7, ge=1, le=90)


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(default=1, ge=1)
    id: str = Field(min_length=1, max_length=64)
    tasks: list[str] = Field(min_length=1)
    primary: str
    fallback: str
    max_attempts: int = Field(default=2, ge=1, le=2)
    deadline_ms: int = Field(gt=0)
    attempt_timeout_ms: list[int] = Field(min_length=1, max_length=2)
    finalize_reserve_ms: int = Field(ge=0)
    fallback_min_ms: int = Field(ge=0)
    fallback_on: list[str] = Field(default_factory=list)
    escalate_on_multiple_durations: bool = False
    egress: Literal["local_only", "remote_allowlist"] = "local_only"
    shadow_basis_points: int = Field(default=0, ge=0, le=10_000)
    external_budget_microusd: int = Field(default=0, ge=0)
    request_budget_microusd: int = Field(default=5000, ge=0)
    daily_budget_microusd: int = Field(default=1_000_000, ge=0)

    @field_validator("id", "primary", "fallback")
    @classmethod
    def _name(cls, value: str) -> str:
        if not _NAME_PATTERN.fullmatch(value):
            raise ValueError("must match [A-Za-z][A-Za-z0-9_.-]{0,63}")
        return value

    @field_validator("tasks")
    @classmethod
    def _tasks(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("policy tasks must not contain duplicates")
        unknown = [task for task in value if task not in TASKS]
        if unknown:
            raise ValueError(f"unknown policy tasks: {unknown}")
        return value

    @field_validator("fallback_on")
    @classmethod
    def _fallback_codes(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("fallback_on must not contain duplicates")
        unknown = [code for code in value if code not in RECOVERABLE_CODES]
        if unknown:
            raise ValueError(f"unsupported fallback codes: {unknown}")
        return value

    @model_validator(mode="after")
    def _policy_invariants(self) -> Policy:
        if self.primary == self.fallback:
            raise ValueError("primary and fallback providers must be distinct")
        if len(self.attempt_timeout_ms) != self.max_attempts:
            raise ValueError("attempt_timeout_ms must contain one entry per allowed attempt")
        if any(timeout <= 0 for timeout in self.attempt_timeout_ms):
            raise ValueError("attempt timeouts must be positive")
        if self.deadline_ms <= self.finalize_reserve_ms:
            raise ValueError("deadline_ms must exceed finalize_reserve_ms")
        if self.max_attempts == 1 and self.fallback_on:
            # A single-attempt policy may keep the list for a later override, but it
            # cannot dispatch fallback. Keeping the predicate is harmless.
            pass
        return self


class GatewayConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(default=1, ge=1)
    active_policy: str
    synthetic_catalogue: str | None = None
    tasks: list[str] = Field(min_length=1)
    model_aliases: dict[str, str] = Field(default_factory=dict)
    egress: EgressConfig = Field(default_factory=EgressConfig)
    gateway: GatewayRuntimeConfig = Field(default_factory=GatewayRuntimeConfig)
    prompts: dict[str, str]
    policies: dict[str, Policy] = Field(min_length=1)
    providers: dict[str, ProviderConfig] = Field(min_length=1)

    @field_validator("tasks")
    @classmethod
    def _tasks(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("tasks must not contain duplicates")
        unknown = [task for task in value if task not in TASKS]
        if unknown:
            raise ValueError(f"unknown tasks: {unknown}")
        return value

    @model_validator(mode="after")
    def _config_invariants(self) -> GatewayConfig:
        for policy_id, policy in self.policies.items():
            if policy.id != policy_id:
                raise ValueError(f"policy key {policy_id!r} must equal policy.id {policy.id!r}")
        if self.active_policy not in self.policies:
            raise ValueError(f"active_policy {self.active_policy!r} is not defined")
        if set(self.prompts) != set(self.tasks):
            raise ValueError("prompts must define exactly one entry for every configured task")
        for task in self.tasks:
            if task not in TASKS:
                raise ValueError(f"unsupported task {task!r}")
        for provider_id in self.providers:
            if not _NAME_PATTERN.fullmatch(provider_id):
                raise ValueError(f"invalid provider name {provider_id!r}")
        self._validate_aliases()
        for policy_id, policy in self.policies.items():
            self._validate_policy(policy_id, policy)
            if policy.egress == "remote_allowlist" and not self.synthetic_catalogue:
                raise ValueError(
                    f"policy {policy.id!r} uses remote egress and requires synthetic_catalogue for exact-match gating"
                )
        return self

    def _validate_aliases(self) -> None:
        for alias, target in self.model_aliases.items():
            if not isinstance(alias, str) or not alias or len(alias) > 64:
                raise ValueError(f"invalid model alias {alias!r}")
            if alias in self.tasks and target != alias:
                raise ValueError(f"model alias {alias!r} cannot remap a canonical task name")
            if not isinstance(target, str):
                raise ValueError(f"model alias {alias!r} must map to a string")
        for alias in self.model_aliases:
            self.resolve_model(alias)

    def resolve_model(self, name: str) -> str:
        """Resolve a model alias, rejecting unknown aliases and cycles."""

        if not isinstance(name, str) or not name:
            raise ConfigError("model must be a non-empty string")
        canonical = set(self.tasks)
        if name in canonical and (name not in self.model_aliases or self.model_aliases[name] == name):
            return name
        seen: set[str] = set()
        current = name
        while current in self.model_aliases:
            if current in seen:
                raise ValueError(f"model alias cycle detected at {current!r}")
            seen.add(current)
            current = self.model_aliases[current]
            if current in canonical:
                return current
        if current in canonical:
            return current
        raise ValueError(f"unknown model or task alias {name!r}")

    def _validate_policy(self, policy_id: str, policy: Policy) -> None:
        for task in policy.tasks:
            if task not in self.tasks:
                raise ValueError(f"policy {policy_id!r} uses task {task!r} that is not configured")
        for provider_id in (policy.primary, policy.fallback):
            if provider_id not in self.providers:
                raise ValueError(f"policy {policy_id!r} references unknown provider {provider_id!r}")
        primary = self.providers[policy.primary]
        fallback = self.providers[policy.fallback]
        if not set(policy.tasks).issubset(set(primary.tasks)):
            raise ValueError(f"primary provider {policy.primary!r} does not support every task in policy {policy_id!r}")
        if not set(policy.tasks).issubset(set(fallback.tasks)):
            raise ValueError(f"fallback provider {policy.fallback!r} does not support every task in policy {policy_id!r}")
        if primary.type == "fixture" and primary.lane != "P":
            raise ValueError(f"fixture primary provider {policy.primary!r} must have lane P")
        if fallback.type == "fixture" and fallback.lane != "F":
            raise ValueError(f"fixture fallback provider {policy.fallback!r} must have lane F")
        if policy.egress == "remote_allowlist" and self.egress.profile != "remote_allowlist":
            raise ValueError(f"policy {policy_id!r} requests remote egress but the configuration is local_only")
        for provider in (primary, fallback):
            if provider.destination == "remote":
                if policy.egress != "remote_allowlist":
                    raise ValueError(f"policy {policy_id!r} is local_only but uses remote provider {provider.model!r}")
                host = (urlparse(provider.base_url or "").hostname or "").lower()
                if host not in self.egress.allowlist:
                    raise ValueError(f"remote provider host {host!r} is not in the egress allowlist")
                if policy.external_budget_microusd <= 0:
                    raise ValueError(f"policy {policy_id!r} has no external budget for a remote provider")
            elif provider.type == "ollama":
                host = (urlparse(provider.base_url or "").hostname or "").lower()
                if host not in self.egress.local_hosts:
                    raise ValueError(f"local provider host {host!r} is not in egress.local_hosts")
        if policy.deadline_ms - policy.finalize_reserve_ms < policy.fallback_min_ms:
            LOGGER.warning(
                "policy %s cannot start fallback: deadline-reserve=%sms < fallback_min_ms=%sms",
                policy_id,
                policy.deadline_ms - policy.finalize_reserve_ms,
                policy.fallback_min_ms,
            )


@dataclass(frozen=True)
class PolicySnapshot:
    id: str
    policy: Policy
    providers: dict[str, dict[str, Any]]
    prompt_digests: dict[str, str]
    digest: str
    prompts: dict[str, str] = field(default_factory=dict, compare=False, repr=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "policy": self.policy.model_dump(mode="json"),
            "providers": self.providers,
            "prompt_digests": self.prompt_digests,
            "digest": self.digest,
        }

    def price_for(self, provider_id: str) -> Pricing:
        pricing = self.providers[provider_id].get("pricing")
        if not isinstance(pricing, dict):
            raise ConfigError(f"snapshot provider {provider_id!r} has no pricing")
        try:
            return Pricing.model_validate(pricing)
        except Exception as exc:  # pragma: no cover - defensive
            raise ConfigError(f"snapshot provider {provider_id!r} has invalid pricing") from exc


def provider_snapshot(provider: ProviderConfig) -> dict[str, Any]:
    data = provider.model_dump(mode="json", exclude={"api_key_env"})
    data["model_revision"] = provider.effective_model_revision
    return data


def compute_policy_digest(
    policy_data: dict[str, Any], providers: dict[str, dict[str, Any]], prompt_digests: dict[str, str]
) -> str:
    return sha256_bytes(
        canonical_json_bytes(
            {"policy": policy_data, "providers": providers, "prompt_digests": prompt_digests}
        )
    )


def build_snapshot(policy: Policy, config: GatewayConfig, prompt_digests: dict[str, str], prompts: dict[str, str]) -> PolicySnapshot:
    referenced = {
        provider_id: provider_snapshot(config.providers[provider_id])
        for provider_id in (policy.primary, policy.fallback)
    }
    digest = compute_policy_digest(policy.model_dump(mode="json"), referenced, prompt_digests)
    return PolicySnapshot(
        id=policy.id,
        policy=policy,
        providers=referenced,
        prompt_digests=prompt_digests,
        digest=digest,
        prompts=prompts,
    )


def snapshot_from_dict(data: dict[str, Any]) -> PolicySnapshot:
    """Validate and reconstruct a snapshot embedded in an evidence bundle."""

    try:
        policy_id = data["id"]
        policy = Policy.model_validate(data["policy"])
        providers = data["providers"]
        prompt_digests = data["prompt_digests"]
        digest = data["digest"]
    except Exception as exc:
        raise ConfigError(f"invalid policy snapshot: {exc}") from exc
    if policy_id != policy.id:
        raise ConfigError("snapshot id does not match policy.id")
    if not isinstance(providers, dict) or not isinstance(prompt_digests, dict):
        raise ConfigError("snapshot providers and prompt_digests must be mappings")
    computed = compute_policy_digest(policy.model_dump(mode="json"), providers, prompt_digests)
    if computed != digest:
        raise ConfigError(f"policy snapshot {policy_id!r} failed its digest check")
    for provider_id in (policy.primary, policy.fallback):
        if provider_id not in providers:
            raise ConfigError(f"policy snapshot {policy_id!r} is missing provider {provider_id!r}")
    return PolicySnapshot(
        id=policy_id,
        policy=policy,
        providers=providers,
        prompt_digests=prompt_digests,
        digest=digest,
    )


@dataclass(frozen=True)
class _RegistryState:
    config_path: Path
    config_dir: Path
    config: GatewayConfig
    snapshots: dict[str, PolicySnapshot]
    prompt_texts: dict[str, str]


class PolicyRegistry:
    """Immutable policy registry with atomic reload and fail-closed validation."""

    def __init__(self, config_path: str | Path, *, active_policy_override: str | None = None) -> None:
        self._path = Path(config_path)
        self._override = active_policy_override
        self._lock = threading.RLock()
        self._state = self._load(self._path, active_policy_override)

    @property
    def config_path(self) -> Path:
        return self._path

    def _load(self, path: Path, active_override: str | None) -> _RegistryState:
        resolved = path.resolve()
        config_dir = resolved.parent
        loaded = _strict_yaml_load(resolved)
        try:
            config = GatewayConfig.model_validate(loaded)
        except Exception as exc:
            raise ConfigError(f"Invalid gateway configuration {resolved}: {exc}") from exc

        prompts: dict[str, str] = {}
        prompt_digests: dict[str, str] = {}
        for task, relative in config.prompts.items():
            prompt_path = (config_dir / relative).resolve()
            try:
                text = prompt_path.read_text(encoding="utf-8")
            except OSError as exc:
                raise ConfigError(f"Cannot read prompt for {task!r} at {prompt_path}: {exc}") from exc
            if not text.strip():
                raise ConfigError(f"Prompt for task {task!r} is empty")
            if len(text.encode("utf-8")) > 64 * 1024:
                raise ConfigError(f"Prompt for task {task!r} exceeds 64 KiB")
            prompts[task] = text
            prompt_digests[task] = sha256_text(text)

        snapshots: dict[str, PolicySnapshot] = {}
        for policy_id, policy in config.policies.items():
            task_prompt_digests = {task: prompt_digests[task] for task in policy.tasks}
            task_prompts = {task: prompts[task] for task in policy.tasks}
            snapshots[policy_id] = build_snapshot(policy, config, task_prompt_digests, task_prompts)

        if active_override is not None and active_override not in snapshots:
            raise ConfigError(f"active policy override {active_override!r} is not defined")
        return _RegistryState(
            config_path=resolved,
            config_dir=config_dir,
            config=config,
            snapshots=snapshots,
            prompt_texts=prompts,
        )

    def reload(self) -> PolicySnapshot:
        """Load new configuration atomically; keep the old snapshot on failure."""

        with self._lock:
            try:
                fresh = self._load(self._path, self._override)
            except Exception as exc:
                LOGGER.error("Configuration reload failed; retaining previous snapshot: %s", exc)
                raise ConfigError(str(exc)) from exc
            self._state = fresh
            active = self._active_locked()
            LOGGER.info("Configuration reloaded; active policy %s (%s)", active.id, active.digest[:12])
            return active

    def _active_locked(self) -> PolicySnapshot:
        state = self._state
        active_id = self._override or state.config.active_policy
        return state.snapshots[active_id]

    def active(self) -> PolicySnapshot:
        with self._lock:
            return self._active_locked()

    def snapshot(self, policy_id: str | None = None) -> PolicySnapshot:
        with self._lock:
            if policy_id is None:
                return self._active_locked()
            try:
                return self._state.snapshots[policy_id]
            except KeyError as exc:
                raise ConfigError(f"Unknown policy {policy_id!r}") from exc

    def resolve_model(self, model: str) -> str:
        with self._lock:
            try:
                return self._state.config.resolve_model(model)
            except ValueError as exc:
                raise ConfigError(str(exc)) from exc

    def supports_task(self, task: str) -> bool:
        with self._lock:
            return task in self._state.config.tasks

    def runtime_config(self) -> GatewayRuntimeConfig:
        with self._lock:
            return self._state.config.gateway

    def egress(self) -> EgressConfig:
        with self._lock:
            return self._state.config.egress

    @property
    def config_dir(self) -> Path:
        return self._state.config_dir

    @property
    def config(self) -> GatewayConfig:
        return self._state.config


def load_prompt_for(snapshot: PolicySnapshot, task: str) -> str:
    if task not in snapshot.prompts:
        raise ConfigError(f"snapshot {snapshot.id!r} has no prompt for task {task!r}")
    return snapshot.prompts[task]
