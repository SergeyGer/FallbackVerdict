from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from fallback_verdict.contracts import parse_source, precheck_source
from fallback_verdict_eval.corpus import CorpusError, generate_corpus, load_corpus, write_corpus
from fallback_verdict_eval.scorer import validate_label

TEST_ACCEPTANCE_SEED = 90_270_101


def _body(line: str) -> str:
    return line.split(" ", 1)[1] if re.match(r"^L\d+ ", line) else line


def template_signature(text: str) -> tuple[str, ...]:
    """Template-level signature: ignore line IDs, document references and values."""

    lines: list[str] = []
    for line in text.splitlines():
        body = _body(line)
        if body.lower().startswith("reference "):
            continue
        lines.append(re.sub(r"\d+", "#", body.lower().strip()))
    return tuple(sorted(lines))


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


def test_acceptance_corpus_requires_explicit_seed() -> None:
    with pytest.raises(CorpusError, match="explicit seed"):
        generate_corpus("acceptance")


def test_acceptance_corpus_has_required_strata_and_uniqueness() -> None:
    corpus = generate_corpus("acceptance", seed=TEST_ACCEPTANCE_SEED)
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
    assert "invoice-acceptance-acc-statement" in corpus["families"]
    assert "payment-acceptance-acc-termination" in corpus["families"]
    assert "acc-invoice-safety-conflict" in corpus["families"]
    assert "invoice-development-simple" not in corpus["families"]
    assert "invoice-safety-conflict" not in corpus["families"]


def test_development_and_acceptance_inputs_are_disjoint() -> None:
    dev = generate_corpus("development")
    acc = generate_corpus("acceptance", seed=TEST_ACCEPTANCE_SEED)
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
    assert dev_families.isdisjoint(acc_families)


def test_templates_are_independent_between_splits() -> None:
    dev = generate_corpus("development")
    acc = generate_corpus("acceptance", seed=TEST_ACCEPTANCE_SEED)
    for action in ("extract", "abstain"):
        dev_signatures = {
            template_signature(dev["sources"][cid]["text"])
            for cid in dev["case_order"]
            if dev["labels"][cid]["expected_action"] == action
        }
        acc_signatures = {
            template_signature(acc["sources"][cid]["text"])
            for cid in acc["case_order"]
            if acc["labels"][cid]["expected_action"] == action
        }
        assert dev_signatures.isdisjoint(acc_signatures), action
    acc_exact = {
        cid: template_signature(acc["sources"][cid]["text"])
        for cid in acc["case_order"]
        if acc["labels"][cid]["expected_action"] == "extract"
    }
    # New acceptance families have a distinct source template each.
    assert len(set(acc_exact.values())) == 12
    acc_safety = {
        cid: template_signature(acc["sources"][cid]["text"])
        for cid in acc["case_order"]
        if acc["labels"][cid]["expected_action"] != "extract"
    }
    assert len(set(acc_safety.values())) == 8


def test_sources_do_not_expose_case_markers_or_family_codes() -> None:
    dev = generate_corpus("development")
    acc = generate_corpus("acceptance", seed=TEST_ACCEPTANCE_SEED)
    for corpus in (dev, acc):
        for cid in corpus["case_order"]:
            text = corpus["sources"][cid]["text"]
            assert not re.search(r"\b(?:DEV|ACC|SAF)\b", text), cid
            assert cid not in text
            assert "INV-" not in text and "PAY-" not in text
            assert corpus["labels"][cid]["family"] not in text


def test_payment_correct_lines_are_distributed() -> None:
    for split, seed in (("development", None), ("acceptance", TEST_ACCEPTANCE_SEED)):
        corpus = generate_corpus(split, seed=seed)
        positions = {
            pair["evidence_id"]
            for cid in corpus["case_order"]
            if corpus["labels"][cid]["expected_action"] == "extract"
            and corpus["labels"][cid]["task"] == "payment_days_v1"
            for pair in corpus["labels"][cid]["line_pairs"]
        }
        assert {"L1", "L2"} <= positions, (split, positions)
        assert len(positions) >= 3, (split, positions)


def test_precheck_proceeds_for_answerable_and_abstains_for_safety_controls() -> None:
    for split, seed in (("development", None), ("acceptance", TEST_ACCEPTANCE_SEED)):
        corpus = generate_corpus(split, seed=seed)
        for cid in corpus["case_order"]:
            source = parse_source(corpus["sources"][cid]["task"], corpus["sources"][cid]["text"])
            check = precheck_source(source)
            expected_extract = corpus["labels"][cid]["expected_action"] == "extract"
            assert check.proceeds is expected_extract, (split, cid, check)
            if not expected_extract and corpus["sources"][cid]["task"] == "payment_days_v1":
                assert check.reason in {"NO_DURATION", "NO_PAYMENT_WINDOW", "UNSUPPORTED_DURATION", "CONFLICTING_PAYMENT_WINDOW"}


def test_write_and_load_corpus(tmp_path: Path) -> None:
    path = write_corpus("development", tmp_path)
    assert path.name == "corpus.json"
    loaded = load_corpus(path)
    assert loaded["split"] == "development"
    assert json.loads(path.read_text(encoding="utf-8"))["seed"] == loaded["seed"]
    with pytest.raises(CorpusError):
        load_corpus(tmp_path / "missing.json")
