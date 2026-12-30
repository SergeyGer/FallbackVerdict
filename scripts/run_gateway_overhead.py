#!/usr/bin/env python3
"""Section 13 gateway-overhead benchmark with the worker on and off.

Run under the 4 vCPU / 8 GiB limit, for example:

  systemd-run --scope --quiet -p CPUQuota=400% -p MemoryMax=8G -p MemorySwapMax=0 \
    --unit=fv-overhead-$(date +%s) bash -lc \
    'cd /root/projects/FallbackVerdict && .venv/bin/python scripts/run_gateway_overhead.py \
      --config config/routes.gateway-overhead.yaml --out docs/evidence/gateway-overhead/<run> \
      --worker-modes online,offline --warmups 100 --requests 1000 --concurrency 8'

The fixture adapter returns immediately (model time 0).  The client POST latency is
therefore gateway overhead excluding model time; validation is timed around the
real independent checker inside the gateway test process.  Raw samples are kept
for warm-up and timed phases; summary percentiles use timed rows only.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import os
import platform
import secrets
import signal
import socket
import sqlite3
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from fallback_verdict.contracts import check_output, parse_source, precheck_source

ROOT = Path(__file__).resolve().parents[1]
CONFIG = "config/routes.gateway-overhead.yaml"
FIXTURE = "examples/gateway-overhead"
SOURCE_ID = "OVH-001"
TASK = "invoice_due_v1"
VALIDATION_GATE_MS = 50.0
GATEWAY_GATE_MS = 100.0


def _now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _nearest_rank(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    rank = math.ceil(percentile / 100.0 * len(ordered))
    return ordered[max(1, rank) - 1]


def _summary(values: list[float]) -> dict[str, float | None]:
    return {
        "n": len(values),
        "p50": _nearest_rank(values, 50),
        "p95": _nearest_rank(values, 95),
        "p99": _nearest_rank(values, 99),
        "max": max(values) if values else None,
    }


def _classify(status_code: int, payload: dict[str, Any] | None) -> tuple[bool, str, str]:
    if status_code != 200 or not isinstance(payload, dict):
        code = None
        if isinstance(payload, dict):
            code = (payload.get("error") or {}).get("code") if isinstance(payload.get("error"), dict) else None
        return False, "ERROR", str(code or f"HTTP_{status_code}")
    return True, "PASS", "ANSWER"


def _cgroup() -> dict[str, Any]:
    details: dict[str, Any] = {}
    try:
        cgroup = Path("/proc/self/cgroup").read_text(encoding="utf-8").strip().splitlines()[-1]
        relative = cgroup.split(":", 2)[2]
        root = Path("/sys/fs/cgroup") / relative.lstrip("/")
        for name in ("cpu.max", "memory.max", "memory.swap.max", "cpuset.cpus.effective"):
            target = root / name
            if target.is_file():
                details[name] = target.read_text(encoding="utf-8").strip()
        details["cgroup"] = cgroup
    except (OSError, IndexError):
        details["cgroup"] = "unavailable"
    allowed = None
    try:
        for line in Path("/proc/self/status").read_text(encoding="utf-8").splitlines():
            if line.startswith("Cpus_allowed_list:"):
                allowed = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    details["cpus_allowed_list"] = allowed
    return details


def _environment(argv: list[str]) -> dict[str, Any]:
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True, capture_output=True, check=False).stdout.strip()
    status = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain"], text=True, capture_output=True, check=False).stdout.strip()
    cpu_model = "unknown"
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines():
            if line.lower().startswith("model name"):
                cpu_model = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    return {
        "commit": commit,
        "dirty": bool(status),
        "argv": argv,
        "run_started_at": _now(),
        "hostname": socket.gethostname(),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "cpu_model": cpu_model,
        "nproc": os.cpu_count(),
        "memory_total_bytes": int(Path("/proc/meminfo").read_text().split()[1]) * 1024 if Path("/proc/meminfo").is_file() else None,
        "limits": _cgroup(),
        "config": CONFIG,
        "config_sha256": _sha256_bytes((ROOT / CONFIG).read_bytes()),
        "fixture_source_id": SOURCE_ID,
        "fixture_source_sha256": _sha256_bytes(json.loads((ROOT / FIXTURE / "sources.json").read_text())[SOURCE_ID]["text"].encode()),
        "httpx": httpx.__version__,
        "model_time_ms": 0,
    }


async def _wait_ready(client: httpx.AsyncClient, base: str, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            response = await client.get(f"{base}/health/ready")
            if response.status_code == 200:
                return
        except httpx.HTTPError:
            pass
        await asyncio.sleep(0.05)
    raise SystemExit("gateway did not become ready")


def _validation_samples(out: Path, mode: str, requests: int) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    source_text = json.loads((ROOT / FIXTURE / "sources.json").read_text(encoding="utf-8"))[SOURCE_ID]["text"]
    source = parse_source(TASK, source_text)
    precheck = precheck_source(source)
    raw_answer = '{"amount_minor":9900,"currency":"EUR","evidence_id":"L3"}'
    samples: list[dict[str, Any]] = []
    for seq in range(requests):
        started = time.perf_counter()
        check = check_output(source, precheck, raw_answer)
        elapsed = round((time.perf_counter() - started) * 1000, 3)
        if not check.valid:
            raise SystemExit("validation benchmark answer is invalid")
        samples.append({"run_id": "validation", "mode": mode, "seq": seq, "validation_ms": elapsed, "source_sha256": _sha256_bytes(source_text.encode("utf-8")), "answer_sha256": _sha256_bytes(raw_answer.encode("utf-8"))})
    path = out / f"validation-samples-{mode}.jsonl"
    path.write_text("".join(json.dumps(item, sort_keys=True) + "\n" for item in samples), encoding="utf-8")
    return _summary([item["validation_ms"] for item in samples]), samples


def _outbox_counts(data_dir: Path) -> dict[str, int]:
    path = data_dir / "fallback-verdict.sqlite3"
    if not path.is_file():
        return {"total": 0, "delivered": 0, "quarantined": 0, "pending": 0}
    with sqlite3.connect(path) as connection:
        row = connection.execute(
            "SELECT COUNT(*), SUM(CASE WHEN delivered_at IS NOT NULL THEN 1 ELSE 0 END), "
            "SUM(CASE WHEN quarantined_at IS NOT NULL THEN 1 ELSE 0 END) FROM outbox"
        ).fetchone()
    total = int(row[0] or 0)
    delivered = int(row[1] or 0)
    quarantined = int(row[2] or 0)
    return {"total": total, "delivered": delivered, "quarantined": quarantined, "pending": total - delivered - quarantined}


async def _wait_outbox_drain(data_dir: Path, timeout: float = 15.0) -> dict[str, int]:
    deadline = time.monotonic() + timeout
    counts = _outbox_counts(data_dir)
    while time.monotonic() < deadline and counts["pending"] > 0:
        await asyncio.sleep(0.2)
        counts = _outbox_counts(data_dir)
    return counts


async def _run_mode(args: argparse.Namespace, mode: str, environment: dict[str, Any]) -> dict[str, Any]:
    out = Path(args.out).resolve()
    data_dir = out / f"data-{mode}"
    if data_dir.exists():
        raise SystemExit(f"data directory exists; use a fresh run: {data_dir}")
    data_dir.mkdir(parents=True)
    log_path = out / f"server-{mode}.log"
    base = f"http://127.0.0.1:{args.port_base + (0 if mode == 'online' else 1)}"
    token = "overhead-owner-" + secrets.token_hex(16)
    server_env = {
        **os.environ,
        "FV_CONFIG_FILE": str(ROOT / args.config),
        "FV_DATA_DIR": str(data_dir),
        "FV_HOST": "127.0.0.1",
        "FV_PORT": base.rsplit(":", 1)[1],
        "FV_API_TOKEN": token,
        "FV_OPERATOR_TOKEN": "overhead-operator-" + secrets.token_hex(16),
        "FV_WORKER_ENABLED": "true" if mode == "online" else "false",
        "FV_OUTBOX_POLL_MS": "100",
        "OLLAMA_BASE_URL": os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11436"),
    }
    handle = log_path.open("wb")
    server = subprocess.Popen(
        [sys.executable, "scripts/overhead_server.py"],
        cwd=ROOT,
        env=server_env,
        stdout=handle,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    source = json.loads((ROOT / FIXTURE / "sources.json").read_text(encoding="utf-8"))[SOURCE_ID]["text"]
    assert len(source.encode("utf-8")) == 2048
    headers_base = {"Authorization": f"Bearer {token}"}
    raw: list[dict[str, Any]] = []
    validation, validation_raw = _validation_samples(out, mode, args.requests)
    outbox = {"total": 0, "delivered": 0, "quarantined": 0, "pending": 0}
    try:
        limits = httpx.Limits(max_connections=args.concurrency, max_keepalive_connections=args.concurrency)
        async with httpx.AsyncClient(timeout=30.0, limits=limits, trust_env=False) as client:
            await _wait_ready(client, base)
            for phase, count in (("warmup", args.warmups), ("timed", args.requests)):
                semaphore = asyncio.Semaphore(args.concurrency)

                async def one(
                    seq: int,
                    current_phase: str = phase,
                    current_semaphore: asyncio.Semaphore = semaphore,
                ) -> None:
                    key = f"overhead-{args.run_id}-{mode}-{current_phase}-{seq:05d}"
                    body = {"model": TASK, "messages": [{"role": "user", "content": source}]}
                    async with current_semaphore:
                        started = time.perf_counter()
                        recorded = _now()
                        response = None
                        try:
                            response = await client.post(
                                f"{base}/v1/chat/completions",
                                json=body,
                                headers={**headers_base, "Idempotency-Key": key},
                            )
                            gateway_ms = round((time.perf_counter() - started) * 1000, 3)
                            payload = response.json() if response.headers.get("content-type", "").startswith("application/json") else None
                            ok, check, terminal = _classify(response.status_code, payload)
                            validation_header = response.headers.get("x-fv-validation-ms")
                            validation_ms = float(validation_header) if validation_header is not None else None
                            error = None if ok else f"HTTP_{response.status_code}"
                        except Exception as exc:  # noqa: BLE001 - benchmark records every failure class
                            gateway_ms = round((time.perf_counter() - started) * 1000, 3)
                            ok, check, terminal, validation_ms = False, "ERROR", "ERROR", None
                            error = type(exc).__name__
                        raw.append(
                            {
                                "run_id": args.run_id,
                                "mode": mode,
                                "phase": current_phase,
                                "seq": seq,
                                "input_sha256": _sha256_bytes(source.encode("utf-8")),
                                "input_bytes": len(source.encode("utf-8")),
                                "idempotency_key_sha256": _sha256_bytes(key.encode("utf-8")),
                                "http_status": response.status_code if response is not None else None,
                                "terminal_code": terminal,
                                "check": check,
                                "validation_ms": validation_ms,
                                "gateway_ms": gateway_ms,
                                "model_ms": 0,
                                "error": error,
                                "trace_id": response.headers.get("x-trace-id") if response is not None else None,
                                "started_at": recorded,
                            }
                        )

                await asyncio.gather(*(one(seq) for seq in range(count)))
            if mode == "online":
                outbox = await _wait_outbox_drain(data_dir)
            else:
                outbox = _outbox_counts(data_dir)
    finally:
        server.send_signal(signal.SIGTERM)
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
        handle.close()
        if mode == "online":
            outbox = _outbox_counts(data_dir)
    raw_path = out / f"raw-samples-{mode}.jsonl"
    raw_path.write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in raw), encoding="utf-8")
    timed = [row for row in raw if row["phase"] == "timed"]
    successful = [row for row in timed if row["error"] is None]
    errors = [row for row in timed if row["error"] is not None]
    gateway = _summary([row["gateway_ms"] for row in successful])
    gates = {
        "validation_p95_le_50ms": bool(validation["p95"] is not None and validation["p95"] <= VALIDATION_GATE_MS),
        "gateway_p95_le_100ms": bool(gateway["p95"] is not None and gateway["p95"] <= GATEWAY_GATE_MS),
        "zero_errors": len(errors) == 0,
    }
    return {
        "mode": mode,
        "worker_enabled": mode == "online",
        "warmups": args.warmups,
        "requests": args.requests,
        "concurrency": args.concurrency,
        "raw_file": str(raw_path.relative_to(out)),
        "validation_file": f"validation-samples-{mode}.jsonl",
        "validation_samples": len(validation_raw),
        "timed": {"n": len(timed), "errors": len(errors), "error_rate": len(errors) / len(timed) if timed else None},
        "warmup_errors": sum(1 for row in raw if row["phase"] == "warmup" and row["error"] is not None),
        "validation_ms": validation,
        "gateway_ms": gateway,
        "model_ms": 0,
        "gates": gates,
        "all_gates_passed": all(gates.values()),
        "outbox": outbox,
        "server_log": str(log_path.relative_to(out)),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=CONFIG)
    parser.add_argument("--out", required=True)
    parser.add_argument("--worker-modes", default="online,offline")
    parser.add_argument("--warmups", type=int, default=100)
    parser.add_argument("--requests", type=int, default=1000)
    parser.add_argument("--concurrency", type=int, default=8)
    parser.add_argument("--port-base", type=int, default=18200)
    parser.add_argument("--run-id", default=None)
    args = parser.parse_args()
    if args.warmups < 1 or args.requests < 1 or args.concurrency < 1:
        raise SystemExit("warmups, requests and concurrency must be positive")
    args.run_id = args.run_id or f"overhead-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}"
    if not all(character.isalnum() or character in "._-" for character in args.run_id):
        raise SystemExit("--run-id may contain only letters, digits, '.', '_' and '-'")
    modes = [item.strip() for item in args.worker_modes.split(",") if item.strip()]
    if set(modes) - {"online", "offline"} or not modes:
        raise SystemExit("--worker-modes must be online, offline or both")
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    environment = _environment(sys.argv)
    (out / "environment.json").write_text(json.dumps(environment, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    results = [asyncio.run(_run_mode(args, mode, environment)) for mode in modes]
    summary = {
        "schema_version": "gateway-overhead-1.0",
        "run_id": args.run_id,
        "generated_at": _now(),
        "section": "technical specification 13 gateway overhead",
        "config": args.config,
        "fixture": FIXTURE,
        "input_bytes": 2048,
        "environment": environment,
        "modes": {result["mode"]: result for result in results},
        "all_gates_passed": all(result["all_gates_passed"] for result in results),
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"run_id": args.run_id, "all_gates_passed": summary["all_gates_passed"], "modes": {result["mode"]: {"validation_ms": result["validation_ms"], "gateway_ms": result["gateway_ms"], "timed": result["timed"], "outbox": result["outbox"]} for result in results}}, indent=1))
    return 0 if summary["all_gates_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
