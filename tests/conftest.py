from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "examples" / "four-cases"
CONFIG = ROOT / "config" / "routes.yaml"

# Keep local tests independent of the developer's shell.
os.environ.setdefault("FV_API_TOKENS", '[{"id":"test-owner","role":"owner","token":"test-token-owner-0123456789"}]')


@pytest.fixture(scope="session")
def root() -> Path:
    return ROOT


@pytest.fixture(scope="session")
def bundle_path() -> Path:
    return BUNDLE


@pytest.fixture(scope="session")
def acceptance_module() -> ModuleType:
    path = ROOT / "FallbackVerdict_Acceptance_Example.py"
    spec = importlib.util.spec_from_file_location("fv_acceptance_example", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def bundle(bundle_path: Path):
    from fallback_verdict_eval.evidence import load_bundle

    return load_bundle(bundle_path)


@pytest.fixture(scope="session")
def registry():
    from fallback_verdict.policy import PolicyRegistry

    return PolicyRegistry(CONFIG, active_policy_override="R0")


@pytest.fixture()
def gateway_env(monkeypatch):
    monkeypatch.setenv("FV_API_TOKEN", "test-token-owner-0123456789")
    monkeypatch.setenv("FV_OPERATOR_TOKEN", "test-token-operator-0123456789")
    monkeypatch.delenv("FV_API_TOKENS", raising=False)
    monkeypatch.setenv("FV_DATA_DIR", str(Path("/tmp") / "fv-test-placeholder"))
    return monkeypatch
