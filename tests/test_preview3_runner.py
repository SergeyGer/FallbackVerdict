from __future__ import annotations

import argparse
from pathlib import Path

import pytest
from fallback_verdict.contracts import parse_source, precheck_source
from fallback_verdict.policy import PolicyRegistry
from fallback_verdict_eval.corpus import generate_corpus

from scripts import run_cpu_study as runner

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "routes.ollama.yaml"
PRIMARY = "qwen2.5:1.5b-instruct"
FALLBACK = "qwen2.5:3b-instruct-q4_K_M"


def _args(tmp_path: Path, **overrides) -> argparse.Namespace:
    values = {
        "root": str(ROOT),
        "config": "config/routes.ollama.yaml",
        "split": "development",
        "out": str(tmp_path / "out"),
        "work_dir": str(tmp_path / "run"),
        "primary_model": PRIMARY,
        "fallback_model": FALLBACK,
        "ollama_pid": None,
        "port_base": 18090,
        "seed": None,
        "commitment": None,
        "corpus": None,
        "seed_file": None,
        "review": None,
        "run_id": "conditions-test",
        "resume": False,
        "limit": None,
        "live_case_ids": None,
        "include_safety": True,
        "promotion_evidence": False,
        "fresh": False,
    }
    values.update(overrides)
    return argparse.Namespace(**values)


def _digest(registry: PolicyRegistry, *, config_sha: str, corpus_seed: int, selection: dict | None = None, model: str = "m") -> str:
    corpus = generate_corpus("development", seed=corpus_seed)
    return runner._conditions_digest(
        registry=registry,
        config_path=CONFIG,
        config_sha256=config_sha,
        corpus=corpus,
        corpus_digest=runner.corpus_sha256(corpus["case_order"], corpus["sources"], corpus["labels"]),
        code_commit="commit",
        code_dirty=False,
        model_digests={"P": model, "F": model},
        primary_revision=model,
        fallback_revision=model,
        selection=selection or {},
    )


def test_conditions_digest_changes_with_models_prompts_data_code_and_selection(monkeypatch) -> None:
    monkeypatch.setenv("FV_PRIMARY_MODEL", PRIMARY)
    monkeypatch.setenv("FV_PRIMARY_MODEL_REVISION", "sha256:p")
    monkeypatch.setenv("FV_FALLBACK_MODEL", FALLBACK)
    monkeypatch.setenv("FV_FALLBACK_MODEL_REVISION", "sha256:f")
    registry = PolicyRegistry(CONFIG)
    base = _digest(registry, config_sha="a" * 64, corpus_seed=123)
    assert base != _digest(registry, config_sha="a" * 64, corpus_seed=123, model="different")
    assert base != _digest(registry, config_sha="a" * 64, corpus_seed=124)
    assert base != _digest(registry, config_sha="a" * 64, corpus_seed=123, selection={"limit": 10})
    assert base != _digest(registry, config_sha="b" * 64, corpus_seed=123)


def test_gateway_env_uses_selected_config_and_actual_revisions(tmp_path: Path) -> None:
    env = runner._gateway_env(
        policy_id="R0",
        port=19001,
        data_dir=tmp_path / "data",
        primary=PRIMARY,
        fallback=FALLBACK,
        config_path=CONFIG,
        primary_revision="sha256:" + "1" * 16,
        fallback_revision="sha256:" + "2" * 16,
    )
    assert env["FV_CONFIG_FILE"] == str(CONFIG)
    assert env["FV_ACTIVE_POLICY"] == "R0"
    assert env["FV_PRIMARY_MODEL_REVISION"] == "sha256:" + "1" * 16
    assert env["FV_FALLBACK_MODEL_REVISION"] == "sha256:" + "2" * 16
    assert env["FV_PRIMARY_MODEL"] == PRIMARY
    assert env["FV_FALLBACK_MODEL"] == FALLBACK


def test_warmup_examples_are_not_in_the_measured_corpus() -> None:
    corpus = generate_corpus("development")
    measured = {source["text"] for source in corpus["sources"].values()}
    for task, text in runner.WARMUP_EXAMPLES:
        assert text not in measured
        source = parse_source(task, text)
        assert precheck_source(source).proceeds


def test_trace_matches_policy_provider_model_and_prompt() -> None:
    expected = {
        "digest": "policy-digest",
        "providers": {
            "local_p": {"model": PRIMARY, "model_revision": "sha256:p"},
            "local_f": {"model": FALLBACK, "model_revision": "sha256:f"},
        },
        "prompt_digests": {"payment_days_v1": "prompt-digest"},
    }
    trace = {
        "policy_digest": "policy-digest",
        "attempts": [
            {
                "provider": "local_p",
                "model": PRIMARY,
                "model_revision": "sha256:p",
                "prompt_digest": "prompt-digest",
            }
        ],
    }
    assert runner._trace_matches(trace, expected, "payment_days_v1") is True
    assert runner._trace_matches({**trace, "policy_digest": "other"}, expected, "payment_days_v1") is False
    assert runner._trace_matches(trace, expected, "invoice_due_v1") is False
    bad = {**trace, "attempts": [{**trace["attempts"][0], "prompt_digest": "other"}]}
    assert runner._trace_matches(bad, expected, "payment_days_v1") is False


def test_run_refuses_to_reuse_a_nonempty_work_directory(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        runner,
        "_ollama_model_digests",
        lambda base_url, *models: {model: "sha256:" + "a" * 64 for model in models},
    )
    monkeypatch.setattr(runner, "_set_model_env", lambda *args, **kwargs: None)
    work_dir = tmp_path / "run"
    work_dir.mkdir()
    (work_dir / "stale.json").write_text("{}\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="not empty"):
        runner._run(_args(tmp_path, work_dir=str(work_dir)))


def test_resume_refuses_changed_conditions(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        runner,
        "_ollama_model_digests",
        lambda base_url, *models: {model: "sha256:" + "a" * 64 for model in models},
    )
    monkeypatch.setattr(runner, "_set_model_env", lambda *args, **kwargs: None)
    work_dir = tmp_path / "run"
    work_dir.mkdir()
    (work_dir / "run.json").write_text(
        '{"run_id": "conditions-test", "conditions_digest": "stale"}\n', encoding="utf-8"
    )
    with pytest.raises(SystemExit, match="conditions changed"):
        runner._run(_args(tmp_path, work_dir=str(work_dir), resume=True))


def test_acceptance_run_requires_preflight_artifacts(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="requires --commitment"):
        runner._run(
            _args(
                tmp_path,
                split="acceptance",
                promotion_evidence=True,
            )
        )


def test_acceptance_run_rejects_development_only_flags(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="--limit is not allowed"):
        runner._run(
            _args(
                tmp_path,
                split="acceptance",
                promotion_evidence=True,
                limit=1,
                commitment="c.json",
                corpus="corpus.json",
                seed_file="seed.txt",
                review="review.json",
            )
        )
