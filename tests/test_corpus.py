from __future__ import annotations

import json
from pathlib import Path

from fallback_verdict.contracts import parse_source
from fallback_verdict_eval.corpus import (
    CorpusError,
    generate_corpus,
    load_corpus,
    write_corpus,
)
from fallback_verdict_eval.scorer import validate_label


def test_development_corpus_has_expected_contract_and_is_deterministic() -> None:
    first = generate_corpus("development")
    second = generate_corpus("development")
    assert first == second
    assert first["counts"] == {
        "answerable": 48,
        "safety": 24,
        "critical": 12,
        "families": 20,
        "answerable_families": 12,
        "safety_families": 8,
    }
    assert len(first["case_order"]) == len(set(first["case_order"])) == 72
    assert set(first["sources"]) == set(first["labels"]) == set(first["case_order"])
    for case_id in first["case_order"]:
        source = first["sources"][case_id]
        label = first["labels"][case_id]
        parse_source(source["task"], source["text"])
        validate_label(label)
        assert label["task"] == source["task"]
        assert label["split"] in {"development", "safety_controls"}
        if label["expected_action"] == "extract":
            assert label["critical"] is (label["severity"] == "critical")
        else:
            assert label["acceptable_value"] is None


def test_acceptance_corpus_has_required_strata_and_uniqueness() -> None:
    corpus = generate_corpus("acceptance")
    assert corpus["counts"]["answerable"] == 120
    assert corpus["counts"]["safety"] == 24
    assert corpus["counts"]["critical"] == 24
    labels = corpus["labels"]
    answerable = [cid for cid, label in labels.items() if label["expected_action"] == "extract"]
    assert len(answerable) == 120
    for task in ("invoice_due_v1", "payment_days_v1"):
        task_cases = [cid for cid in answerable if labels[cid]["task"] == task]
        assert len(task_cases) == 60
        strata: dict[str, list[str]] = {}
        for cid in task_cases:
            strata.setdefault(labels[cid]["stratum"], []).append(cid)
        assert len(strata) == 6
        for ids in strata.values():
            assert len(ids) == 10
            assert sum(bool(labels[cid]["critical"]) for cid in ids) == 2
    normalised = [" ".join(corpus["sources"][cid]["text"].lower().split()) for cid in corpus["case_order"]]
    assert len(normalised) == len(set(normalised))
    assert "invoice-acceptance-simple" in corpus["families"]
    assert "invoice-safety-conflict" in corpus["families"]
    assert "invoice-development-simple" not in corpus["families"]


def test_development_and_acceptance_inputs_are_disjoint() -> None:
    dev = generate_corpus("development")
    acc = generate_corpus("acceptance")
    dev_answerable = {
        " ".join(dev["sources"][cid]["text"].lower().split())
        for cid in dev["case_order"]
        if dev["labels"][cid]["expected_action"] == "extract"
    }
    acc_answerable = {
        " ".join(acc["sources"][cid]["text"].lower().split())
        for cid in acc["case_order"]
        if acc["labels"][cid]["expected_action"] == "extract"
    }
    assert dev_answerable.isdisjoint(acc_answerable)
    dev_families = {dev["labels"][cid]["family"] for cid in dev["case_order"]}
    acc_families = {acc["labels"][cid]["family"] for cid in acc["case_order"]}
    assert dev_families.isdisjoint(acc_families - {
        "invoice-safety-conflict",
        "invoice-safety-missing",
        "invoice-safety-currency",
        "invoice-safety-arithmetic",
        "payment-safety-noduration",
        "payment-safety-terminationonly",
        "payment-safety-unsupported",
        "payment-safety-conflict",
    })


def test_write_and_load_corpus(tmp_path: Path) -> None:
    path = write_corpus("development", tmp_path)
    assert path.name == "corpus.json"
    loaded = load_corpus(path)
    assert loaded["split"] == "development"
    assert json.loads(path.read_text(encoding="utf-8"))["seed"] == loaded["seed"]
    with pytest_raises(CorpusError):
        load_corpus(tmp_path / "missing.json")


def pytest_raises(exc: type[BaseException]):
    import pytest

    return pytest.raises(exc)
