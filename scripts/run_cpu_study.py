#!/usr/bin/env python3
"""Prepare and run a measured local CPU study.

Subcommands:
  corpus  write a deterministic corpus for the development or acceptance split
  run     capture paired model responses, run the live R0/R1 client requests on
          one host, and assemble a checksummed evidence bundle

The acceptance split is intentionally not run by preview.2 CI.  The development
pilot is a single-reviewer, local, synthetic study used to exercise the study
machinery before the final holdout.  Model outputs, timeouts and refusals are
kept as observed; a failed attempt is never replaced by a better rerun.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import platform
import secrets
import socket
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from fallback_verdict import __version__ as HARNESS_VERSION
from fallback_verdict.adapters import AdapterRegistry, ProviderError
from fallback_verdict.contracts import parse_source
from fallback_verdict.policy import PolicyRegistry
from fallback_verdict_eval.corpus import generate_corpus, write_corpus
from fallback_verdict_eval.study_bundle import build_study_bundle

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = "config/routes.ollama.yaml"
DEFAULT_PRIMARY_MODEL = "qwen2.5:0.5b-instruct"
DEFAULT_FALLBACK_MODEL = "qwen2.5:1.5b-instruct"
MODEL_LICENSES = {
    "qwen2.5:0.5b-instruct": "Apache-2.0",
    "qwen2.5:1.5b-instruct": "Apache-2.0",
    "qwen2.5:3b-instruct-q4_K_M": "Apache-2.0",
    "qwen2.5:3b-instruct": "Apache-2.0",
    "qwen3:4b-instruct-2507": "Apache-2.0",
}
STUDY_OWNER_TOKEN = "study-owner-token-0123456789"
STUDY_OPERATOR_TOKEN = "study-operator-token-0123456789"


def _now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _load_json(path: Path, default: Any) -> Any:
    if not path.is_file():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    temporary.replace(path)


def _save_atomic(path: Path, value: Any) -> None:
    _write_json(path, value)


def _set_model_env(primary: str, fallback: str) -> None:
    os.environ["FV_PRIMARY_MODEL"] = primary
    os.environ["FV_PRIMARY_MODEL_REVISION"] = primary
    os.environ["FV_FALLBACK_MODEL"] = fallback
    os.environ["FV_FALLBACK_MODEL_REVISION"] = fallback
    os.environ.setdefault("OLLAMA_BASE_URL", "http://127.0.0.1:11434")


def _host_metadata() -> dict[str, Any]:
    cpu_model = "unknown"
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        for line in cpuinfo.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.lower().startswith("model name") and ":" in line:
                cpu_model = line.split(":", 1)[1].strip()
                break
    memory_gib = 0.0
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        for line in meminfo.read_text(encoding="utf-8").splitlines():
            if line.startswith("MemTotal:"):
                memory_gib = round(int(line.split()[1]) / 1024 / 1024, 2)
                break
    try:
        ollama_version = subprocess.run(["ollama", "--version"], text=True, capture_output=True, check=False).stdout.strip()
    except OSError:
        ollama_version = "unknown"
    return {
        "hostname": socket.gethostname(),
        "os": platform.system().lower(),
        "kernel": platform.release(),
        "platform": platform.platform(),
        "cpu_model": cpu_model,
        "vcpu": os.cpu_count() or 0,
        "memory_gib": memory_gib,
        "python": platform.python_version(),
        "ollama_version": ollama_version,
    }


# --------------------------------------------------------------------------- CPU sampling


def _process_ppid(pid: int) -> int | None:
    try:
        raw = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
        rest = raw.rsplit(") ", 1)[1].split()
        return int(rest[1])
    except (OSError, IndexError, ValueError):
        return None


def _process_cpu_seconds(pid: int) -> float | None:
    try:
        raw = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
        rest = raw.rsplit(") ", 1)[1].split()
        ticks = int(rest[11]) + int(rest[12])
        return ticks / os.sysconf("SC_CLK_TCK")
    except (OSError, IndexError, ValueError):
        return None


def _process_tree(root_pid: int) -> list[int]:
    parents: dict[int, int] = {}
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit():
            pid = int(entry.name)
            parent = _process_ppid(pid)
            if parent is not None:
                parents[pid] = parent
    selected = {root_pid}
    changed = True
    while changed:
        changed = False
        for pid, parent in parents.items():
            if parent in selected and pid not in selected:
                selected.add(pid)
                changed = True
    return sorted(selected)


def _cpu_snapshot(pids: list[int]) -> dict[int, float]:
    result: dict[int, float] = {}
    for pid in pids:
        value = _process_cpu_seconds(pid)
        if value is not None:
            result[pid] = value
    return result


def _cpu_delta(before: dict[int, float], after: dict[int, float]) -> float:
    return sum(max(0.0, after.get(pid, 0.0) - value) for pid, value in before.items())


def _find_ollama_pid() -> int:
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            command = (entry / "cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", errors="replace")
        except OSError:
            continue
        if "ollama" in command and "serve" in command and "run_cpu_study" not in command:
            return int(entry.name)
    raise SystemExit("cannot find the local ollama serve process; pass --ollama-pid explicitly")


# --------------------------------------------------------------------------- captures


def _limit_corpus(corpus: dict[str, Any], limit: int | None) -> dict[str, Any]:
    if limit is None:
        return corpus
    order = list(corpus["case_order"])[:limit]
    return {
        **corpus,
        "case_order": order,
        "sources": {case_id: corpus["sources"][case_id] for case_id in order},
        "labels": {case_id: corpus["labels"][case_id] for case_id in order},
    }


async def _capture_missing(
    *,
    corpus: dict[str, Any],
    registry: PolicyRegistry,
    cache: dict[str, dict[str, Any]],
    cache_path: Path,
    cases: list[str],
) -> dict[str, Any]:
    adapters = AdapterRegistry(registry.config, registry.config_dir)
    snapshot = registry.snapshot("R0")
    try:
        for index, case_id in enumerate(cases):
            entry = cache.setdefault(case_id, {})
            lanes = ("P", "F") if index % 2 == 0 else ("F", "P")
            for lane in lanes:
                if lane in entry:
                    continue
                source_info = corpus["sources"][case_id]
                source = parse_source(source_info["task"], source_info["text"])
                provider_id = snapshot.policy.primary if lane == "P" else snapshot.policy.fallback
                provider = snapshot.providers[provider_id]
                adapter = adapters.adapter(provider_id)
                prompt = snapshot.prompts[source.task]
                started = time.perf_counter()
                try:
                    result = await adapter.generate(
                        task=source.task,
                        source=source,
                        system_prompt=prompt,
                        timeout_ms=60_000,
                    )
                    service_ms = max(0, int(round((time.perf_counter() - started) * 1000)))
                    capture: dict[str, Any] = {
                        "http_status": 200,
                        "content": result.content,
                        "service_ms": service_ms,
                        "finish_reason": result.finish_reason,
                        "model": provider["model"],
                        "model_revision": provider.get("model_revision") or provider["model"],
                        "refusal": bool(result.refusal),
                    }
                    if result.usage.input_tokens is not None or result.usage.output_tokens is not None:
                        capture["usage"] = {
                            "input_tokens": result.usage.input_tokens,
                            "output_tokens": result.usage.output_tokens,
                            "state": result.usage.state,
                        }
                except ProviderError as exc:
                    service_ms = max(0, int(round((time.perf_counter() - started) * 1000)))
                    status_code = exc.http_status or (504 if exc.code == "TIMEOUT" else 0)
                    capture = {
                        "http_status": status_code,
                        "service_ms": service_ms,
                        "finish_reason": "error",
                        "model": provider["model"],
                        "model_revision": provider.get("model_revision") or provider["model"],
                        "error_code": exc.code,
                    }
                entry[lane] = capture
                _save_atomic(cache_path, cache)
                print(f"capture {case_id}/{lane} {service_ms} ms", flush=True)
    finally:
        await adapters.close()
    return cache


# --------------------------------------------------------------------------- live requests


def _gateway_env(*, policy_id: str, port: int, data_dir: Path, primary: str, fallback: str) -> dict[str, str]:
    env = dict(os.environ)
    env.update(
        {
            "FV_CONFIG_FILE": str(ROOT / DEFAULT_CONFIG),
            "FV_ACTIVE_POLICY": policy_id,
            "FV_DATA_DIR": str(data_dir),
            "FV_API_TOKEN": STUDY_OWNER_TOKEN,
            "FV_OPERATOR_TOKEN": STUDY_OPERATOR_TOKEN,
            "FV_WORKER_ENABLED": "0",
            "FV_HOST": "127.0.0.1",
            "FV_PORT": str(port),
            "FV_PRIMARY_MODEL": primary,
            "FV_PRIMARY_MODEL_REVISION": primary,
            "FV_FALLBACK_MODEL": fallback,
            "FV_FALLBACK_MODEL_REVISION": fallback,
            "OLLAMA_BASE_URL": env.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
        }
    )
    return env


def _start_gateways(work_dir: Path, primary: str, fallback: str, port_base: int) -> tuple[list[subprocess.Popen], dict[str, tuple[int, int]]]:
    processes: list[subprocess.Popen] = []
    ports: dict[str, tuple[int, int]] = {}
    for offset, policy_id in enumerate(("R0", "R1")):
        port = port_base + offset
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
                str(ROOT / DEFAULT_CONFIG),
                "--data-dir",
                str(data_dir),
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
            ],
            cwd=ROOT,
            env=_gateway_env(
                policy_id=policy_id,
                port=port,
                data_dir=data_dir,
                primary=primary,
                fallback=fallback,
            ),
            stdout=handle,
            stderr=subprocess.STDOUT,
        )
        handle.close()
        processes.append(process)
        ports[policy_id] = (process.pid, port)
    return processes, ports


def _wait_ready(ports: dict[str, tuple[int, int]]) -> None:
    deadline = time.monotonic() + 60
    with httpx.Client(timeout=2.0, trust_env=False) as client:
        for policy_id, (_pid, port) in ports.items():
            ready = False
            while time.monotonic() < deadline:
                try:
                    response = client.get(f"http://127.0.0.1:{port}/health/ready")
                    if response.status_code == 200:
                        ready = True
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.5)
            if not ready:
                raise SystemExit(f"gateway for {policy_id} did not become ready on port {port}")


def _request_body(corpus: dict[str, Any], case_id: str) -> dict[str, Any]:
    source = corpus["sources"][case_id]
    return {
        "model": source["task"],
        "messages": [{"role": "user", "content": source["text"]}],
    }


def _row_from_response(
    *,
    case_id: str,
    policy_id: str,
    response: httpx.Response,
    trace: dict[str, Any] | None,
    elapsed_ms: int,
    cpu_ms: int,
    request_id: str,
) -> dict[str, Any]:
    answer: dict[str, Any] | None = None
    if response.status_code == 200:
        payload = response.json()
        raw_content = payload["choices"][0]["message"]["content"]
        answer = json.loads(raw_content)
    terminal_code = trace.get("terminal_code") if trace else None
    if not terminal_code:
        terminal_code = "ANSWER" if response.status_code == 200 else str(response.json().get("error", {}).get("code", "UNAVAILABLE"))
    fallback_called = bool(trace and len(trace.get("attempts", [])) > 1)
    return {
        "request_id": request_id,
        "case_id": case_id,
        "policy_id": policy_id,
        "http_status": response.status_code,
        "terminal_code": terminal_code,
        "served": answer is not None,
        "answer": answer,
        "served_by": response.headers.get("x-served-by", "none"),
        "fallback_called": fallback_called,
        "elapsed_ms": elapsed_ms,
        "cpu_ms": cpu_ms,
    }


def _live_run(
    *,
    corpus: dict[str, Any],
    cases: list[str],
    cache: list[dict[str, Any]],
    cache_path: Path,
    work_dir: Path,
    primary: str,
    fallback: str,
    ollama_pid: int,
    port_base: int,
) -> list[dict[str, Any]]:
    existing = {(row["case_id"], row["policy_id"]) for row in cache}
    processes, ports = _start_gateways(work_dir, primary, fallback, port_base)
    try:
        _wait_ready(ports)
        headers_owner = {"Authorization": f"Bearer {STUDY_OWNER_TOKEN}"}
        headers_operator = {"Authorization": f"Bearer {STUDY_OPERATOR_TOKEN}"}
        with httpx.Client(timeout=60.0, trust_env=False) as client:
            # Warm the two models and both gateways before any measured request.
            warm_cases = [case_id for case_id in corpus["case_order"][:2]]
            if corpus["case_order"]:
                warm_cases.append(corpus["case_order"][-1])
            for policy_id, (_pid, port) in ports.items():
                for case_id in warm_cases:
                    key = f"warm-{policy_id}-{case_id}-{secrets.token_hex(4)}"
                    client.post(
                        f"http://127.0.0.1:{port}/v1/chat/completions",
                        json=_request_body(corpus, case_id),
                        headers={**headers_owner, "Idempotency-Key": key},
                    )
            for index, case_id in enumerate(cases):
                policy_order = ("R0", "R1") if index % 2 == 0 else ("R1", "R0")
                for policy_id in policy_order:
                    if (case_id, policy_id) in existing:
                        continue
                    pid, port = ports[policy_id]
                    pids = [pid, ollama_pid, *_process_tree(ollama_pid)]
                    before = _cpu_snapshot(pids)
                    request_id = f"live-{index:04d}-{case_id}-{policy_id}"
                    key = f"study-{index:04d}-{case_id}-{policy_id}"
                    started = time.perf_counter()
                    response = client.post(
                        f"http://127.0.0.1:{port}/v1/chat/completions",
                        json=_request_body(corpus, case_id),
                        headers={**headers_owner, "Idempotency-Key": key},
                    )
                    elapsed_ms = max(0, int(round((time.perf_counter() - started) * 1000)))
                    after = _cpu_snapshot(pids)
                    cpu_ms = max(1, int(round(_cpu_delta(before, after) * 1000)))
                    trace_id = response.headers.get("x-trace-id")
                    trace = None
                    if trace_id:
                        trace_response = client.get(
                            f"http://127.0.0.1:{port}/v1/traces/{trace_id}",
                            headers=headers_operator,
                        )
                        if trace_response.status_code == 200:
                            trace = trace_response.json()
                    row = _row_from_response(
                        case_id=case_id,
                        policy_id=policy_id,
                        response=response,
                        trace=trace,
                        elapsed_ms=elapsed_ms,
                        cpu_ms=cpu_ms,
                        request_id=request_id,
                    )
                    cache.append(row)
                    _save_atomic(cache_path, cache)
                    print(
                        f"live {case_id} {policy_id} http={row['http_status']} terminal={row['terminal_code']} "
                        f"elapsed={elapsed_ms}ms cpu={cpu_ms}ms",
                        flush=True,
                    )
    finally:
        for process in processes:
            process.terminate()
        for process in processes:
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
    return cache


# --------------------------------------------------------------------------- run/assembly


def _study_models(registry: PolicyRegistry, primary: str, fallback: str) -> dict[str, dict[str, str]]:
    snapshot = registry.snapshot("R0")
    primary_provider = snapshot.providers[snapshot.policy.primary]
    fallback_provider = snapshot.providers[snapshot.policy.fallback]
    return {
        "P": {
            "model": primary_provider["model"],
            "revision": primary_provider.get("model_revision") or primary_provider["model"],
            "provider_type": primary_provider["type"],
            "license": MODEL_LICENSES.get(primary, "NOASSERTION"),
        },
        "F": {
            "model": fallback_provider["model"],
            "revision": fallback_provider.get("model_revision") or fallback_provider["model"],
            "provider_type": fallback_provider["type"],
            "license": MODEL_LICENSES.get(fallback, "NOASSERTION"),
        },
    }


def _price_card(registry: PolicyRegistry) -> dict[str, Any]:
    snapshot = registry.snapshot("R0")
    charges: dict[str, int] = {}
    unit = None
    revision = None
    for provider_id in (snapshot.policy.primary, snapshot.policy.fallback):
        pricing = snapshot.providers[provider_id]["pricing"]
        unit = pricing["unit"]
        revision = pricing["revision"]
        charges[provider_id] = int(pricing.get("fixed_microusd", 0))
    return {"unit": unit or "microusd", "revision": revision or "local-cpu-v1", "per_attempt_microusd": charges}


def _run(args: argparse.Namespace) -> int:
    repo = Path(args.root).resolve()
    config_path = (repo / args.config).resolve()
    split = args.split
    if split == "acceptance" and not args.promotion_evidence:
        raise SystemExit("the acceptance split must be explicitly marked --promotion-evidence")
    if split == "development" and args.promotion_evidence:
        raise SystemExit("development evidence cannot be promotion evidence")
    _set_model_env(args.primary_model, args.fallback_model)
    registry = PolicyRegistry(config_path)
    corpus = generate_corpus(split, include_safety=args.include_safety)
    corpus = _limit_corpus(corpus, args.limit)
    cases = list(corpus["case_order"])
    live_cases = cases
    if args.live_case_ids:
        live_cases = [item.strip() for item in args.live_case_ids.split(",") if item.strip()]
        unknown = [case_id for case_id in live_cases if case_id not in cases]
        if unknown:
            raise SystemExit(f"unknown --live-case-ids: {', '.join(unknown)}")
        if not live_cases:
            raise SystemExit("--live-case-ids selected no cases")
    work_dir = Path(args.work_dir).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)

    capture_path = work_dir / "captures.json"
    live_path = work_dir / "live.json"
    timeline_path = work_dir / "timeline.json"
    capture_cache = _load_json(capture_path, {})
    live_cache = _load_json(live_path, [])
    timeline = _load_json(timeline_path, {})
    if args.fresh:
        capture_cache = {}
        live_cache = []
        timeline = {}
    capture_needed = any(
        lane not in capture_cache.get(case_id, {}) for case_id in cases for lane in ("P", "F")
    )
    if capture_needed or args.fresh or not timeline.get("capture_started"):
        capture_started = _now()
        capture_cache = asyncio.run(
            _capture_missing(
                corpus=corpus,
                registry=registry,
                cache=capture_cache,
                cache_path=capture_path,
                cases=cases,
            )
        )
        capture_completed = _now()
        timeline["capture_started"] = capture_started
        timeline["capture_completed"] = capture_completed
        _save_atomic(timeline_path, timeline)
    else:
        capture_started = timeline["capture_started"]
        capture_completed = timeline.get("capture_completed") or _now()

    live_had_rows = bool(live_cache)
    live_started = timeline.get("live_started") or (capture_completed if live_had_rows else _now())
    timeline["live_started"] = live_started
    _save_atomic(timeline_path, timeline)
    live_cache = _live_run(
        corpus=corpus,
        cases=live_cases,
        cache=live_cache,
        cache_path=live_path,
        work_dir=work_dir,
        primary=args.primary_model,
        fallback=args.fallback_model,
        ollama_pid=args.ollama_pid or _find_ollama_pid(),
        port_base=args.port_base,
    )
    live_completed = _now()
    timeline["live_completed"] = live_completed
    _save_atomic(timeline_path, timeline)

    # Restrict to the selected cases; this also supports a small smoke run.
    capture_set = set(cases)
    live_set = set(live_cases)
    captures = {case_id: capture_cache[case_id] for case_id in cases}
    rows = [row for row in live_cache if row["case_id"] in live_set and row["case_id"] in capture_set]
    partial_live = live_set != capture_set
    policies = {pid: registry.snapshot(pid).to_dict() for pid in ("R0", "R1")}
    models = _study_models(registry, args.primary_model, args.fallback_model)
    measurement = {
        "cpu_method": "sum of /proc utime+stime for the selected gateway, ollama serve and its helper processes",
        "clock": "monotonic",
        "latency_method": "client perf_counter around one HTTP request",
        "warmup_requests": 6,
        "concurrency": 1,
        "capture_order": "alternating P/F by case",
        "live_order": "alternating R0/R1 by case",
        "ollama_json_mode": True,
        "live_subset": partial_live,
        "live_case_ids": live_cases,
    }
    evidence_type = "measured_acceptance" if split == "acceptance" else "development_measured"
    evidence_label = (
        "Acceptance CPU study · 120 answerable + 24 safety controls · measured local CPU"
        if split == "acceptance"
        else (
            "Development pilot · complete capture matrix + live smoke subset · measured local CPU"
            if partial_live
            else "Development pilot · 48 development cases + 24 safety controls · measured local CPU"
        )
    )
    provenance = (
        f"{split} CPU study on {socket.gethostname()}; models P={args.primary_model} F={args.fallback_model}; "
        "single-author labels; measured capture matrix and live series"
        + (" (live subset explicitly recorded)." if partial_live else ".")
    )
    review_status = (
        "Single-author acceptance study; not an independently reviewed holdout."
        if split == "acceptance"
        else "Single-author development pilot; tuning data, not a holdout."
    )
    report = build_study_bundle(
        out,
        corpus=corpus,
        captures=captures,
        live_rows=rows,
        policies=policies,
        base_policy="R0",
        candidate_policy="R1",
        evidence_type=evidence_type,
        evidence_label=evidence_label,
        evidence_role=split,
        promotion_evidence=bool(args.promotion_evidence),
        host=_host_metadata(),
        models=models,
        review={
            "reviewer_count": 1,
            "single_reviewer": True,
            "label_revision": corpus["generator_revision"],
            "adjudication": "Single-author generated labels; no second reviewer in this pilot.",
        },
        measurement=measurement,
        price_card=_price_card(registry),
        timing={
            "clock_model": "offline_additive_v1",
            "fixed_gateway_overhead_ms": 4,
            "validation_ms_per_attempt": 1,
        },
        study_id=f"{split}-cpu-pilot-{datetime.now(UTC).strftime('%Y%m%d')}",
        bundle_id=f"{split}-cpu-pilot",
        title="FallbackVerdict development CPU pilot" if split == "development" else "FallbackVerdict acceptance CPU study",
        description=(
            "Measured local CPU study evidence. Development pilot uses tuning data; no acceptance holdout claim."
            if split == "development"
            else "Measured local CPU study evidence for the acceptance split."
        ),
        provenance=provenance,
        review_status=review_status,
        seed=corpus["seed"],
        capture_series_meta={
            "order": "alternating_pf_per_case",
            "started_at": capture_started,
            "completed_at": capture_completed,
        },
        live_series_meta={
            "order": "alternating_r0_r1_per_case",
            "started_at": live_started,
            "completed_at": live_completed,
            "gateway_version": HARNESS_VERSION,
            "measurement": measurement,
            "partial": partial_live,
            "live_case_ids": live_cases,
        },
        config_profile=args.config,
    )
    print(f"Built {out} verdict={report['verdict']} reasons={report['reasons']}")
    print(f"Study incomplete: {report.get('study', {}).get('incomplete')}")
    print(f"Live base: {report.get('study', {}).get('base', {}).get('useful')} candidate: {report.get('study', {}).get('candidate', {}).get('useful')}")
    if partial_live:
        print(f"Live subset: {len(live_cases)} of {len(cases)} cases; captures remain complete.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    corpus_parser = sub.add_parser("corpus", help="Write a deterministic corpus file.")
    corpus_parser.add_argument("--split", choices=["development", "acceptance"], required=True)
    corpus_parser.add_argument("--out", required=True)
    corpus_parser.add_argument("--seed", type=int, default=None)
    corpus_parser.add_argument("--no-safety", action="store_true")

    run_parser = sub.add_parser("run", help="Run captures, live requests and assemble the bundle.")
    run_parser.add_argument("--root", default=str(ROOT))
    run_parser.add_argument("--config", default=DEFAULT_CONFIG)
    run_parser.add_argument("--split", choices=["development", "acceptance"], default="development")
    run_parser.add_argument("--out", required=True)
    run_parser.add_argument("--work-dir", required=True)
    run_parser.add_argument("--primary-model", default=DEFAULT_PRIMARY_MODEL)
    run_parser.add_argument("--fallback-model", default=DEFAULT_FALLBACK_MODEL)
    run_parser.add_argument("--ollama-pid", type=int, default=None)
    run_parser.add_argument("--port-base", type=int, default=18090)
    run_parser.add_argument("--limit", type=int, default=None, help="Limit cases for a small smoke run; do not publish the result.")
    run_parser.add_argument("--live-case-ids", help="Comma-separated subset for a documented live smoke subset; captures stay complete.")
    run_parser.add_argument("--no-safety", action="store_true")
    run_parser.add_argument("--promotion-evidence", action="store_true")
    run_parser.add_argument("--fresh", action="store_true")

    args = parser.parse_args()
    if args.command == "corpus":
        target = Path(args.out)
        path = write_corpus(args.split, target, seed=args.seed, include_safety=not args.no_safety)
        print(f"Wrote {path}")
        return 0
    args.include_safety = not args.no_safety
    return _run(args)


if __name__ == "__main__":
    raise SystemExit(main())
