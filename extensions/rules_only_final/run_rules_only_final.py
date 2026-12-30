#!/usr/bin/env python3
"""Separate zero-LLM RULES_ONLY measurement on the frozen final 144 cases.

The base revision/commitment/corpus/seed and the R0/R1 code tree remain
unchanged.  This extension is a new harness outside the frozen code-tree paths;
it imports the frozen preview.4 gateway and scoring helpers.  See METHOD.md.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

BASE_DEFAULT = Path("/root/projects/FallbackVerdict")
PRIVATE_DEFAULT = Path("/root/private/FallbackVerdict/acceptance-20261230")
BASE_REVISION_DEFAULT = "cc0e08b5700fbcb17d36e5b75cb51a5f7ed480ff"
BASE_COMMITMENT_SHA = "c521264b24f0a3b970c97f04029bc66669b3b9566f926e8a2975a2b663e76cda"
BASE_REVIEW_SHA = "635ed6b4dfc9cb488ec52b0a001498f4928bb23a402d37dc208d4b2f87043a8a"
BASE_CODE_TREE = "82f5a25b48c5b9fda552d50aa3544b011a23b165e011f0863339c7fb40949715"
EXTENSION_SCHEMA = "rules-only-final-commitment-1.0"
RUN_MARKER = "rules-only-final"
ROOT = BASE_DEFAULT


def _now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _seed(path: Path) -> int:
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        raise SystemExit("seed file is empty")
    try:
        return int(raw, 0)
    except ValueError as exc:
        raise SystemExit("seed file must contain one integer") from exc


def _base_hashes(base: Path, corpus: dict[str, Any], seed: int) -> dict[str, Any]:
    from fallback_verdict.policy import PolicyRegistry
    from fallback_verdict_eval.acceptance import (
        code_tree_sha256,
        corpus_hashes,
        expected_bootstrap,
        expected_thresholds,
        host_fingerprint,
        seed_commitment,
        sha256_file,
    )

    commitment_path = base / "docs" / "acceptance-commitment.json"
    review_path = base / "docs" / "acceptance-review.json"
    if _sha_file(commitment_path) != BASE_COMMITMENT_SHA:
        raise SystemExit("base commitment SHA mismatch")
    if _sha_file(review_path) != BASE_REVIEW_SHA:
        raise SystemExit("base review SHA mismatch")
    commitment = _load(commitment_path)
    hashes = corpus_hashes(corpus)
    config_path = base / "config" / "routes.baselines.yaml"
    registry = PolicyRegistry(config_path)
    rules = registry.snapshot("RULES_ONLY")
    if set(rules.providers) != {"rules_p", "rules_f"} or {
        provider.get("type") for provider in rules.providers.values()
    } != {"rules"}:
        raise SystemExit("RULES_ONLY providers are not rules-only")
    return {
        "base_commitment_sha256": BASE_COMMITMENT_SHA,
        "base_review_sha256": BASE_REVIEW_SHA,
        "base_code_revision": commitment["code_commit"],
        "base_code_tree_sha256": code_tree_sha256(base),
        "base_config_path": "config/routes.ollama.yaml",
        "base_config_sha256": commitment["config_sha256"],
        "base_model_tags": commitment["model_tags"],
        "base_model_digests": commitment["model_digests"],
        "host": host_fingerprint(),
        "thresholds": expected_thresholds(),
        "bootstrap": expected_bootstrap(),
        "corpus_sha256": hashes["corpus_sha256"],
        "sources_sha256": hashes["sources_sha256"],
        "labels_sha256": hashes["labels_sha256"],
        "case_order_sha256": hashes["case_order_sha256"],
        "source_template_sha256": hashes["source_template_sha256"],
        "label_digests": hashes["label_digests"],
        "counts": hashes["counts"],
        "seed_commitment": seed_commitment(seed),
        "extension_config_path": "config/routes.baselines.yaml",
        "extension_config_sha256": sha256_file(config_path),
        "rules_only_policy_digest": rules.digest,
        "rules_only_providers": {"P": "rules_p", "F": "rules_f"},
        "rules_only_policy": rules.policy.model_dump(mode="json"),
    }


def _extension_code(base: Path, script: Path) -> str:
    # The extension harness is deliberately outside the frozen code-tree paths.
    del base
    return _sha_file(script)


def _method_path(script: Path) -> Path:
    return script.with_name("METHOD.md")


def _commitment(
    *,
    base: Path,
    corpus: dict[str, Any],
    seed: int,
    script: Path,
    base_revision: str,
) -> dict[str, Any]:
    hashes = _base_hashes(base, corpus, seed)
    if hashes["base_code_tree_sha256"] != BASE_CODE_TREE:
        raise SystemExit("base code tree does not match the approved frozen tree")
    # The approved revision must be an ancestor of the current base checkout.
    ancestor = subprocess.run(
        ["git", "-C", str(base), "merge-base", "--is-ancestor", base_revision, "HEAD"],
        text=True,
        capture_output=True,
        check=False,
    )
    if ancestor.returncode != 0:
        raise SystemExit("approved base revision is not an ancestor of the extension checkout")
    payload = {
        "schema_version": EXTENSION_SCHEMA,
        "purpose": "rules-only-final-extension",
        "created_at": _now(),
        "base": hashes,
        "base_revision": base_revision,
        "extension_code_path": "extensions/rules_only_final/run_rules_only_final.py",
        "extension_code_sha256": _extension_code(base, script),
        "method_sha256": _sha_file(_method_path(script)),
        "method": "preview.4 RULES_ONLY policy unchanged; same contracts/precheck/runtime checks/independent scorer; separate main (120) and safety (24) accounting",
        "no_llm_calls": True,
        "model_calls_allowed": 0,
        "requests": {"measured": 144, "warmup_separate": 2, "answerable": 120, "safety": 24},
        "case_critical_count": 24,
        "purpose_note": "Separate zero-LLM RULES_ONLY measurement on the same frozen 144 cases; does not replace or modify the R0/R1 final run or its commitment.",
    }
    return payload


def _verify_common(
    *,
    base: Path,
    corpus_path: Path,
    seed_path: Path,
    commitment_path: Path,
    script: Path,
) -> tuple[dict[str, Any], dict[str, Any], int, dict[str, Any], dict[str, Any]]:

    ext = _load(commitment_path)
    corpus = _load(corpus_path)
    seed = _seed(seed_path)
    if ext.get("schema_version") != EXTENSION_SCHEMA:
        raise SystemExit("extension commitment schema mismatch")
    if ext.get("no_llm_calls") is not True or ext.get("model_calls_allowed") != 0:
        raise SystemExit("extension commitment does not require zero LLM calls")
    if ext.get("extension_code_sha256") != _extension_code(base, script):
        raise SystemExit("extension runner changed after freezing")
    if ext.get("method_sha256") != _sha_file(_method_path(script)):
        raise SystemExit("extension method changed after freezing")
    hashes = _base_hashes(base, corpus, seed)
    if ext.get("base") != hashes:
        raise SystemExit("base artifacts changed after extension freezing")
    if hashes["base_code_tree_sha256"] != BASE_CODE_TREE:
        raise SystemExit("frozen R0/R1 code tree changed")
    if _sha_file(base / "docs" / "acceptance-commitment.json") != BASE_COMMITMENT_SHA:
        raise SystemExit("base commitment changed")
    if _sha_file(base / "docs" / "acceptance-review.json") != BASE_REVIEW_SHA:
        raise SystemExit("base review record changed")
    if not (base / "docs" / "acceptance-commitment.json").is_file():
        raise SystemExit("base commitment missing")
    return ext, corpus, seed, hashes, {
        "extension_commitment_file": str(commitment_path),
        "extension_commitment_sha256": _sha_file(commitment_path),
        "corpus_file": str(corpus_path),
        "seed_file": str(seed_path),
        "base": base,
        "script": script,
    }


def cmd_freeze(args: argparse.Namespace) -> int:
    script = Path(__file__).resolve()
    base = Path(args.base_repo).resolve()
    corpus = _load(Path(args.corpus).resolve())
    seed = _seed(Path(args.seed_file).resolve())
    payload = _commitment(base=base, corpus=corpus, seed=seed, script=script, base_revision=args.base_revision)
    out = Path(args.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote extension commitment {out}")
    print(f"extension commitment SHA-256: {_sha_file(out)}")
    print(f"base commitment: {payload['base']['base_commitment_sha256']}")
    print(f"corpus: {payload['base']['corpus_sha256']}; RULES_ONLY digest: {payload['base']['rules_only_policy_digest']}")
    print("no model was called")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    script = Path(__file__).resolve()
    ext, _corpus, _seed, hashes, files = _verify_common(
        base=Path(args.base_repo).resolve(),
        corpus_path=Path(args.corpus).resolve(),
        seed_path=Path(args.seed_file).resolve(),
        commitment_path=Path(args.commitment).resolve(),
        script=script,
    )
    print("OK: RULES_ONLY extension matches its commitment and the unchanged base artifacts")
    print(f"extension commitment SHA-256: {files['extension_commitment_sha256']}")
    print(f"base commitment: {ext['base']['base_commitment_sha256']}; review: {ext['base']['base_review_sha256']}; code tree: {hashes['base_code_tree_sha256']}")
    print(f"RULES_ONLY policy digest: {ext['base']['rules_only_policy_digest']}; zero LLM calls; 144 measured requests + 2 separate warm-ups")
    print("no model was called")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    from fallback_verdict.policy import PolicyRegistry
    from fallback_verdict_eval.study import _metrics

    script = Path(__file__).resolve()
    base = Path(args.base_repo).resolve()
    if str(base) not in sys.path:
        sys.path.insert(0, str(base))
    from scripts import run_baseline_study as baseline

    ext, corpus, _seed, hashes, files = _verify_common(
        base=base,
        corpus_path=Path(args.corpus).resolve(),
        seed_path=Path(args.seed_file).resolve(),
        commitment_path=Path(args.commitment).resolve(),
        script=script,
    )
    work_dir = Path(args.work_dir).resolve()
    out_dir = Path(args.out).resolve()
    if work_dir.exists() and any(work_dir.iterdir()):
        raise SystemExit("extension work directory is not empty; use a fresh run directory")
    if out_dir.exists() and any(out_dir.iterdir()):
        raise SystemExit("extension output directory is not empty; use a fresh output directory")
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    config_path = base / "config" / "routes.baselines.yaml"
    registry = PolicyRegistry(config_path)
    snapshot = registry.snapshot("RULES_ONLY")
    if set(snapshot.providers) != {"rules_p", "rules_f"}:
        raise SystemExit("RULES_ONLY is not rules-only at run time")
    baseline_review = _load(base / "docs" / "acceptance-review.json")
    base_commitment = _load(base / "docs" / "acceptance-commitment.json")
    tags = base_commitment["model_tags"]
    digests = base_commitment["model_digests"]
    rows = baseline._run_policy(
        policy_id="RULES_ONLY",
        registry=registry,
        corpus=corpus,
        config_path=config_path,
        work_dir=work_dir,
        port=args.port_base,
        primary=tags["P"],
        fallback=tags["F"],
        primary_revision=digests["P"],
        fallback_revision=digests["F"],
        ollama_pid=args.ollama_pid,
        run_id=args.run_id,
        existing=[],
    )
    if len(rows) != 144:
        raise SystemExit(f"expected 144 RULES_ONLY rows, got {len(rows)}")

    class MetricsBundle:
        def __init__(self) -> None:
            self.labels = corpus["labels"]
            self.policy_snapshots = {"RULES_ONLY": snapshot}

    metrics = _metrics(rows, bundle=MetricsBundle(), policy_id="RULES_ONLY")
    summary = baseline._summary(metrics, "RULES_ONLY frozen preview.4 algorithm; no LLM calls")
    llm_calls = 0
    provider_ids: set[str] = set()
    for row in rows:
        for attempt in row.get("trace_attempts") or []:
            provider_ids.add(str(attempt.get("provider")))
            if attempt.get("provider") not in {"rules_p", "rules_f"}:
                raise SystemExit(f"unexpected provider in RULES_ONLY trace: {attempt.get('provider')}")
        if not row.get("trace_verified"):
            raise SystemExit(f"trace verification failed for RULES_ONLY row {row.get('case_id')}")
    output = {
        "schema_version": "rules-only-final-run-1.0",
        "run_id": args.run_id,
        "generated_at": _now(),
        "extension_commitment_sha256": files["extension_commitment_sha256"],
        "base": ext["base"],
        "base_revision": ext["base_revision"],
        "base_commitment_sha256": ext["base"]["base_commitment_sha256"],
        "base_review_sha256": ext["base"]["base_review_sha256"],
        "corpus_sha256": hashes["corpus_sha256"],
        "labels_sha256": hashes["labels_sha256"],
        "sources_sha256": hashes["sources_sha256"],
        "case_order_sha256": hashes["case_order_sha256"],
        "seed_commitment": hashes["seed_commitment"],
        "counts": hashes["counts"],
        "policy_id": "RULES_ONLY",
        "policy_digest": snapshot.digest,
        "providers": ["rules_p", "rules_f"],
        "model_calls": 0,
        "llm_calls": llm_calls,
        "observed_trace_providers": sorted(provider_ids),
        "warmup_requests_separate": 2,
        "measured_requests": 144,
        "rows": rows,
        "metrics": metrics,
        "summary": summary,
        "review_metadata": {
            "reviewer_count": baseline_review["summary"]["reviewer_count"],
            "human_reviewer_count": baseline_review["summary"]["human_reviewer_count"],
            "independent_reviewer_count": baseline_review["summary"]["independent_reviewer_count"],
            "no_human_review_claimed": True,
        },
        "note": "Separate zero-LLM RULES_ONLY measurement on the same frozen 144 cases; does not change the R0/R1 final run or R1 admission criteria.",
    }
    out_path = out_dir / "rules-only-final.json"
    out_path.write_text(json.dumps(output, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    (out_dir / "SHA256SUMS").write_text(f"{_sha_file(out_path)}  rules-only-final.json\n", encoding="utf-8")
    # Preserve the raw gateway rows too; the full output remains private.
    shutil.copy2(work_dir / "rows.json", out_dir / "raw-rows.json")
    print(f"wrote {out_path}; rows={len(rows)}; useful={summary['useful']}/120; safety={summary['safety']['correct_actions']}/24; LLM calls=0")
    print(f"providers observed: {sorted(provider_ids)}; extension commitment: {files['extension_commitment_sha256']}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--base-repo", default=str(BASE_DEFAULT))
    common.add_argument("--corpus", default=str(PRIVATE_DEFAULT / "corpus.json"))
    common.add_argument("--seed-file", default=str(PRIVATE_DEFAULT / "seed.txt"))
    common.add_argument("--commitment", default=str(Path(__file__).with_name("rules-only-final-commitment.json")))
    freeze = sub.add_parser("freeze", parents=[common])
    freeze.add_argument("--out", default=str(Path(__file__).with_name("rules-only-final-commitment.json")))
    freeze.add_argument("--base-revision", default=BASE_REVISION_DEFAULT)
    sub.add_parser("verify", parents=[common])
    run = sub.add_parser("run", parents=[common])
    run.add_argument("--out", required=True)
    run.add_argument("--work-dir", required=True)
    run.add_argument("--port-base", type=int, default=18500)
    run.add_argument("--run-id", default=None)
    run.add_argument("--ollama-pid", type=int, required=True)
    args = parser.parse_args()
    if args.command == "freeze":
        return cmd_freeze(args)
    if args.command == "verify":
        return cmd_verify(args)
    args.run_id = args.run_id or f"rules-only-final-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}"
    if not all(character.isalnum() or character in "._-" for character in args.run_id):
        raise SystemExit("--run-id may contain only letters, digits, '.', '_' and '-'")
    return cmd_run(args)


if __name__ == "__main__":
    raise SystemExit(main())
