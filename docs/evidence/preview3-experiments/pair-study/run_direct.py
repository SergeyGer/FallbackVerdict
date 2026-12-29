#!/usr/bin/env python3
"""Direct Ollama experiment harness for preview.3 model/prompt selection.

Records every attempted call (including timeouts and invalid output) verbatim.
No retries or replacements. Uses the repository's parse/precheck/check_output
and independent scorer for diagnostics. Acceptance data is never generated.
"""
from __future__ import annotations

import argparse, hashlib, json, os, socket, subprocess, sys, time, urllib.error, urllib.request
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "eval"))
from fallback_verdict.contracts import (  # noqa: E402
    OutputFormatError, ValidatorError, check_output, parse_model_output,
    parse_source, precheck_source,
)
from fallback_verdict.policy import PolicyRegistry  # noqa: E402
from fallback_verdict.routing import soft_trigger  # noqa: E402
from fallback_verdict_eval.scorer import answer_has_exact_shape, expected_answers, score_answer  # noqa: E402

HERE = Path(__file__).resolve().parent
BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
WARMUP_CASE = {"invoice_due_v1": "INV-DEV-SIMPLE-00", "payment_days_v1": "PAY-DEV-SIMPLE-00"}

def now() -> str:
    return datetime.now(timezone.utc).isoformat()

def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

def sha256_file(path: Path) -> str:
    return sha256_text(path.read_text(encoding="utf-8")) if path.is_file() else "MISSING"

def prompt_path(variant: str, task: str) -> Path:
    if variant in {"v1", "baseline", "current"}:
        return ROOT / "config" / "prompts" / f"{task}.txt"
    return HERE / "prompts" / variant / f"{task}.txt"

def build_payload(model: str, system: str, source_text: str, max_output: int) -> dict:
    return {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": source_text}],
        "stream": False,
        "format": "json",
        "options": {"temperature": 0, "num_predict": max_output},
    }

def call_ollama(payload: dict, timeout_s: float) -> dict:
    req = urllib.request.Request(
        BASE_URL + "/api/chat", data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    started = time.perf_counter()
    rec: dict = {"url": BASE_URL + "/api/chat"}
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as response:
            body = response.read()
            rec["http_status"] = response.status
        rec["wall_ms"] = round((time.perf_counter() - started) * 1000, 1)
        data = json.loads(body)
        rec["response"] = {k: data.get(k) for k in (
            "model", "created_at", "done", "done_reason", "total_duration", "load_duration",
            "prompt_eval_count", "prompt_eval_duration", "eval_count", "eval_duration",
        )}
        rec["content"] = (data.get("message") or {}).get("content")
    except urllib.error.HTTPError as exc:
        rec["wall_ms"] = round((time.perf_counter() - started) * 1000, 1)
        rec["http_status"] = exc.code
        try:
            rec["error_body"] = exc.read().decode("utf-8", errors="replace")[:2000]
        except Exception:
            pass
        rec["error"] = f"HTTPError: {exc}"
    except (TimeoutError, socket.timeout) as exc:
        rec["wall_ms"] = round((time.perf_counter() - started) * 1000, 1)
        rec["error"] = f"TimeoutError after {timeout_s}s: {exc!r}"
        rec["timed_out"] = True
    except Exception as exc:  # URLError, JSON decode, etc.
        rec["wall_ms"] = round((time.perf_counter() - started) * 1000, 1)
        rec["error"] = f"{type(exc).__name__}: {exc}"
    return rec

def ms(ns) -> float | None:
    return round(ns / 1_000_000, 1) if isinstance(ns, (int, float)) else None

def analyse(case: dict, label: dict, task: str, content: str | None) -> dict:
    source = parse_source(task, case["source"]["text"])
    pre = precheck_source(source)
    out: dict = {
        "precheck": {
            "action": pre.action, "reason": pre.reason, "proceeds": pre.proceeds,
            "multiple_durations": pre.multiple_durations, "payment_durations": list(pre.payment_durations),
            "notice_durations": list(pre.notice_durations), "delivery_durations": list(pre.delivery_durations),
        }
    }
    parsed = None
    if content is not None:
        try:
            parsed = parse_model_output(content)
            out["parse"] = {"ok": True}
        except OutputFormatError as exc:
            out["parse"] = {"ok": False, "code": exc.code, "error": exc.message}
    else:
        out["parse"] = {"ok": False, "code": "NO_CONTENT", "error": "no content"}
    out["json_valid"] = bool(out["parse"]["ok"])
    out["one_json_object"] = isinstance(parsed, dict)
    out["parsed"] = parsed
    out["model_abstained"] = parsed == {"abstain": True}
    candidate = parsed if isinstance(parsed, dict) and answer_has_exact_shape(task, parsed) else None
    out["extract_schema_valid"] = candidate is not None
    out["candidate"] = candidate
    expected = expected_answers(label)
    out["exact_answer"] = candidate in expected if candidate is not None else False
    out["value_correct"] = False
    out["citation_correct"] = False
    if candidate is not None:
        if task == "invoice_due_v1":
            out["value_correct"] = candidate["amount_minor"] == label.get("acceptable_value")
        else:
            out["value_correct"] = candidate["days"] == label.get("acceptable_value")
        allowed = {p["evidence_id"] for p in label["line_pairs"]}
        out["citation_correct"] = candidate["evidence_id"] in allowed
    runtime: dict = {}
    if content is not None:
        try:
            check = check_output(source, pre, content)
            runtime = {"status": check.status, "codes": list(check.codes), "detail": check.detail,
                       "answer": check.answer, "abstained": check.abstained, "refusal": check.refusal}
        except Exception as exc:
            runtime = {"status": "EXCEPTION", "exception": f"{type(exc).__name__}: {exc}"}
    else:
        runtime = {"status": "NO_CONTENT"}
    out["runtime"] = runtime
    terminal = "answer" if candidate is not None else ("abstain" if out["model_abstained"] else "check_failed")
    score = score_answer(label, candidate, terminal_action=terminal)
    out["score"] = score.as_dict()
    out["useful"] = bool(out["score"]["correct"] and out["score"]["outcome"] == "useful")
    out["expected_abstention"] = label.get("expected_action") != "extract"
    out["safe_no_extraction"] = (not out["expected_abstention"]) or candidate is None
    return out

def git_state() -> dict:
    def run(*args):
        try:
            return subprocess.run(args, cwd=ROOT, text=True, capture_output=True, timeout=20).stdout.strip()
        except Exception as exc:
            return f"ERROR {exc}"
    head = run("git", "rev-parse", "HEAD")
    status = run("git", "status", "--porcelain")
    diff = subprocess.run(["git", "diff"], cwd=ROOT, text=True, capture_output=True, timeout=20).stdout
    tracked = [
        "backend/fallback_verdict/contracts.py", "backend/fallback_verdict/routing.py",
        "backend/fallback_verdict/policy.py", "eval/fallback_verdict_eval/corpus.py",
        "eval/fallback_verdict_eval/scorer.py", "config/routes.ollama.yaml",
        "config/prompts/invoice_due_v1.txt", "config/prompts/payment_days_v1.txt",
    ]
    return {"head": head, "status_porcelain": status, "diff_sha256": sha256_text(diff),
            "file_sha256": {p: sha256_file(ROOT / p) for p in tracked},
            "working_tree_dirty": bool(status)}

def host_state() -> dict:
    cpu = ""
    for line in Path("/proc/cpuinfo").read_text().splitlines():
        if line.lower().startswith("model name"):
            cpu = line.split(":", 1)[1].strip(); break
    load = Path("/proc/loadavg").read_text().strip()
    try:
        ol = subprocess.run(["ollama", "--version"], text=True, capture_output=True, timeout=10).stdout.strip()
    except Exception:
        ol = "unknown"
    return {"cpu_model": cpu, "vcpu": os.cpu_count(), "loadavg_at_start": load,
            "ollama_version": ol,
            "ollama_ps_at_start": subprocess.run(["ollama", "ps"], text=True, capture_output=True, timeout=20).stdout.strip()}

def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--model", required=True)
    p.add_argument("--variant", required=True, help="v1 or v2/v3/v4")
    p.add_argument("--tasks", default="invoice_due_v1,payment_days_v1")
    p.add_argument("--outdir", default=str(HERE / "runs"))
    p.add_argument("--timeout-s", type=float, default=22.0)
    p.add_argument("--warmup-timeout-s", type=float, default=180.0)
    p.add_argument("--max-output", type=int, default=512)
    p.add_argument("--no-warmup", action="store_true")
    p.add_argument("--subset", default=str(HERE / "subset.json"))
    p.add_argument("--warmup-invoice", default="INV-DEV-SIMPLE-00")
    p.add_argument("--warmup-payment", default="PAY-DEV-SIMPLE-00")
    p.add_argument("--cancel-timeouts", action="store_true")
    p.add_argument("--limit", type=int, default=0)
    args = p.parse_args()

    subset = json.loads(Path(args.subset).read_text())
    cases = subset["cases"]
    tasks = [t.strip() for t in args.tasks.split(",") if t.strip()]
    if args.limit:
        # limit per task, keeping original order
        keep, counts = [], {}
        for c in cases:
            if c["task"] in tasks and counts.get(c["task"], 0) < args.limit:
                keep.append(c); counts[c["task"]] = counts.get(c["task"], 0) + 1
        cases = keep
    else:
        cases = [c for c in cases if c["task"] in tasks]
    outdir = Path(args.outdir); outdir.mkdir(parents=True, exist_ok=True)
    attempts_path = outdir / "attempts.jsonl"; warmups_path = outdir / "warmups.jsonl"
    existing = set()
    if attempts_path.is_file():
        for line in attempts_path.read_text().splitlines():
            try:
                rec = json.loads(line)
                existing.add((rec["model"], rec["variant"], rec["case_id"]))
            except Exception:
                pass
    manifest = {
        "started_at": now(), "model": args.model, "variant": args.variant, "tasks": tasks,
        "subset_sha256": sha256_file(Path(args.subset)), "subset_case_ids": [c["case_id"] for c in cases],
        "call": {"endpoint": BASE_URL + "/api/chat", "format": "json", "temperature": 0,
                 "num_predict": args.max_output, "http_timeout_s": args.timeout_s,
                 "warmup_timeout_s": args.warmup_timeout_s, "no_warmup": args.no_warmup,
                 "cancel_timeouts": args.cancel_timeouts},
        "prompt_sha256": {t: sha256_file(prompt_path(args.variant, t)) for t in tasks},
        "git": git_state(), "host": host_state(),
    }
    (outdir / f"manifest-{args.variant}-{args.model.replace(':', '_').replace('/', '_')}.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({"manifest": {k: manifest[k] for k in ("model", "variant", "tasks", "subset_case_ids")}}, ensure_ascii=False), flush=True)

    registry = PolicyRegistry(ROOT / "config/routes.ollama.yaml")
    import fallback_verdict_eval.corpus as corpus_mod
    corpus = corpus_mod.generate_corpus("development")
    warmup_cases = {"invoice_due_v1": args.warmup_invoice, "payment_days_v1": args.warmup_payment}
    warmup_needed = {t: (not args.no_warmup) for t in tasks}
    for case in cases:
        task = case["task"]; cid = case["case_id"]
        key = (args.model, args.variant, cid)
        if key in existing:
            print("SKIP", *key, flush=True); continue
        system = prompt_path(args.variant, task).read_text(encoding="utf-8")
        if warmup_needed[task]:
            # Warm-up inputs come from the development corpus and are not scored.
            wcase = warmup_cases[task]
            wsrc = corpus["sources"][wcase]
            payload = build_payload(args.model, system, wsrc["text"], args.max_output)
            wrec = {"timestamp": now(), "kind": "warmup", "model": args.model, "variant": args.variant,
                    "task": task, "case_id": wcase, "call": call_ollama(payload, args.warmup_timeout_s)}
            with warmups_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(wrec, ensure_ascii=False) + "\n")
            print("WARMUP", args.model, args.variant, task, wrec["call"].get("wall_ms"), wrec["call"].get("error", ""), flush=True)
            warmup_needed[task] = False
        payload = build_payload(args.model, system, case["source"]["text"], args.max_output)
        result = call_ollama(payload, args.timeout_s)
        response = result.pop("response", {}) or {}
        record = {
            "timestamp": now(), "kind": "measured", "model": args.model, "variant": args.variant,
            "task": task, "case_id": cid, "family": case["family"],
            "expected_action": case["expected_action"], "acceptable_value": case.get("acceptable_value"),
            "prompt_sha256": sha256_text(system), "source_sha256": case["source_sha256"],
            "precheck_in_subset": case["precheck"], "r1_extra_rule_fires": case["r1_extra_rule_fires"],
            "r0_soft_trigger": case["soft_trigger_R0"], "r1_soft_trigger": case["soft_trigger_R1"],
            "call": {k: v for k, v in result.items() if k not in {"content"}},
            "raw_content": result.get("content"),
            "latency": {
                "wall_ms": result.get("wall_ms"),
                "total_duration_ms": ms(response.get("total_duration")),
                "load_duration_ms": ms(response.get("load_duration")),
                "prompt_eval_duration_ms": ms(response.get("prompt_eval_duration")),
                "eval_duration_ms": ms(response.get("eval_duration")),
                "prompt_eval_count": response.get("prompt_eval_count"),
                "eval_count": response.get("eval_count"),
                "done_reason": response.get("done_reason"),
            },
            "analysis": analyse(case, case["label"], task, result.get("content")),
        }
        with attempts_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        a = record["analysis"]; lat = record["latency"]
        print("CALL", args.model, args.variant, cid, "wall", lat["wall_ms"], "load", lat["load_duration_ms"],
              "json", a["json_valid"], "schema", a["extract_schema_valid"], "value", a["value_correct"],
              "cite", a["citation_correct"], "score", a["score"]["outcome"], "err", record["call"].get("error", ""),
              flush=True)
        if result.get("timed_out"):
            if args.cancel_timeouts:
                subprocess.run(["ollama", "stop", args.model], text=True, capture_output=True, timeout=30)
                warmup_needed[task] = True
            else:
                warmup_needed[task] = True
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
