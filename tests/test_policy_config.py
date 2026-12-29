from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml
from fallback_verdict.contracts import TASKS
from fallback_verdict.policy import ConfigError, PolicyRegistry

ROOT = Path(__file__).resolve().parents[1]


def _copy_config(tmp_path: Path) -> Path:
    target = tmp_path / "config"
    shutil.copytree(ROOT / "config", target)
    return target / "routes.yaml"


def test_reference_policies_differ_only_in_the_soft_trigger(registry: PolicyRegistry) -> None:
    r0 = registry.snapshot("R0").policy.model_dump(mode="json")
    r1 = registry.snapshot("R1").policy.model_dump(mode="json")
    changed = {key for key in r0 if r0[key] != r1[key]}
    assert changed == {"id", "escalate_on_multiple_durations"}
    assert r0["escalate_on_multiple_durations"] is False
    assert r1["escalate_on_multiple_durations"] is True
    assert set(r0["tasks"]) == set(TASKS)


def test_ollama_profile_keeps_the_same_policies_but_uses_study_prompts(registry: PolicyRegistry) -> None:
    ollama = PolicyRegistry(ROOT / "config" / "routes.ollama.yaml")
    for policy_id in ("R0", "R1"):
        assert registry.snapshot(policy_id).policy == ollama.snapshot(policy_id).policy
    # The default active prompts stay the protected preview.2 v1 set until the
    # final acceptance promotes the v2 study profile.  The Ollama study profile
    # uses the frozen v2 prompts.
    assert ollama.snapshot("R0").prompt_digests != registry.snapshot("R0").prompt_digests
    assert ollama.snapshot("R0").prompt_digests["invoice_due_v1"] == "bc194a42f0c744c2b83622ec7f191a98412aa0eff066cba16636f5089f4f8dde"
    assert registry.snapshot("R0").prompt_digests["invoice_due_v1"] != "bc194a42f0c744c2b83622ec7f191a98412aa0eff066cba16636f5089f4f8dde"


def test_bundle_policy_snapshots_match_the_reference_config(registry: PolicyRegistry, bundle) -> None:
    for policy_id in ("R0", "R1"):
        assert bundle.policy_snapshots[policy_id].digest == registry.snapshot(policy_id).digest


def test_model_aliases_resolve_canonical_and_short_names(registry: PolicyRegistry) -> None:
    assert registry.resolve_model("invoice_due_v1") == "invoice_due_v1"
    assert registry.resolve_model("invoice") == "invoice_due_v1"
    assert registry.resolve_model("payment") == "payment_days_v1"
    with pytest.raises(ConfigError):
        registry.resolve_model("not-a-task")


def test_alias_chains_are_resolved(registry: PolicyRegistry) -> None:
    assert registry.resolve_model("invoice") == "invoice_due_v1"
    # A chain is exercised against a temporary config below.
    assert registry.resolve_model("payment_days") == "payment_days_v1"


def test_alias_cycle_is_rejected(tmp_path: Path) -> None:
    path = _copy_config(tmp_path)
    text = path.read_text(encoding="utf-8")
    text = text.replace(
        "  payment_days: payment_days_v1\n",
        "  payment_days: payment_days_v1\n  loop_a: loop_b\n  loop_b: loop_a\n",
    )
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match="cycle"):
        PolicyRegistry(path)


def test_alias_chain_through_another_alias(tmp_path: Path) -> None:
    path = _copy_config(tmp_path)
    text = path.read_text(encoding="utf-8")
    text = text.replace(
        "  invoice: invoice_due_v1\n",
        "  invoice: invoice_due_v1\n  inv: invoice\n",
    )
    path.write_text(text, encoding="utf-8")
    registry = PolicyRegistry(path)
    assert registry.resolve_model("inv") == "invoice_due_v1"


def test_duplicate_yaml_mapping_is_rejected(tmp_path: Path) -> None:
    import re

    path = _copy_config(tmp_path)
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"^active_policy: .*$", lambda m: f"{m.group(0)}\nactive_policy: R1", text, count=1, flags=re.M)
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match="Duplicate YAML mapping key"):
        PolicyRegistry(path)


def test_unknown_top_level_key_is_rejected(tmp_path: Path) -> None:
    path = _copy_config(tmp_path)
    path.write_text(path.read_text(encoding="utf-8") + "\nunexpected_key: true\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="Invalid gateway configuration"):
        PolicyRegistry(path)


def test_unknown_provider_is_rejected(tmp_path: Path) -> None:
    path = _copy_config(tmp_path)
    text = path.read_text(encoding="utf-8")
    text = text.replace("    primary: local_p\n", "    primary: missing_provider\n", 1)
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match="unknown provider"):
        PolicyRegistry(path)


def test_missing_prompt_file_fails_startup(tmp_path: Path) -> None:
    path = _copy_config(tmp_path)
    (path.parent / "prompts" / "default" / "payment_days_v1.txt").unlink()
    with pytest.raises(ConfigError, match="Cannot read prompt"):
        PolicyRegistry(path)


def test_invalid_policy_budget_is_rejected(tmp_path: Path) -> None:
    path = _copy_config(tmp_path)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["policies"]["R0"]["request_budget_microusd"] = -1
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    with pytest.raises(ConfigError, match="request_budget_microusd"):
        PolicyRegistry(path)


def test_reload_failure_retains_previous_snapshot_and_emits_error(tmp_path: Path, caplog) -> None:
    path = _copy_config(tmp_path)
    registry = PolicyRegistry(path, active_policy_override="R0")
    original = registry.active()
    path.write_text(path.read_text(encoding="utf-8") + "\nunexpected_key: true\n", encoding="utf-8")
    with caplog.at_level("ERROR"):
        with pytest.raises(ConfigError):
            registry.reload()
    assert registry.active().digest == original.digest
    assert any("retaining previous snapshot" in record.message for record in caplog.records)


def test_reload_replaces_snapshot_atomically(tmp_path: Path) -> None:
    path = _copy_config(tmp_path)
    registry = PolicyRegistry(path, active_policy_override="R0")
    original = registry.active().digest
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["policies"]["R0"]["deadline_ms"] = 31000
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    new = registry.reload()
    assert new.id == "R0"
    assert new.digest != original
    assert registry.snapshot("R0").policy.deadline_ms == 31000
