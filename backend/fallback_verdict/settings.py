"""Process settings, bearer-token loading and authentication identities."""

from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from fallback_verdict.contracts import TASKS

_TOKEN_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


class TokenSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64)
    role: Literal["owner", "operator"]
    token: SecretStr
    tasks: list[str] | None = None

    @field_validator("id")
    @classmethod
    def _id(cls, value: str) -> str:
        if not _TOKEN_ID_PATTERN.fullmatch(value):
            raise ValueError("token id must match [A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
        return value

    @field_validator("token")
    @classmethod
    def _token_length(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value()
        if len(raw) < 16 or len(raw) > 512:
            raise ValueError("bearer tokens must be 16 to 512 characters")
        if any(ch.isspace() for ch in raw):
            raise ValueError("bearer tokens must not contain whitespace")
        return value

    @field_validator("tasks")
    @classmethod
    def _tasks(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        if not value:
            raise ValueError("tasks must be omitted or contain at least one task")
        if len(set(value)) != len(value):
            raise ValueError("tasks must not contain duplicates")
        unknown = [task for task in value if task not in TASKS]
        if unknown:
            raise ValueError(f"unknown tasks: {unknown}")
        return value


@dataclass(frozen=True)
class Caller:
    """Authenticated caller identity. The raw bearer token is never retained."""

    caller_id: str
    token_id: str
    role: str
    allowed_tasks: frozenset[str] | None

    @property
    def can_infer(self) -> bool:
        return self.role == "owner"

    @property
    def can_read_all_traces(self) -> bool:
        return self.role == "operator"

    def may_use_task(self, task: str) -> bool:
        return self.can_infer and (self.allowed_tasks is None or task in self.allowed_tasks)


def caller_id_for_token(token: str) -> str:
    """Stable pseudonymous identifier used for trace ownership."""

    return "caller_" + hashlib.sha256(("fallback-verdict-caller:" + token).encode("utf-8")).hexdigest()[:24]


class AuthRegistry:
    def __init__(self, specs: list[TokenSpec]) -> None:
        self._entries: list[tuple[TokenSpec, str, Caller]] = []
        seen_ids: set[str] = set()
        seen_tokens: set[str] = set()
        for spec in specs:
            raw = spec.token.get_secret_value()
            if spec.id in seen_ids:
                raise ValueError(f"duplicate API token id {spec.id!r}")
            if raw in seen_tokens:
                raise ValueError("duplicate API token value configured")
            seen_ids.add(spec.id)
            seen_tokens.add(raw)
            tasks = frozenset(spec.tasks) if spec.tasks is not None else None
            caller = Caller(
                caller_id=caller_id_for_token(raw),
                token_id=spec.id,
                role=spec.role,
                allowed_tasks=tasks,
            )
            self._entries.append((spec, raw, caller))

    def authenticate(self, authorization: str | None) -> Caller | None:
        if not authorization:
            return None
        parts = authorization.split(" ", 1)
        if len(parts) != 2 or parts[0].lower() != "bearer":
            return None
        presented = parts[1]
        if not presented or any(ch.isspace() for ch in presented):
            return None
        for _spec, raw, caller in self._entries:
            if hmac.compare_digest(presented, raw):
                return caller
        return None

    def __len__(self) -> int:
        return len(self._entries)


def _normalise_specs(raw: Any) -> Any:
    # Helpful validation message when FV_API_TOKENS is malformed JSON.
    if isinstance(raw, str):
        raise ValueError("FV_API_TOKENS must be a JSON array of token objects")
    return raw


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="FV_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    config_file: Path = Path("config/routes.yaml")
    data_dir: Path = Path("var")
    host: str = "127.0.0.1"
    port: int = Field(default=8080, ge=1, le=65535)
    log_level: str = "INFO"
    active_policy: str | None = None
    worker_enabled: bool = False
    outbox_poll_ms: int = Field(default=1000, ge=100, le=60_000)
    api_token: SecretStr | None = None
    operator_token: SecretStr | None = None
    api_tokens: list[TokenSpec] = Field(default_factory=list)

    @field_validator("api_tokens", mode="before")
    @classmethod
    def _parse_env_tokens(cls, value: Any) -> Any:
        if value in (None, ""):
            return []
        return _normalise_specs(value)

    @field_validator("host")
    @classmethod
    def _host(cls, value: str) -> str:
        if not value or "/" in value or " " in value:
            raise ValueError("host must be a hostname or IP address")
        return value

    @field_validator("log_level")
    @classmethod
    def _log_level(cls, value: str) -> str:
        level = value.upper()
        if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("log_level must be DEBUG, INFO, WARNING, ERROR or CRITICAL")
        return level

    @model_validator(mode="after")
    def _build_tokens(self) -> Settings:
        specs = list(self.api_tokens)
        if self.api_token is not None:
            specs.append(
                TokenSpec(
                    id="owner",
                    role="owner",
                    token=self.api_token,
                )
            )
        if self.operator_token is not None:
            specs.append(
                TokenSpec(
                    id="operator",
                    role="operator",
                    token=self.operator_token,
                )
            )
        # Validate duplicates and minimum length at settings construction time.
        AuthRegistry(specs)
        object.__setattr__(self, "_resolved_tokens", specs)
        return self

    def token_specs(self) -> list[TokenSpec]:
        return list(self._resolved_tokens)

    def auth_registry(self) -> AuthRegistry:
        return AuthRegistry(self.token_specs())

    def resolve_paths(self) -> Settings:
        """Resolve relative paths against the current working directory, keeping config as given."""

        return self
