from __future__ import annotations

import pytest
from fallback_verdict.api import create_app
from fallback_verdict.settings import AuthRegistry, Settings, TokenSpec, caller_id_for_token


def test_env_token_convenience_variables(monkeypatch) -> None:
    monkeypatch.setenv("FV_API_TOKEN", "owner-token-0123456789")
    monkeypatch.setenv("FV_OPERATOR_TOKEN", "operator-token-0123456789")
    monkeypatch.delenv("FV_API_TOKENS", raising=False)
    settings = Settings(_env_file=None)
    specs = settings.token_specs()
    assert {(spec.id, spec.role) for spec in specs} == {("owner", "owner"), ("operator", "operator")}
    auth = AuthRegistry(specs)
    owner = auth.authenticate("bearer owner-token-0123456789")
    operator = auth.authenticate("Bearer operator-token-0123456789")
    assert owner is not None and owner.can_infer and not owner.can_read_all_traces
    assert operator is not None and not operator.can_infer and operator.can_read_all_traces
    assert auth.authenticate(None) is None
    assert auth.authenticate("Basic abc") is None
    assert auth.authenticate("Bearer wrong") is None
    assert owner.caller_id == caller_id_for_token("owner-token-0123456789")
    assert "owner-token-0123456789" not in repr(owner)


def test_env_json_token_list_with_task_scopes(monkeypatch) -> None:
    monkeypatch.setenv(
        "FV_API_TOKENS",
        '[{"id":"invoice-reader","role":"owner","token":"invoice-reader-token-0123456789","tasks":["invoice_due_v1"]}]',
    )
    monkeypatch.delenv("FV_API_TOKEN", raising=False)
    monkeypatch.delenv("FV_OPERATOR_TOKEN", raising=False)
    settings = Settings(_env_file=None)
    caller = settings.auth_registry().authenticate("Bearer invoice-reader-token-0123456789")
    assert caller is not None
    assert caller.may_use_task("invoice_due_v1")
    assert not caller.may_use_task("payment_days_v1")


def test_short_tokens_are_rejected() -> None:
    with pytest.raises(ValueError):
        TokenSpec(id="x", role="owner", token="short")


def test_duplicate_token_ids_and_values_are_rejected() -> None:
    first = TokenSpec(id="a", role="owner", token="token-one-0123456789")
    duplicate_id = TokenSpec(id="a", role="owner", token="token-two-0123456789")
    duplicate_value = TokenSpec(id="b", role="owner", token="token-one-0123456789")
    with pytest.raises(ValueError):
        AuthRegistry([first, duplicate_id])
    with pytest.raises(ValueError):
        AuthRegistry([first, duplicate_value])


def test_create_app_requires_at_least_one_token(tmp_path) -> None:
    settings = Settings(
        config_file="config/routes.yaml",
        data_dir=tmp_path,
        api_tokens=[],
        api_token=None,
        operator_token=None,
        _env_file=None,
    )
    with pytest.raises(RuntimeError, match="No API tokens configured"):
        create_app(settings, start_worker=False)


def test_invalid_log_level_is_rejected() -> None:
    with pytest.raises(ValueError):
        Settings(log_level="verbose", _env_file=None)
