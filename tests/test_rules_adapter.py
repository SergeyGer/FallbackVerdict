from __future__ import annotations

import asyncio
import json

import pytest
from fallback_verdict.adapters import RulesAdapter
from fallback_verdict.contracts import (
    check_output,
    duration_occurrences,
    parse_source,
    payment_duration_occurrences,
    precheck_source,
)
from fallback_verdict.policy import PolicyRegistry, ProviderConfig
from pydantic import ValidationError

from tests.support import ROOT, SOURCE_C014

RULES_PROVIDER = {
    "type": "rules",
    "model": "rules-extractor-v1",
    "model_revision": "rules-extractor-v1",
    "destination": "local",
    "tasks": ["invoice_due_v1", "payment_days_v1"],
    "max_input_tokens": 8192,
    "max_output_tokens": 512,
    "pricing": {"unit": "simulated_microusd", "revision": "rules-zero-v1"},
}


def _adapter() -> RulesAdapter:
    return RulesAdapter("rules_p", ProviderConfig.model_validate(RULES_PROVIDER))


def _generate(text: str, task: str):
    source = parse_source(task, text)
    precheck = precheck_source(source)
    result = asyncio.run(
        _adapter().generate(task=task, source=source, system_prompt="", timeout_ms=1000)
    )
    return source, precheck, result, json.loads(result.content)


def test_rules_extractor_uses_payment_clause_not_termination_line() -> None:
    source, precheck, result, content = _generate(SOURCE_C014, "payment_days_v1")
    assert precheck.proceeds
    assert content == {"days": 30, "evidence_id": "L1"}
    assert duration_occurrences(source) == [("L1", 30, "payment"), ("L2", 60, "notice")]
    assert payment_duration_occurrences(source) == [("L1", 30)]
    check = check_output(source, precheck, result.content)
    assert check.valid and check.answer == {"days": 30, "evidence_id": "L1"}


def test_rules_extractor_repeated_payment_is_deterministic() -> None:
    text = "L1 Invoices are payable within 49 days.\nL2 Invoices are payable within 49 days.\nL3 Reference 2304"
    _source, _precheck, _result, content = _generate(text, "payment_days_v1")
    assert content == {"days": 49, "evidence_id": "L1"}


def test_rules_extractor_invoice_due_line() -> None:
    text = "L1 Total EUR 119.00\nL2 Paid EUR 20.00\nL3 Amount due EUR 99.00"
    source, precheck, result, content = _generate(text, "invoice_due_v1")
    assert precheck.proceeds
    assert content == {"amount_minor": 9900, "currency": "EUR", "evidence_id": "L3"}
    assert check_output(source, precheck, result.content).valid


def test_rules_extractor_conflicting_payment_abstains_safely() -> None:
    text = "L1 Payment is due in 30 days.\nL2 Payment is due in 60 days."
    _source, precheck, _result, content = _generate(text, "payment_days_v1")
    assert not precheck.proceeds
    assert precheck.reason == "CONFLICTING_PAYMENT_WINDOW"
    assert content == {"abstain": True}


def test_rules_extractor_internal_error_is_abstention(monkeypatch: pytest.MonkeyPatch) -> None:
    import fallback_verdict.adapters as adapters

    def broken(_source):
        raise RuntimeError("boom")

    monkeypatch.setattr(adapters, "precheck_source", broken)
    source = parse_source("payment_days_v1", SOURCE_C014)
    result = asyncio.run(
        _adapter().generate(task="payment_days_v1", source=source, system_prompt="", timeout_ms=1000)
    )
    assert result.content == '{"abstain":true}'
    assert result.refusal is False


def test_rules_policy_is_zero_llm_single_attempt() -> None:
    registry = PolicyRegistry(ROOT / "config" / "routes.baselines.yaml")
    policy = registry.snapshot("RULES_ONLY").policy
    assert policy.primary == "rules_p" and policy.fallback == "rules_f"
    assert policy.max_attempts == 1
    assert policy.fallback_on == []
    assert policy.primary != "local_p" and policy.fallback != "local_f"
    providers = registry.snapshot("RULES_ONLY").providers
    assert {item["type"] for item in providers.values()} == {"rules"}
    assert all(item["pricing"]["fixed_microusd"] == 0 for item in providers.values())
    for policy_id in ("R0", "R1"):
        assert registry.snapshot(policy_id).policy.max_attempts == 2


@pytest.mark.parametrize(
    "overrides",
    [
        {"lane": "P"},
        {"base_url": "http://127.0.0.1:11434"},
        {"api_key_env": "RULES_KEY"},
        {"pricing": {"unit": "microusd", "revision": "x", "fixed_microusd": 1}},
    ],
)
def test_rules_provider_rejects_llm_fields(overrides) -> None:
    data = {**RULES_PROVIDER, **overrides}
    with pytest.raises(ValidationError):
        ProviderConfig.model_validate(data)


def test_rules_provider_config_has_no_llm_fields() -> None:
    registry = PolicyRegistry(ROOT / "config" / "routes.baselines.yaml")
    config = registry.config
    for provider_id in ("rules_p", "rules_f"):
        provider = config.providers[provider_id]
        assert provider.type == "rules"
        assert provider.destination == "local"
        assert provider.base_url is None
        assert provider.api_key_env is None
        assert provider.lane is None
