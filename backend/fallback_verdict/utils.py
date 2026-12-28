"""Small, dependency-light helpers shared by the gateway and the CLI."""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_ENV_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")


def canonical_json(value: Any) -> str:
    """Serialize a JSON value deterministically.

    Keys are sorted, whitespace is removed, UTF-8 is preserved, and floats are
    rejected so every digest is computed from integer or string units only.
    """

    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def canonical_json_bytes(value: Any) -> bytes:
    return (canonical_json(value) + "\n").encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def short_sha256(digest: str, length: int = 12) -> str:
    return digest[:length]


def utc_day(timestamp: float | None = None) -> str:
    moment = datetime.fromtimestamp(timestamp, tz=UTC) if timestamp is not None else datetime.now(UTC)
    return moment.strftime("%Y-%m-%d")


def utc_midnight_epoch(timestamp: float | None = None) -> float:
    moment = datetime.fromtimestamp(timestamp, tz=UTC) if timestamp is not None else datetime.now(UTC)
    midnight = moment.replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight.timestamp() + 86400


def project_root(start: Path | None = None) -> Path:
    """Return the repository root when running from a source checkout."""

    if start is not None:
        return start.resolve()
    env_root = os.environ.get("FV_PROJECT_ROOT")
    if env_root:
        return Path(env_root).resolve()
    candidate = Path.cwd().resolve()
    for parent in (candidate, *candidate.parents):
        if (parent / "config").is_dir() and (parent / "pyproject.toml").is_file():
            return parent
    return candidate


def expand_env(value: str, *, source: str = "config") -> str:
    """Expand ${NAME} and ${NAME:-default} placeholders in configuration strings."""

    def replace(match: re.Match[str]) -> str:
        name, default = match.group(1), match.group(2)
        if name in os.environ:
            return os.environ[name]
        if default is not None:
            return default
        raise ValueError(f"{source}: environment variable {name!r} is not set")

    return _ENV_PATTERN.sub(replace, value)


def expand_env_recursive(value: Any, *, source: str = "config") -> Any:
    if isinstance(value, str):
        return expand_env(value, source=source)
    if isinstance(value, list):
        return [expand_env_recursive(item, source=source) for item in value]
    if isinstance(value, dict):
        return {key: expand_env_recursive(item, source=source) for key, item in value.items()}
    return value


def is_safe_ascii_header(value: str, *, minimum: int = 16, maximum: int = 96) -> bool:
    return minimum <= len(value) <= maximum and all(0x20 <= ord(ch) <= 0x7E for ch in value)
