from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from scripts import freeze_acceptance

TEST_SEED = 90_270_101


def _commit(tmp_path: Path, monkeypatch) -> tuple[Path, Path, Path]:
    seed_file = tmp_path / "seed.txt"
    seed_file.write_text(f"{TEST_SEED}\n", encoding="utf-8")
    out = tmp_path / "private-acceptance"
    commitment = tmp_path / "commitment.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "freeze_acceptance",
            "commit",
            "--seed-file",
            str(seed_file),
            "--out",
            str(out),
            "--commitment",
            str(commitment),
            "--operator",
            "pytest",
            "--purpose",
            "test",
            "--primary-digest",
            "a" * 64,
            "--fallback-digest",
            "b" * 64,
        ],
    )
    assert freeze_acceptance.main() == 0
    return seed_file, out / "corpus.json", commitment


def test_commitment_contains_only_hashes_counts_and_no_seed_or_cases(tmp_path: Path, monkeypatch) -> None:
    seed_file, corpus_path, commitment_path = _commit(tmp_path, monkeypatch)
    commitment = json.loads(commitment_path.read_text(encoding="utf-8"))
    corpus = json.loads(corpus_path.read_text(encoding="utf-8"))
    assert commitment["counts"] == corpus["counts"]
    assert commitment["corpus_sha256"]
    assert commitment["seed_commitment"]
    assert "seed" not in commitment
    assert "cases" not in commitment
    text = commitment_path.read_text(encoding="utf-8")
    assert not re.search(r"c-[0-9a-f]{12}", text)
    assert str(TEST_SEED) not in text
    # The private corpus is complete but must stay outside the repository.
    assert len(corpus["case_order"]) == 144
    assert commitment_path.parent == tmp_path
    assert seed_file.is_file()
    assert freeze_acceptance._verify(commitment_path, corpus_path, seed_file, allow_dirty=True) == 0


def test_verify_detects_tampered_corpus(tmp_path: Path, monkeypatch) -> None:
    seed_file, corpus_path, commitment_path = _commit(tmp_path, monkeypatch)
    corpus = json.loads(corpus_path.read_text(encoding="utf-8"))
    corpus["sources"][corpus["case_order"][0]]["text"] += "\nL99 Extra line."
    corpus_path.write_text(json.dumps(corpus), encoding="utf-8")
    assert freeze_acceptance._verify(commitment_path, corpus_path, seed_file, allow_dirty=True) == 1
    assert freeze_acceptance._verify(commitment_path, corpus_path, None, allow_dirty=True) == 1
