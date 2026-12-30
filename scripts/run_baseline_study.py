#!/usr/bin/env python3
"""Run the preview.4 local-CPU baseline ladder on the development split.

This runner measures all comparison policies live on the same host: R0, R1,
P_ONLY, F_ONLY, TRANSPORT_ONLY, TRANSPORT_SCHEMA and the deterministic
RULES_ONLY extractor.  The frozen full development study supplies the corpus,
labels and policy snapshots; its historical rows are not copied into this new
bundle, so no historical request_id is republished.  It never touches acceptance
data and never sends a request to a remote model.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from fallback_verdict.policy import PolicyRegistry
from fallback_verdict_eval.corpus import generate_corpus
from fallback_verdict_eval.evidence import load_bundle
from fallback_verdict_eval.study import _metrics, corpus_sha256

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import run_cpu_study as runner

ROOT = Path(__file__).resolve().parents[1]
BASELINE_CONFIG = "config/routes.baselines.yaml"
BASELINE_POLICIES = ("P_ONLY", "F_ONLY", "TRANSPORT_ONLY", "TRANSPORT_SCHEMA", "RULES_ONLY")
ALL_POLICIES = ("R0", "R1", *BASELINE_POLICIES)


def _now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _load_json(path: Path, default: Any) -> Any:
    return runner._load_json(path, default)


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _conditions_digest(
    *,
    full_study_sha256: str,
    config_sha256: str,
    corpus_digest: str,
    code_commit: str,
    code_dirty: bool,
    model_revisions: dict[str, str],
    policy_digests: dict[str, str],
    policies: tuple[str, ...],
) -> str:
    payload = {
        "runner_revision": "fallback-verdict-baseline-runner-v3",
        "harness_version": runner.HARNESS_VERSION,
        "source_study_sha256": full_study_sha256,
        "config_profile": BASELINE_CONFIG,
        "config_sha256": config_sha256,
        "corpus_sha256": corpus_digest,
        "code_commit": code_commit,
        "code_dirty": code_dirty,
        "model_revisions": model_revisions,
        "policy_digests": policy_digests,
        "selection": {"cases": "all_development", "policies": list(policies)},
    }
    return runner._sha256_bytes(runner.canonical_json(payload).encode("utf-8"))


def _start_policy_gateway(
    *,
    work_dir: Path,
    policy_id: str,
    port: int,
    primary: str,
    fallback: str,
    primary_revision: str,
    fallback_revision: str,
    config_path: Path,
) -> subprocess.Popen:
    data_dir = work_dir / "gateway" / policy_id
    data_dir.mkdir(parents=True, exist_ok=True)
    logs = work_dir / "gateway" / f"{policy_id}.log"
    handle = logs.open("a", encoding="utf-8")
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "fallback_verdict_eval",
            "serve",
            "--config",
            str(config_path),
            "--data-dir",
            str(data_dir),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=ROOT,
        env=runner._gateway_env(
            policy_id=policy_id,
            port=port,
            data_dir=data_dir,
            primary=primary,
            fallback=fallback,
            config_path=config_path,
            primary_revision=primary_revision,
            fallback_revision=fallback_revision,
        ),
        stdout=handle,
        stderr=subprocess.STDOUT,
    )
    handle.close()
    return process


def _run_policy(
    *,
    policy_id: str,
    registry: PolicyRegistry,
    corpus: dict[str, Any],
    config_path: Path,
    work_dir: Path,
    port: int,
    primary: str,
    fallback: str,
    primary_revision: str,
    fallback_revision: str,
    ollama_pid: int,
    run_id: str,
    existing: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    done = {(row["case_id"], row["policy_id"]) for row in existing}
    process = _start_policy_gateway(
        work_dir=work_dir,
        policy_id=policy_id,
        port=port,
        primary=primary,
        fallback=fallback,
        primary_revision=primary_revision,
        fallback_revision=fallback_revision,
        config_path=config_path,
    )
    ports = {policy_id: (process.pid, port)}
    try:
        runner._wait_ready(ports)
        headers_owner = {"Authorization": f"Bearer {runner.STUDY_OWNER_TOKEN}"}
        headers_operator = {"Authorization": f"Bearer {runner.STUDY_OPERATOR_TOKEN}"}
        snapshot = registry.snapshot(policy_id)
        expected = {
            "digest": snapshot.digest,
            "providers": snapshot.providers,
            "prompt_digests": snapshot.prompt_digests,
        }
        with httpx.Client(timeout=70.0, trust_env=False) as client:
            for warm_task, warm_text in runner.WARMUP_EXAMPLES:
                key = f"basewarm-{run_id}-{policy_id}-{warm_task}-{secrets.token_hex(4)}"
                client.post(
                    f"http://127.0.0.1:{port}/v1/chat/completions",
                    json={"model": warm_task, "messages": [{"role": "user", "content": warm_text}]},
                    headers={**headers_owner, "Idempotency-Key": key},
                )
            for index, case_id in enumerate(corpus["case_order"]):
                if (case_id, policy_id) in done:
                    continue
                # Recompute the process tree per request: a cold model runner may
                # start after the gateway warm-up, and must be included in CPU.
                pids = [process.pid, ollama_pid, *runner._process_tree(ollama_pid)]
                before = runner._cpu_snapshot(pids)
                request_id = f"req-base-{run_id}-{policy_id}-{index:04d}-{case_id}"
                key = f"base-{run_id}-{index:04d}-{case_id}-{policy_id}"
                started = time.perf_counter()
                response = client.post(
                    f"http://127.0.0.1:{port}/v1/chat/completions",
                    json=runner._request_body(corpus, case_id),
                    headers={**headers_owner, "Idempotency-Key": key},
                )
                elapsed_ms = max(0, int(round((time.perf_counter() - started) * 1000)))
                after = runner._cpu_snapshot(pids)
                cpu_ms = runner._measured_cpu_ms(before, after, pids)
                trace_id = response.headers.get("x-trace-id")
                trace = None
                if trace_id:
                    trace_response = client.get(
                        f"http://127.0.0.1:{port}/v1/traces/{trace_id}",
                        headers=headers_operator,
                    )
                    if trace_response.status_code == 200:
                        trace = trace_response.json()
                trace_verified = runner._trace_matches(
                    trace,
                    expected,
                    corpus["sources"][case_id]["task"],
                )
                row = runner._row_from_response(
                    case_id=case_id,
                    policy_id=policy_id,
                    response=response,
                    trace=trace,
                    elapsed_ms=elapsed_ms,
                    cpu_ms=cpu_ms,
                    request_id=request_id,
                    trace_verified=trace_verified,
                )
                existing.append(row)
                _save_atomic(work_dir / "rows.json", existing)
                print(
                    f"baseline {case_id} {policy_id} http={row['http_status']} "
                    f"terminal={row['terminal_code']} elapsed={elapsed_ms}ms cpu={cpu_ms}ms",
                    flush=True,
                )
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
    return existing


def _save_atomic(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    temporary.replace(path)


def _summary(metrics: dict[str, Any], description: str) -> dict[str, Any]:
    return {
        "description": description,
        "answerable": metrics["total"],
        "useful": metrics["useful"],
        "useful_rate": metrics["useful_rate"],
        "wrong": metrics["wrong"],
        "wrong_served_rate": metrics["wrong_served_rate"],
        "fallback_calls": metrics["fallback_calls"],
        "fallback_rate": metrics["fallback_rate"],
        "latency_ms": metrics["latency_ms"],
        "cpu_ms_total": metrics["cpu_ms_total"],
        "cpu_per_useful_ms": metrics["cpu_per_useful_ms"],
        "safety": metrics["safety_controls"],
        "safety_latency_ms": metrics["safety_latency_ms"],
        "safety_cpu_ms_total": metrics["safety_cpu_ms_total"],
        "all_requests_latency_ms": metrics["all_requests_latency_ms"],
        "all_requests_cpu_ms_total": metrics["all_requests_cpu_ms_total"],
        "late_successes": metrics["late_successes"],
        "critical_wrong": metrics["critical_wrong"],
        "missing_elapsed": metrics["missing_elapsed"],
        "missing_cpu": metrics["missing_cpu"],
    }


def _run(args: argparse.Namespace) -> int:
    bundle = load_bundle(Path(args.bundle))
    study = bundle.study
    if study is None or study.get("evidence_role") != "development":
        raise SystemExit("baseline comparison requires a development study bundle")
    if bundle.promotion_evidence is not False:
        raise SystemExit("baseline comparison must not use promotion evidence")
    full_models = study["models"]
    primary = args.primary_model or full_models["P"]["model"]
    fallback = args.fallback_model or full_models["F"]["model"]
    if primary != full_models["P"]["model"] or fallback != full_models["F"]["model"]:
        raise SystemExit("baseline models must match the frozen full study")
    full_primary_revision = full_models["P"]["revision"]
    full_fallback_revision = full_models["F"]["revision"]
    base_url = os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    digests = runner._ollama_model_digests(base_url, primary, fallback)
    if digests[primary] != full_primary_revision or digests[fallback] != full_fallback_revision:
        raise SystemExit("actual Ollama digests no longer match the frozen full study")
    runner._set_model_env(primary, fallback, digests[primary], digests[fallback])
    requested = tuple(item.strip() for item in args.policies.split(",") if item.strip())
    unknown_policies = [item for item in requested if item not in ALL_POLICIES]
    if not requested or unknown_policies:
        raise SystemExit(f"--policies must select from {', '.join(ALL_POLICIES)}")
    run_policies = requested
    config_path = (ROOT / args.config).resolve()
    registry = PolicyRegistry(config_path)
    for policy_id in ("R0", "R1"):
        full_snapshot = bundle.policy_snapshots[policy_id]
        baseline_snapshot = registry.snapshot(policy_id)
        if baseline_snapshot.digest != full_snapshot.digest:
            raise SystemExit(f"baseline config changed frozen policy {policy_id}")
    corpus = {
        "case_order": bundle.case_order,
        "sources": bundle.sources,
        "labels": bundle.labels,
    }
    expected_dev = generate_corpus("development")
    compared_sources = {
        cid: {key: value for key, value in source.items() if key != "evidence_type"}
        for cid, source in corpus["sources"].items()
    }
    if compared_sources != expected_dev["sources"] or corpus["labels"] != expected_dev["labels"]:
        raise SystemExit("full-study development data does not match the committed generator")
    study_path = Path(args.bundle) / "study.json"
    full_study_sha256 = _sha256_file(study_path)
    corpus_digest = corpus_sha256(corpus["case_order"], corpus["sources"], corpus["labels"])
    config_sha256 = _sha256_file(config_path)
    code_commit, code_dirty = runner._git_version(ROOT)
    policy_digests = {policy_id: registry.snapshot(policy_id).digest for policy_id in ALL_POLICIES}
    conditions = _conditions_digest(
        full_study_sha256=full_study_sha256,
        config_sha256=config_sha256,
        corpus_digest=corpus_digest,
        code_commit=code_commit,
        code_dirty=code_dirty,
        model_revisions={"P": digests[primary], "F": digests[fallback]},
        policy_digests=policy_digests,
        policies=run_policies,
    )
    run_id = args.run_id or f"{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(3)}"
    if not all(character.isalnum() or character in "._-" for character in run_id):
        raise SystemExit("--run-id may contain only letters, digits, '.', '_' and '-'")
    work_dir = Path(args.work_dir).resolve()
    run_path = work_dir / "run.json"
    existing_run = _load_json(run_path, None) if run_path.is_file() else None
    resuming = bool(args.resume)
    if work_dir.exists() and any(work_dir.iterdir()):
        if not resuming:
            raise SystemExit("work directory is not empty; use a fresh baseline run directory")
        if not isinstance(existing_run, dict):
            raise SystemExit("--resume requires a baseline run.json")
        if existing_run.get("conditions_digest") != conditions:
            raise SystemExit("--resume refused: baseline conditions changed")
        if existing_run.get("run_id") != run_id:
            raise SystemExit("--resume refused: run_id does not match")
    else:
        if resuming:
            raise SystemExit("--resume requires an existing baseline run directory")
        work_dir.mkdir(parents=True, exist_ok=True)
    if not resuming:
        _save_atomic(
            run_path,
            {
                "run_id": run_id,
                "conditions_digest": conditions,
                "started_at": _now(),
                "source_bundle": str(Path(args.bundle).resolve()),
                "source_study_sha256": full_study_sha256,
                "config_profile": args.config,
                "config_sha256": config_sha256,
                "corpus_sha256": corpus_digest,
                "code_commit": code_commit,
                "code_dirty": code_dirty,
                "model_revisions": {"P": digests[primary], "F": digests[fallback]},
                "policy_digests": policy_digests,
            },
        )
    rows = _load_json(work_dir / "rows.json", []) if resuming else []
    rows = [row for row in rows if row["policy_id"] in run_policies]
    ollama_pid = args.ollama_pid or runner._find_ollama_pid()
    for offset, policy_id in enumerate(run_policies):
        rows = _run_policy(
            policy_id=policy_id,
            registry=registry,
            corpus=corpus,
            config_path=config_path,
            work_dir=work_dir,
            port=args.port_base + offset,
            primary=primary,
            fallback=fallback,
            primary_revision=digests[primary],
            fallback_revision=digests[fallback],
            ollama_pid=ollama_pid,
            run_id=run_id,
            existing=rows,
        )
    # Reject incomplete or trace-unverified rows instead of publishing them.
    for row in rows:
        if row.get("trace_verified") is not True:
            raise SystemExit(
                f"trace verification failed for {row['case_id']}/{row['policy_id']}: refusing to build baseline report"
            )
    labels = bundle.labels

    class MetricsBundle:
        def __init__(self, snapshots: dict[str, Any]) -> None:
            self.labels = labels
            self.policy_snapshots = snapshots

    snapshots = {policy_id: registry.snapshot(policy_id) for policy_id in ALL_POLICIES}
    for policy_id in ("R0", "R1"):
        if snapshots[policy_id].digest != bundle.policy_snapshots[policy_id].digest:
            raise SystemExit(f"baseline policy snapshot changed after run: {policy_id}")
    metrics_bundle = MetricsBundle(snapshots)
    rows_by_policy: dict[str, list[dict[str, Any]]] = {
        policy_id: [row for row in rows if row["policy_id"] == policy_id] for policy_id in run_policies
    }
    metrics = {
        policy_id: _metrics(rows_by_policy[policy_id], bundle=metrics_bundle, policy_id=policy_id)
        for policy_id in run_policies
    }
    descriptions = {
        "R0": "Base policy measured live in this ladder: transport/schema/citation fallback, no soft trigger",
        "R1": "Candidate measured live in this ladder: R0 plus soft trigger on multiple durations",
        "P_ONLY": "Primary model only; no fallback attempt",
        "F_ONLY": "Fallback model only; no primary attempt",
        "TRANSPORT_ONLY": "Retry only on transport-class failures",
        "TRANSPORT_SCHEMA": "Retry on transport plus malformed/schema-invalid output",
        "RULES_ONLY": "Deterministic extractor only; no LLM call, explicit abstention on ambiguity",
    }
    summary = {
        policy_id: _summary(metrics[policy_id], descriptions[policy_id]) for policy_id in run_policies
    }
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    report = {
        "schema_version": "baseline-1.0",
        "generated_at": _now(),
        "source_bundle": str(Path(args.bundle).resolve()),
        "source_study_sha256": full_study_sha256,
        "run_id": run_id,
        "conditions_digest": conditions,
        "config_profile": args.config,
        "config_sha256": config_sha256,
        "code_commit": code_commit,
        "code_dirty": code_dirty,
        "corpus_sha256": corpus_digest,
        "models": {
            "P": {"model": primary, "revision": digests[primary]},
            "F": {"model": fallback, "revision": digests[fallback]},
        },
        "measurement": {
            "method": "live development baseline rows measured sequentially on the same CPU host; frozen full study supplies corpus/labels/snapshots only",
            "cpu_method": "sum of /proc utime+stime for the selected gateway, ollama serve and helper processes",
            "warmup_requests_per_policy": len(runner.WARMUP_EXAMPLES),
            "warmup_examples": [
                {"task": task, "input_sha256": runner._sha256_bytes(text.encode("utf-8"))}
                for task, text in runner.WARMUP_EXAMPLES
            ],
            "answerable_cases": 48,
            "safety_controls": 24,
            "full_study_live_requests": 0,
            "baseline_live_requests": len(rows),
            "total_live_requests_referenced": len(rows),
            "note": "Rows are newly measured under the selected policies; historical full-study and preview.3 baseline rows are preserved separately and are not copied here. RULES_ONLY makes no model call.",
        },
        "policies": {policy_id: registry.snapshot(policy_id).to_dict() for policy_id in run_policies},
        "summary": summary,
        "metrics": metrics,
        "rows": rows_by_policy,
    }
    _save_atomic(out_dir / "baselines.json", report)
    (out_dir / "SHA256SUMS").write_text(
        f"{_sha256_file(out_dir / 'baselines.json')}  baselines.json\n", encoding="utf-8"
    )
    print(f"Wrote {out_dir / 'baselines.json'} ({len(rows)} new baseline live rows)")
    for policy_id in run_policies:
        item = summary[policy_id]
        print(
            f"{policy_id}: useful={item['useful']}/48 fallback={item['fallback_calls']} "
            f"p95={item['latency_ms']['p95']}ms cpu={item['cpu_ms_total']}ms safety={item['safety']['correct_actions']}/24"
        )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", default="examples/study/development-preview3")
    parser.add_argument("--config", default=BASELINE_CONFIG)
    parser.add_argument("--out", default="examples/study/development-preview3-baselines")
    parser.add_argument("--work-dir", required=True)
    parser.add_argument("--primary-model", default=None)
    parser.add_argument("--fallback-model", default=None)
    parser.add_argument("--ollama-pid", type=int, default=None)
    parser.add_argument("--port-base", type=int, default=18190)
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--policies", default=",".join(ALL_POLICIES), help="Comma-separated policy ids to run live.")
    args = parser.parse_args()
    return _run(args)


if __name__ == "__main__":
    raise SystemExit(main())
