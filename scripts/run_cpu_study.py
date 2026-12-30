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
import hashlib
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
from fallback_verdict.utils import canonical_json
from fallback_verdict_eval.acceptance import (
    host_fingerprint,
    ollama_model_digests,
    validate_commitment_static,
    validate_model_binding,
    validate_review_record,
)
from fallback_verdict_eval.acceptance import sha256_file as acceptance_sha256_file
from fallback_verdict_eval.corpus import generate_corpus, write_corpus
from fallback_verdict_eval.study import corpus_sha256
from fallback_verdict_eval.study_bundle import build_study_bundle

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = "config/routes.ollama.yaml"
DEFAULT_PRIMARY_MODEL = "qwen2.5:1.5b-instruct"
DEFAULT_FALLBACK_MODEL = "qwen2.5:3b-instruct-q4_K_M"
RUNNER_REVISION = "fallback-verdict-runner-v3"
WARMUP_EXAMPLES = (
    (
        "invoice_due_v1",
        "L1 Total EUR 61.20\nL2 Paid EUR 11.20\nL3 Amount due EUR 50.00",
    ),
    (
        "payment_days_v1",
        "L1 Payment is due within 17 days.\nL2 Either party may terminate with 40 days' notice.",
    ),
)
MODEL_LICENSES = {
    "qwen2.5:0.5b-instruct": "Apache-2.0",
    "qwen2.5:1.5b-instruct": "Apache-2.0",
    "qwen2.5:3b-instruct-q4_K_M": "Apache-2.0",
    "qwen2.5:3b-instruct": "Apache-2.0",
    "qwen2.5:7b-instruct-q4_K_M": "Apache-2.0",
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


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _set_model_env(
    primary: str,
    fallback: str,
    primary_revision: str,
    fallback_revision: str,
) -> None:
    os.environ["FV_PRIMARY_MODEL"] = primary
    os.environ["FV_PRIMARY_MODEL_REVISION"] = primary_revision
    os.environ["FV_FALLBACK_MODEL"] = fallback
    os.environ["FV_FALLBACK_MODEL_REVISION"] = fallback_revision
    os.environ.setdefault("OLLAMA_BASE_URL", "http://127.0.0.1:11434")


def _ollama_model_digests(base_url: str, *models: str) -> dict[str, str]:
    """Read the actual Ollama model manifest digests for every selected tag."""

    try:
        response = httpx.get(
            f"{base_url.rstrip('/')}/api/tags",
            timeout=20.0,
            trust_env=False,
        )
        response.raise_for_status()
        entries = response.json().get("models", [])
    except (httpx.HTTPError, ValueError) as exc:
        raise SystemExit(f"cannot read Ollama model list from {base_url!r}: {exc}") from exc
    digests: dict[str, str] = {}
    for requested in models:
        found = None
        for entry in entries:
            if requested in {entry.get("name"), entry.get("model")}:
                found = entry.get("digest")
                break
        if not found:
            raise SystemExit(f"Ollama model {requested!r} was not found; pull it before the study")
        digests[requested] = str(found)
    return digests


def _git_version(repo: Path) -> tuple[str, bool]:
    try:
        head = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            text=True,
            capture_output=True,
            check=False,
            timeout=15,
        )
        status = subprocess.run(
            ["git", "-C", str(repo), "status", "--porcelain"],
            text=True,
            capture_output=True,
            check=False,
            timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "unknown", True
    if head.returncode != 0:
        return "unknown", True
    return head.stdout.strip(), bool(status.stdout.strip() if status.returncode == 0 else True)


def _conditions_digest(
    *,
    registry: PolicyRegistry,
    config_path: Path,
    config_sha256: str,
    corpus: dict[str, Any],
    corpus_digest: str,
    code_commit: str,
    code_dirty: bool,
    model_digests: dict[str, str],
    primary_revision: str,
    fallback_revision: str,
    selection: dict[str, Any] | None = None,
    acceptance_context: dict[str, Any] | None = None,
) -> str:
    payload = {
        "runner_revision": RUNNER_REVISION,
        "harness_version": HARNESS_VERSION,
        "config_profile": str(config_path.relative_to(ROOT)),
        "config_sha256": config_sha256,
        "corpus_sha256": corpus_digest,
        "generator_revision": corpus.get("generator_revision"),
        "code_commit": code_commit,
        "code_dirty": code_dirty,
        "policy_digests": {
            policy_id: registry.snapshot(policy_id).digest for policy_id in ("R0", "R1")
        },
        "prompt_digests": {
            policy_id: registry.snapshot(policy_id).prompt_digests for policy_id in ("R0", "R1")
        },
        "model_digests": model_digests,
        "primary_revision": primary_revision,
        "fallback_revision": fallback_revision,
        "selection": selection or {},
        "acceptance": acceptance_context or None,
    }
    return _sha256_bytes(canonical_json(payload).encode("utf-8"))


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


def _measured_cpu_ms(
    before: dict[int, float],
    after: dict[int, float],
    required_pids: list[int],
) -> int | None:
    """Return measured CPU milliseconds, or None when a required counter is lost.

    A real measured zero is returned as 0.  An empty or partial snapshot is not
    a zero: it is missing evidence and is recorded as ``None``.
    """

    required = set(required_pids)
    if not before or not after:
        return None
    if any(pid not in before or pid not in after for pid in required):
        return None
    return int(round(_cpu_delta(before, after) * 1000))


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


def _gateway_env(
    *,
    policy_id: str,
    port: int,
    data_dir: Path,
    primary: str,
    fallback: str,
    config_path: Path,
    primary_revision: str,
    fallback_revision: str,
) -> dict[str, str]:
    env = dict(os.environ)
    env.update(
        {
            "FV_CONFIG_FILE": str(config_path),
            "FV_ACTIVE_POLICY": policy_id,
            "FV_DATA_DIR": str(data_dir),
            "FV_API_TOKEN": STUDY_OWNER_TOKEN,
            "FV_OPERATOR_TOKEN": STUDY_OPERATOR_TOKEN,
            "FV_WORKER_ENABLED": "0",
            "FV_HOST": "127.0.0.1",
            "FV_PORT": str(port),
            "FV_PRIMARY_MODEL": primary,
            "FV_PRIMARY_MODEL_REVISION": primary_revision,
            "FV_FALLBACK_MODEL": fallback,
            "FV_FALLBACK_MODEL_REVISION": fallback_revision,
            "OLLAMA_BASE_URL": env.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
        }
    )
    return env


def _start_gateways(
    work_dir: Path,
    primary: str,
    fallback: str,
    port_base: int,
    config_path: Path,
    primary_revision: str,
    fallback_revision: str,
) -> tuple[list[subprocess.Popen], dict[str, tuple[int, int]]]:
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
                str(config_path),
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
                config_path=config_path,
                primary_revision=primary_revision,
                fallback_revision=fallback_revision,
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
    cpu_ms: int | None,
    request_id: str,
    trace_verified: bool = False,
) -> dict[str, Any]:
    answer: dict[str, Any] | None = None
    if response.status_code == 200:
        payload = response.json()
        raw_content = payload["choices"][0]["message"]["content"]
        answer = json.loads(raw_content)
    terminal_code = trace.get("terminal_code") if trace else None
    if not terminal_code:
        terminal_code = "ANSWER" if response.status_code == 200 else str(response.json().get("error", {}).get("code", "UNAVAILABLE"))
    trace_attempts = (
        [
            {
                "provider": attempt.get("provider"),
                "model": attempt.get("model"),
                "model_revision": attempt.get("model_revision"),
                "prompt_digest": attempt.get("prompt_digest"),
                "trigger_reason": attempt.get("trigger_reason"),
            }
            for attempt in trace.get("attempts", [])
        ]
        if trace is not None
        else None
    )
    fallback_called = bool(trace_attempts and len(trace_attempts) > 1)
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
        "attempts": len(trace_attempts) if trace_attempts is not None else None,
        "precheck_reason": trace.get("reason_code") if trace is not None else None,
        "trace_policy_digest": trace.get("policy_digest") if trace is not None else None,
        "trace_attempts": trace_attempts,
        "trace_verified": trace_verified,
    }


def _trace_matches(trace: dict[str, Any] | None, expected: dict[str, Any] | None, task: str) -> bool:
    if trace is None or expected is None:
        return False
    if trace.get("policy_digest") != expected.get("digest"):
        return False
    for attempt in trace.get("attempts", []):
        provider = expected.get("providers", {}).get(attempt.get("provider"))
        if provider is None:
            return False
        if attempt.get("model") != provider.get("model"):
            return False
        if attempt.get("model_revision") != (provider.get("model_revision") or provider.get("model")):
            return False
        if attempt.get("prompt_digest") != expected.get("prompt_digests", {}).get(task):
            return False
    return True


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
    config_path: Path | None = None,
    primary_revision: str | None = None,
    fallback_revision: str | None = None,
    expected_traces: dict[str, dict[str, Any]] | None = None,
    run_id: str = "test",
) -> list[dict[str, Any]]:
    existing = {(row["case_id"], row["policy_id"]) for row in cache}
    processes, ports = _start_gateways(
        work_dir,
        primary,
        fallback,
        port_base,
        config_path or ROOT / DEFAULT_CONFIG,
        primary_revision or primary,
        fallback_revision or fallback,
    )
    try:
        _wait_ready(ports)
        headers_owner = {"Authorization": f"Bearer {STUDY_OWNER_TOKEN}"}
        headers_operator = {"Authorization": f"Bearer {STUDY_OPERATOR_TOKEN}"}
        with httpx.Client(timeout=60.0, trust_env=False) as client:
            # Warm the models and gateways on examples that are NOT part of the
            # measured corpus.  The payment warm-up includes a second duration
            # so that R1's soft trigger also loads the fallback model.
            for policy_id, (_pid, port) in ports.items():
                for warm_task, warm_text in WARMUP_EXAMPLES:
                    key = f"warm-{run_id}-{policy_id}-{warm_task}-{secrets.token_hex(4)}"
                    client.post(
                        f"http://127.0.0.1:{port}/v1/chat/completions",
                        json={"model": warm_task, "messages": [{"role": "user", "content": warm_text}]},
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
                    request_id = f"req-{run_id}-{index:04d}-{case_id}-{policy_id}"
                    key = f"study-{run_id}-{index:04d}-{case_id}-{policy_id}"
                    started = time.perf_counter()
                    response = client.post(
                        f"http://127.0.0.1:{port}/v1/chat/completions",
                        json=_request_body(corpus, case_id),
                        headers={**headers_owner, "Idempotency-Key": key},
                    )
                    elapsed_ms = max(0, int(round((time.perf_counter() - started) * 1000)))
                    after = _cpu_snapshot(pids)
                    cpu_ms = _measured_cpu_ms(before, after, pids)
                    trace_id = response.headers.get("x-trace-id")
                    trace = None
                    if trace_id:
                        trace_response = client.get(
                            f"http://127.0.0.1:{port}/v1/traces/{trace_id}",
                            headers=headers_operator,
                        )
                        if trace_response.status_code == 200:
                            trace = trace_response.json()
                    expected = (expected_traces or {}).get(policy_id)
                    trace_verified = _trace_matches(
                        trace,
                        expected,
                        corpus["sources"][case_id]["task"],
                    )
                    row = _row_from_response(
                        case_id=case_id,
                        policy_id=policy_id,
                        response=response,
                        trace=trace,
                        elapsed_ms=elapsed_ms,
                        cpu_ms=cpu_ms,
                        request_id=request_id,
                        trace_verified=trace_verified,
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
            "digest": primary_provider.get("model_revision") or primary_provider["model"],
            "provider_type": primary_provider["type"],
            "license": MODEL_LICENSES.get(primary, "NOASSERTION"),
        },
        "F": {
            "model": fallback_provider["model"],
            "revision": fallback_provider.get("model_revision") or fallback_provider["model"],
            "digest": fallback_provider.get("model_revision") or fallback_provider["model"],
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


def _read_seed_file(path: Path) -> int:
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        raise SystemExit("acceptance seed file is empty")
    try:
        return int(raw, 0)
    except ValueError as exc:
        raise SystemExit("acceptance seed file must contain one integer") from exc


def _acceptance_preflight(args: argparse.Namespace, repo: Path, config_path: Path) -> dict[str, Any]:
    """Verify commitment, frozen corpus, seed, review and models before any inference.

    Static refusals (flags, hashes, review, config, host, code, thresholds) happen
    before the /api/tags metadata read.  The only Ollama call here is metadata;
    any capture/model dispatch starts after this function returns.
    """

    forbidden: list[tuple[str, Any]] = [
        ("--seed", args.seed is not None),
        ("--limit", args.limit is not None),
        ("--live-case-ids", args.live_case_ids is not None),
        ("--no-safety", not args.include_safety),
        ("--resume", bool(args.resume)),
    ]
    for name, present in forbidden:
        if present:
            raise SystemExit(f"acceptance preflight refused: {name} is not allowed for the final acceptance run")
    missing = [
        name
        for name, value in (
            ("--commitment", args.commitment),
            ("--corpus", args.corpus),
            ("--seed-file", args.seed_file),
            ("--review", args.review),
        )
        if not value
    ]
    if missing:
        raise SystemExit("acceptance preflight requires " + ", ".join(missing))
    commitment_path = Path(args.commitment).resolve()
    corpus_path = Path(args.corpus).resolve()
    seed_path = Path(args.seed_file).resolve()
    review_path = Path(args.review).resolve()
    for label, path in (
        ("commitment", commitment_path),
        ("corpus", corpus_path),
        ("seed file", seed_path),
        ("review", review_path),
    ):
        if not path.is_file():
            raise SystemExit(f"acceptance preflight: {label} does not exist: {path}")
    commitment_bytes = commitment_path.read_bytes()
    commitment = json.loads(commitment_bytes.decode("utf-8"))
    corpus = json.loads(corpus_path.read_text(encoding="utf-8"))
    review = json.loads(review_path.read_text(encoding="utf-8"))
    seed = _read_seed_file(seed_path)
    commitment_sha = _sha256_bytes(commitment_bytes)
    review_sha = acceptance_sha256_file(review_path)
    if commitment.get("purpose") != "final":
        raise SystemExit("acceptance preflight refused: commitment purpose is not final")
    if args.config != commitment.get("config_path"):
        raise SystemExit("acceptance preflight refused: --config does not match the commitment")
    if args.primary_model != commitment.get("model_tags", {}).get("P"):
        raise SystemExit("acceptance preflight refused: primary model tag does not match the commitment")
    if args.fallback_model != commitment.get("model_tags", {}).get("F"):
        raise SystemExit("acceptance preflight refused: fallback model tag does not match the commitment")
    # Policy digests bind the actual model revisions.  Set the committed
    # revision values before constructing the registry; actual /api/tags values
    # are checked immediately after the static preflight, before any dispatch.
    _set_model_env(
        args.primary_model,
        args.fallback_model,
        commitment["model_digests"]["P"],
        commitment["model_digests"]["F"],
    )
    registry = PolicyRegistry(config_path)
    errors = validate_review_record(review, corpus, commitment_sha256=commitment_sha)
    errors += validate_commitment_static(
        commitment,
        corpus,
        seed=seed,
        config_path=config_path,
        registry=registry,
        repo=repo,
        host=host_fingerprint(),
    )
    if errors:
        raise SystemExit("acceptance preflight refused: " + "; ".join(errors))
    actual_digests = ollama_model_digests(None, args.primary_model, args.fallback_model)
    binding_errors = validate_model_binding(commitment, actual_digests)
    if binding_errors:
        raise SystemExit("acceptance preflight refused: " + "; ".join(binding_errors))
    _set_model_env(args.primary_model, args.fallback_model, actual_digests[args.primary_model], actual_digests[args.fallback_model])
    return {
        "commitment": commitment,
        "commitment_sha256": commitment_sha,
        "review": review,
        "review_sha256": review_sha,
        "corpus": corpus,
        "seed": seed,
        "registry": registry,
        "primary": args.primary_model,
        "fallback": args.fallback_model,
        "digests": actual_digests,
        "acceptance_context": {
            "commitment_sha256": commitment_sha,
            "review_record_sha256": review_sha,
            "corpus_sha256": commitment["corpus_sha256"],
            "labels_sha256": commitment["labels_sha256"],
            "case_order_sha256": commitment["case_order_sha256"],
            "host": commitment["host"],
            "thresholds": commitment["thresholds"],
            "bootstrap": commitment["bootstrap"],
            "reviewer_count": review["summary"]["reviewer_count"],
            "independent_human_reviewer_count": review["summary"]["independent_human_reviewer_count"],
            "disagreements": review["summary"]["disagreements"],
            "unresolved": review["summary"]["unresolved"],
        },
    }


def _run(args: argparse.Namespace) -> int:
    repo = Path(args.root).resolve()
    config_path = (repo / args.config).resolve()
    split = args.split
    acceptance_context: dict[str, Any] | None = None
    review: dict[str, Any] | None = None
    review_sha256: str | None = None
    if split == "acceptance":
        if not args.promotion_evidence:
            raise SystemExit("the acceptance split must be explicitly marked --promotion-evidence")
        preflight = _acceptance_preflight(args, repo, config_path)
        primary = preflight["primary"]
        fallback = preflight["fallback"]
        digests_by_tag = preflight["digests"]
        registry = preflight["registry"]
        corpus = preflight["corpus"]
        review = preflight["review"]
        review_sha256 = preflight["review_sha256"]
        acceptance_context = preflight["acceptance_context"]
        cases = list(corpus["case_order"])
        live_cases = cases
    else:
        if args.promotion_evidence:
            raise SystemExit("development evidence cannot be promotion evidence")
        if args.limit is not None and args.run_id is None:
            args.run_id = f"smoke-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(3)}"
        primary = args.primary_model
        fallback = args.fallback_model
        base_url = os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
        digests_by_tag = _ollama_model_digests(base_url, primary, fallback)
        _set_model_env(primary, fallback, digests_by_tag[primary], digests_by_tag[fallback])
        registry = PolicyRegistry(config_path)
        corpus = generate_corpus(split, seed=args.seed, include_safety=args.include_safety)
        corpus = _limit_corpus(corpus, args.limit)
        cases = list(corpus["case_order"])
        live_cases = cases
    primary_revision = digests_by_tag[primary]
    fallback_revision = digests_by_tag[fallback]
    if args.live_case_ids:
        live_cases = [item.strip() for item in args.live_case_ids.split(",") if item.strip()]
        unknown = [case_id for case_id in live_cases if case_id not in cases]
        if unknown:
            raise SystemExit(f"unknown --live-case-ids: {', '.join(unknown)}")
        if not live_cases:
            raise SystemExit("--live-case-ids selected no cases")

    config_sha256 = _sha256_file(config_path)
    code_commit, code_dirty = _git_version(repo)
    corpus_digest = corpus_sha256(corpus["case_order"], corpus["sources"], corpus["labels"])
    conditions_digest = _conditions_digest(
        registry=registry,
        config_path=config_path,
        config_sha256=config_sha256,
        corpus=corpus,
        corpus_digest=corpus_digest,
        code_commit=code_commit,
        code_dirty=code_dirty,
        model_digests={"P": primary_revision, "F": fallback_revision},
        primary_revision=primary_revision,
        fallback_revision=fallback_revision,
        selection={"limit": args.limit, "live_case_ids": live_cases},
        acceptance_context=acceptance_context,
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
            raise SystemExit(
                "work directory is not empty; use a fresh run directory (cache is not reused across runs)"
            )
        if not isinstance(existing_run, dict):
            raise SystemExit("--resume requires a run.json written by the same runner")
        if existing_run.get("conditions_digest") != conditions_digest:
            raise SystemExit("--resume refused: conditions changed (config, models, prompts, data, code or selection)")
        if existing_run.get("run_id") != run_id:
            raise SystemExit("--resume refused: run_id does not match the recorded run")
    else:
        if resuming:
            raise SystemExit("--resume requires an existing run directory")
        work_dir.mkdir(parents=True, exist_ok=True)
    if not resuming:
        _save_atomic(
            run_path,
            {
                "run_id": run_id,
                "conditions_digest": conditions_digest,
                "started_at": _now(),
                "config_profile": args.config,
                "config_sha256": config_sha256,
                "corpus_sha256": corpus_digest,
                "code_commit": code_commit,
                "code_dirty": code_dirty,
                "harness_version": HARNESS_VERSION,
                "runner_revision": RUNNER_REVISION,
                "model_digests": {"P": primary_revision, "F": fallback_revision},
                "policy_digests": {
                    policy_id: registry.snapshot(policy_id).digest for policy_id in ("R0", "R1")
                },
        "acceptance": acceptance_context or None,
        "review_record_sha256": review_sha256,
            },
        )
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)

    capture_path = work_dir / "captures.json"
    live_path = work_dir / "live.json"
    timeline_path = work_dir / "timeline.json"
    capture_cache = _load_json(capture_path, {}) if resuming else {}
    live_cache = _load_json(live_path, []) if resuming else []
    timeline = _load_json(timeline_path, {}) if resuming else {}
    capture_needed = any(
        lane not in capture_cache.get(case_id, {}) for case_id in cases for lane in ("P", "F")
    )
    if capture_needed or not timeline.get("capture_started"):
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
    expected_traces = {
        policy_id: {
            "digest": registry.snapshot(policy_id).digest,
            "providers": registry.snapshot(policy_id).providers,
            "prompt_digests": registry.snapshot(policy_id).prompt_digests,
        }
        for policy_id in ("R0", "R1")
    }
    live_cache = _live_run(
        corpus=corpus,
        cases=live_cases,
        cache=live_cache,
        cache_path=live_path,
        work_dir=work_dir,
        primary=primary,
        fallback=fallback,
        ollama_pid=args.ollama_pid or _find_ollama_pid(),
        port_base=args.port_base,
        config_path=config_path,
        primary_revision=primary_revision,
        fallback_revision=fallback_revision,
        expected_traces=expected_traces,
        run_id=run_id,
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
    models = _study_models(registry, primary, fallback)
    warmup_digests = [
        {"task": task, "input_sha256": _sha256_bytes(text.encode("utf-8"))}
        for task, text in WARMUP_EXAMPLES
    ]
    measurement = {
        "cpu_method": "sum of /proc utime+stime for the selected gateway, ollama serve and its helper processes",
        "clock": "monotonic",
        "latency_method": "client perf_counter around one HTTP request",
        "warmup_requests": len(WARMUP_EXAMPLES) * 2,
        "warmup_examples": warmup_digests,
        "concurrency": 1,
        "capture_order": "alternating P/F by case",
        "live_order": "alternating R0/R1 by case",
        "ollama_json_mode": True,
        "live_subset": partial_live,
        "live_case_ids": live_cases,
        "runner_revision": RUNNER_REVISION,
    }
    evidence_type = "measured_acceptance" if split == "acceptance" else "development_measured"
    evidence_label = (
        "Acceptance CPU study · 120 answerable + 24 safety controls · measured local CPU"
        if split == "acceptance"
        else (
            "Development study · complete capture matrix + live subset · measured local CPU"
            if partial_live
            else "Development CPU study · 48 answerable + 24 safety controls · full capture and live series"
        )
    )
    if split == "acceptance":
        assert review is not None and review_sha256 is not None and acceptance_context is not None
        summary = review["summary"]
        review_meta = {
            "schema_version": review["schema_version"],
            "reviewer_count": summary["reviewer_count"],
            "single_reviewer": summary["single_reviewer"],
            "label_revision": review["label_revision"],
            "adjudication": summary["adjudication"],
            "human_reviewer_count": summary["human_reviewer_count"],
            "model_reviewer_count": summary["model_reviewer_count"],
            "independent_reviewer_count": summary["independent_reviewer_count"],
            "independent_human_reviewer_count": summary["independent_human_reviewer_count"],
            "reviewers": [
                {
                    "id": item.get("id"),
                    "type": item.get("type"),
                    "is_author": item.get("is_author"),
                    "independent_of_author": item.get("independent_of_author"),
                }
                for item in review["reviewers"]
            ],
            "protocol": review["protocol"],
            "coverage": review["coverage"],
            "approval": review["approval"],
            "review_record_sha256": review_sha256,
            "commitment_sha256": acceptance_context["commitment_sha256"],
            "disagreements": summary["disagreements"],
            "resolved": summary["resolved"],
            "unresolved": summary["unresolved"],
        }
        provenance = (
            f"{split} CPU study on {socket.gethostname()}; run={run_id}; code={code_commit[:12]}"
            f"{' (dirty)' if code_dirty else ''}; models P={primary} ({primary_revision[:19]}) "
            f"F={fallback} ({fallback_revision[:19]}); config={args.config}; "
            f"commitment={acceptance_context['commitment_sha256'][:12]}; review={review_sha256[:12]}; "
            f"labels independently reviewed by {summary['independent_reviewer_count']} reviewers "
            f"({summary['independent_human_reviewer_count']} human, {summary['model_reviewer_count']} model); "
            "measured capture matrix and live series."
        )
        review_status = (
            f"Independent label review: {summary['independent_reviewer_count']} independent reviewers "
            f"({summary['independent_human_reviewer_count']} human, {summary['model_reviewer_count']} model); "
            f"disagreements={summary['disagreements']}, resolved={summary['resolved']}, "
            f"unresolved={summary['unresolved']}; label_origin={review['protocol']['label_origin']}; "
            f"adjudication: {summary['adjudication']}"
        )
    else:
        review_meta = {
            "reviewer_count": 1,
            "single_reviewer": True,
            "label_revision": corpus["generator_revision"],
            "adjudication": "Single-author development labels; no second reviewer in this study.",
        }
        provenance = (
            f"{split} CPU study on {socket.gethostname()}; run={run_id}; code={code_commit[:12]}"
            f"{' (dirty)' if code_dirty else ''}; models P={primary} ({primary_revision[:19]}) "
            f"F={fallback} ({fallback_revision[:19]}); config={args.config}; "
            "single-author labels; measured capture matrix and live series"
            + (" (live subset explicitly recorded)." if partial_live else ".")
        )
        review_status = "Single-author development study; tuning data, not a holdout."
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
        review=review_meta,
        measurement=measurement,
        price_card=_price_card(registry),
        timing={
            "clock_model": "offline_additive_v1",
            "fixed_gateway_overhead_ms": 4,
            "validation_ms_per_attempt": 1,
        },
        study_id=f"{split}-cpu-study-{run_id}",
        bundle_id=f"{split}-cpu-study-{run_id}",
        title=(
            "FallbackVerdict acceptance CPU study"
            if split == "acceptance"
            else (
                "FallbackVerdict development CPU pilot"
                if partial_live
                else "FallbackVerdict development CPU study"
            )
        ),
        description=(
            "Measured local CPU study evidence. Development study uses tuning data; no acceptance holdout claim."
            if split == "development"
            else "Measured local CPU study evidence for the acceptance split with an independently reviewed label record; run only after the owner's separate confirmation."
        ),
        provenance=provenance,
        review_status=review_status,
        seed=corpus["seed"],
        capture_series_meta={
            "order": "alternating_pf_per_case",
            "started_at": capture_started,
            "completed_at": capture_completed,
            "run_id": run_id,
        },
        live_series_meta={
            "order": "alternating_r0_r1_per_case",
            "started_at": live_started,
            "completed_at": live_completed,
            "gateway_version": HARNESS_VERSION,
            "measurement": measurement,
            "partial": partial_live,
            "live_case_ids": live_cases,
            "run_id": run_id,
        },
        config_profile=args.config,
        digests={
            "config_sha256": config_sha256,
            "code_commit": code_commit,
            "code_dirty": code_dirty,
            **(
                {
                    "labels_sha256": acceptance_context["labels_sha256"],
                    "case_order_sha256": acceptance_context["case_order_sha256"],
                    "commitment_sha256": acceptance_context["commitment_sha256"],
                    "review_record_sha256": review_sha256,
                    "corpus_sha256": acceptance_context["corpus_sha256"],
                }
                if split == "acceptance" and acceptance_context is not None
                else {}
            ),
        },
        run_id=run_id,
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
    run_parser.add_argument("--seed", type=int, default=None, help="Development corpus seed; forbidden for the final acceptance run.")
    run_parser.add_argument("--commitment", default=None, help="Approved acceptance commitment JSON (required for acceptance).")
    run_parser.add_argument("--corpus", default=None, help="Frozen private acceptance corpus JSON (required for acceptance).")
    run_parser.add_argument("--seed-file", default=None, help="Private acceptance seed file; verified against the commitment before any model call.")
    run_parser.add_argument("--review", default=None, help="Approved independent label-review record (required for acceptance).")
    run_parser.add_argument("--run-id", default=None, help="Stable run identifier; used in request keys and cache isolation.")
    run_parser.add_argument("--resume", action="store_true", help="Continue the same run only if every condition digest matches.")
    run_parser.add_argument("--limit", type=int, default=None, help="Limit cases for a small smoke run; do not publish the result.")
    run_parser.add_argument("--live-case-ids", help="Comma-separated subset for a documented live smoke subset; captures stay complete.")
    run_parser.add_argument("--no-safety", action="store_true")
    run_parser.add_argument("--promotion-evidence", action="store_true")
    run_parser.add_argument("--fresh", action="store_true", help="Start a new run; a non-empty work directory is still refused.")

    args = parser.parse_args()
    if args.command == "corpus":
        if args.split == "acceptance" and args.seed is None:
            raise SystemExit("the acceptance split requires an explicit --seed; the final seed is not a public default")
        target = Path(args.out)
        path = write_corpus(args.split, target, seed=args.seed, include_safety=not args.no_safety)
        print(f"Wrote {path}")
        return 0
    args.include_safety = not args.no_safety
    return _run(args)


if __name__ == "__main__":
    raise SystemExit(main())
