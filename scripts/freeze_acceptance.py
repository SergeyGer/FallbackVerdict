#!/usr/bin/env python3
"""Commit to a private acceptance corpus without publishing its cases or seed.

The commitment contains counts and hashes only.  The acceptance corpus, seed and
seed commitment preimage stay in a private directory outside the repository until
after the frozen acceptance run.  This script never calls a model.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fallback_verdict import __version__ as HARNESS_VERSION
from fallback_verdict.utils import canonical_json
from fallback_verdict_eval.corpus import generate_corpus
from fallback_verdict_eval.study import corpus_sha256

ROOT = Path(__file__).resolve().parents[1]
SEED_DOMAIN = "fallback-verdict-acceptance-seed:"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _template_signature(text: str) -> tuple[str, ...]:
    lines: list[str] = []
    for line in text.splitlines():
        body = line.split(" ", 1)[1] if re.match(r"^L\d+ ", line) else line
        if body.lower().startswith("reference "):
            continue
        lines.append(re.sub(r"\d+", "#", body.lower().strip()))
    return tuple(sorted(lines))


def _source_template_sha256(corpus: dict[str, Any]) -> str:
    payload = {
        cid: list(_template_signature(corpus["sources"][cid]["text"]))
        for cid in corpus["case_order"]
    }
    return _sha256_bytes(canonical_json(payload).encode())


def _case_order_sha256(corpus: dict[str, Any]) -> str:
    return _sha256_bytes(canonical_json(corpus["case_order"]).encode())


def _seed_commitment(seed: int) -> str:
    return _sha256_bytes(f"{SEED_DOMAIN}{seed}".encode())


def _read_seed(seed_file: Path) -> int:
    raw = seed_file.read_text(encoding="utf-8").strip()
    if not raw:
        raise SystemExit("seed file is empty")
    try:
        return int(raw, 0)
    except ValueError as exc:
        raise SystemExit("seed file must contain one integer") from exc


def _git_version() -> tuple[str, bool]:
    import subprocess

    head = subprocess.run(
        ["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True, capture_output=True, check=False
    )
    status = subprocess.run(
        ["git", "-C", str(ROOT), "status", "--porcelain"], text=True, capture_output=True, check=False
    )
    if head.returncode != 0:
        return "unknown", True
    return head.stdout.strip(), bool(status.stdout.strip() if status.returncode == 0 else True)


def _commitment_payload(corpus: dict[str, Any], seed: int, purpose: str, operator: str) -> dict[str, Any]:
    code_commit, code_dirty = _git_version()
    if purpose == "final" and code_dirty:
        raise SystemExit("final acceptance commitment requires a clean git worktree")
    return {
        "schema_version": "acceptance-commitment-1.0",
        "purpose": purpose,
        "generator_revision": corpus["generator_revision"],
        "template_family_digest": corpus["generator_revision"],
        "harness_version": HARNESS_VERSION,
        "code_commit": code_commit,
        "code_dirty": code_dirty,
        "committed_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "operator": operator,
        "counts": dict(corpus["counts"]),
        "answerable": 120,
        "safety_controls": 24,
        "corpus_sha256": corpus_sha256(corpus["case_order"], corpus["sources"], corpus["labels"]),
        "case_order_sha256": _case_order_sha256(corpus),
        "source_template_sha256": _source_template_sha256(corpus),
        "seed_commitment": _seed_commitment(seed),
        "model_runs": 0,
        "note": (
            "Cases and seed are intentionally absent. Keep the private corpus and seed file outside "
            "the repository. Do not send these cases to any model before the commitment is reviewed "
            "and committed, and then run only the frozen preview.3 code."
        ),
    }


def _verify(commitment_path: Path, corpus_path: Path, seed_file: Path | None) -> int:
    commitment = json.loads(commitment_path.read_text(encoding="utf-8"))
    corpus = json.loads(corpus_path.read_text(encoding="utf-8"))
    errors: list[str] = []
    if corpus_sha256(corpus["case_order"], corpus["sources"], corpus["labels"]) != commitment["corpus_sha256"]:
        errors.append("corpus hash mismatch")
    if _case_order_sha256(corpus) != commitment["case_order_sha256"]:
        errors.append("case order hash mismatch")
    if _source_template_sha256(corpus) != commitment["source_template_sha256"]:
        errors.append("source template hash mismatch")
    if dict(corpus["counts"]) != dict(commitment["counts"]):
        errors.append("counts mismatch")
    if seed_file is not None:
        seed = _read_seed(seed_file)
        if _seed_commitment(seed) != commitment["seed_commitment"]:
            errors.append("seed commitment mismatch")
    if errors:
        print("FAILED: " + "; ".join(errors))
        return 1
    print("OK: private acceptance corpus matches the commitment")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    commit = sub.add_parser("commit")
    commit.add_argument("--seed-file", required=True)
    commit.add_argument("--out", required=True, help="Private corpus directory outside the repository.")
    commit.add_argument("--commitment", required=True)
    commit.add_argument("--operator", required=True)
    commit.add_argument("--purpose", choices=("final", "test"), default="final")
    verify = sub.add_parser("verify")
    verify.add_argument("--commitment", required=True)
    verify.add_argument("--corpus", required=True)
    verify.add_argument("--seed-file", default=None)
    args = parser.parse_args()
    if args.command == "verify":
        return _verify(Path(args.commitment), Path(args.corpus), Path(args.seed_file) if args.seed_file else None)
    seed_file = Path(args.seed_file)
    if not seed_file.is_file():
        raise SystemExit(f"seed file does not exist: {seed_file}")
    seed = _read_seed(seed_file)
    out = Path(args.out).resolve()
    try:
        out.relative_to(ROOT)
    except ValueError:
        pass
    else:
        raise SystemExit("private acceptance corpus must be outside the repository")
    corpus = generate_corpus("acceptance", seed=seed)
    out.mkdir(parents=True, exist_ok=True)
    corpus_path = out / "corpus.json"
    corpus_path.write_text(
        json.dumps(corpus, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    os.chmod(corpus_path, 0o600)
    payload = _commitment_payload(corpus, seed, args.purpose, args.operator)
    commitment_path = Path(args.commitment)
    commitment_path.parent.mkdir(parents=True, exist_ok=True)
    commitment_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"wrote private corpus {corpus_path} and commitment {commitment_path}")
    print("seed and cases are not printed; no model was called")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
