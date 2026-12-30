#!/usr/bin/env python3
"""Commit to a private acceptance corpus and verify an acceptance preflight.

The commitment contains only hashes, counts, environment and policy metadata.
The seed, corpus, labels and review artifacts stay outside the repository.  This
script never calls a model; ``ollama_model_digests`` reads /api/tags metadata
only.  A final acceptance run must pass the same commitment checks in
``run_cpu_study.py`` before its first model call.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from fallback_verdict.policy import PolicyRegistry
from fallback_verdict_eval.acceptance import (
    build_commitment,
    expected_bootstrap,
    expected_thresholds,
    ollama_model_digests,
    sha256_file,
    validate_commitment_static,
    validate_review_record,
)
from fallback_verdict_eval.corpus import generate_corpus

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = "config/routes.ollama.yaml"
DEFAULT_PRIMARY_MODEL = "qwen2.5:1.5b-instruct"
DEFAULT_FALLBACK_MODEL = "qwen2.5:3b-instruct-q4_K_M"


def _read_seed(seed_file: Path) -> int:
    raw = seed_file.read_text(encoding="utf-8").strip()
    if not raw:
        raise SystemExit("seed file is empty")
    try:
        return int(raw, 0)
    except ValueError as exc:
        raise SystemExit("seed file must contain one integer") from exc


def _verify(
    commitment_path: Path,
    corpus_path: Path,
    seed_file: Path | None,
    *,
    review_path: Path | None = None,
    config: str | None = None,
    allow_dirty: bool = False,
) -> int:
    commitment = json.loads(commitment_path.read_text(encoding="utf-8"))
    corpus = json.loads(corpus_path.read_text(encoding="utf-8"))
    seed = _read_seed(seed_file) if seed_file is not None else None
    config_path = (ROOT / (config or commitment.get("config_path", DEFAULT_CONFIG))).resolve()
    registry = None
    if config_path.is_file():
        # Use the commitment's actual model revisions for the policy digest
        # check; the final-run preflight separately validates live /api/tags.
        tags = commitment.get("model_tags", {})
        digests = commitment.get("model_digests", {})
        os.environ["FV_PRIMARY_MODEL"] = str(tags.get("P", ""))
        os.environ["FV_PRIMARY_MODEL_REVISION"] = str(digests.get("P", ""))
        os.environ["FV_FALLBACK_MODEL"] = str(tags.get("F", ""))
        os.environ["FV_FALLBACK_MODEL_REVISION"] = str(digests.get("F", ""))
        registry = PolicyRegistry(config_path)
    errors = validate_commitment_static(
        commitment,
        corpus,
        seed=seed,
        config_path=config_path if config_path.is_file() else None,
        registry=registry,
        repo=ROOT,
        regenerate=seed is not None,
    )
    if allow_dirty:
        errors = [error for error in errors if error != "git worktree is dirty"]
    if review_path is not None:
        review = json.loads(review_path.read_text(encoding="utf-8"))
        errors += validate_review_record(review, corpus, commitment_sha256=sha256_file(commitment_path))
    if errors:
        print("FAILED: " + "; ".join(errors))
        return 1
    print("OK: private acceptance corpus matches the commitment")
    return 0


def _model_digests(args: argparse.Namespace) -> dict[str, str]:
    if args.primary_digest and args.fallback_digest:
        return {args.primary_model: args.primary_digest, args.fallback_model: args.fallback_digest}
    if args.primary_digest or args.fallback_digest:
        raise SystemExit("provide both --primary-digest and --fallback-digest, or neither to query Ollama metadata")
    return ollama_model_digests(None, args.primary_model, args.fallback_model)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    commit = sub.add_parser("commit")
    commit.add_argument("--seed-file", required=True)
    commit.add_argument("--out", required=True, help="Private corpus directory outside the repository.")
    commit.add_argument("--commitment", required=True)
    commit.add_argument("--operator", required=True)
    commit.add_argument("--purpose", choices=("final", "test"), default="final")
    commit.add_argument("--config", default=DEFAULT_CONFIG)
    commit.add_argument("--primary-model", default=DEFAULT_PRIMARY_MODEL)
    commit.add_argument("--fallback-model", default=DEFAULT_FALLBACK_MODEL)
    commit.add_argument("--primary-digest", default=None, help="Testing override; the final commitment queries Ollama metadata.")
    commit.add_argument("--fallback-digest", default=None, help="Testing override; the final commitment queries Ollama metadata.")
    verify = sub.add_parser("verify")
    verify.add_argument("--commitment", required=True)
    verify.add_argument("--corpus", required=True)
    verify.add_argument("--seed-file", default=None)
    verify.add_argument("--review", default=None)
    verify.add_argument("--config", default=None)
    verify.add_argument("--allow-dirty", action="store_true", help="Testing only; never use for a final commitment.")
    review = sub.add_parser("validate-review")
    review.add_argument("--commitment", required=True)
    review.add_argument("--corpus", required=True)
    review.add_argument("--review", required=True)
    args = parser.parse_args()
    if args.command == "verify":
        return _verify(
            Path(args.commitment),
            Path(args.corpus),
            Path(args.seed_file) if args.seed_file else None,
            review_path=Path(args.review) if args.review else None,
            config=args.config,
            allow_dirty=args.allow_dirty,
        )
    if args.command == "validate-review":
        review = json.loads(Path(args.review).read_text(encoding="utf-8"))
        corpus = json.loads(Path(args.corpus).read_text(encoding="utf-8"))
        errors = validate_review_record(review, corpus, commitment_sha256=sha256_file(Path(args.commitment)))
        if errors:
            print("FAILED: " + "; ".join(errors))
            return 1
        print("OK: review record matches the commitment and frozen labels")
        return 0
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
    config_path = (ROOT / args.config).resolve()
    if not config_path.is_file():
        raise SystemExit(f"config does not exist: {config_path}")
    corpus = generate_corpus("acceptance", seed=seed)
    digests = _model_digests(args)
    commitment = build_commitment(
        corpus=corpus,
        seed=seed,
        config_path=config_path,
        primary_model=args.primary_model,
        fallback_model=args.fallback_model,
        model_digests=digests,
        operator=args.operator,
        purpose=args.purpose,
        threshold_values=expected_thresholds(),
        bootstrap=expected_bootstrap(),
    )
    out.mkdir(parents=True, exist_ok=True)
    corpus_path = out / "corpus.json"
    corpus_path.write_text(
        json.dumps(corpus, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    # Default mode is deliberately private; the review tools run as the same user.
    try:
        corpus_path.chmod(0o600)
    except OSError:
        pass
    commitment_path = Path(args.commitment)
    commitment_path.parent.mkdir(parents=True, exist_ok=True)
    commitment_path.write_text(
        json.dumps(commitment, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"wrote private corpus {corpus_path} and commitment {commitment_path}")
    print(f"seed commitment: {commitment['seed_commitment']}; corpus: {commitment['corpus_sha256'][:16]}...")
    print("seed and cases are not printed; no model was called")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
