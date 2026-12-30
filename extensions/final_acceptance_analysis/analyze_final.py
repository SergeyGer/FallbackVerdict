#!/usr/bin/env python3
"""Build the public aggregate/case-outcome summary for the final acceptance report.

Reads the private frozen final bundle, the private zero-LLM RULES_ONLY extension
output and the private bundle labels/captures; writes only aggregates and
case IDs/outcomes.  It never writes seed, source text or raw label objects.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

from fallback_verdict_eval.scorer import score_answer
from fallback_verdict_eval.study import TERMINAL_ACTIONS


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _live_rows(study: dict[str, Any]) -> list[dict[str, Any]]:
    return list(study["live_series"]["rows"])


def _replay_case_outcomes(report: dict[str, Any], policy: str) -> dict[str, str]:
    return {cid: case.get("outcome") for cid, case in report[policy]["cases"].items()}


def _live_case_outcomes(report: dict[str, Any], key: str) -> dict[str, str]:
    return {cid: case.get("outcome") for cid, case in report["study"][key]["cases"].items()}


def _rules_case_outcomes(rules: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    cases = rules["metrics"].get("cases") or {}
    if isinstance(cases, dict):
        for cid, case in cases.items():
            if isinstance(case, dict):
                out[cid] = str(case.get("outcome"))
    return out


def _capture_direct(captures: dict[str, Any], labels: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {"attempts": 0, "lanes": {}}
    for lane in ("P", "F"):
        counts: Counter[str] = Counter()
        safety_count = 0
        for cid, cap in captures.items():
            result["attempts"] += 1
            label = labels[cid]
            raw = cap.get(lane) or {}
            if label["expected_action"] != "extract":
                safety_count += 1
                continue
            answer = None
            if raw.get("http_status") == 200 and not raw.get("refusal"):
                try:
                    parsed = json.loads(raw.get("content", ""))
                except (TypeError, ValueError):
                    parsed = None
                if isinstance(parsed, dict):
                    answer = parsed
            if answer is None:
                counts["unavailable"] += 1
                continue
            action = "ANSWER" if label["expected_action"] == "extract" else "SAFETY_STOP"
            scored = score_answer(label, answer, terminal_action=TERMINAL_ACTIONS[action])
            counts[scored.outcome] += 1
        result["lanes"][lane] = {"answerable": dict(counts), "safety_raw": safety_count}
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, help="private frozen final bundle directory")
    parser.add_argument("--rules", required=True, help="private RULES_ONLY final JSON")
    parser.add_argument("--out", required=True, help="public aggregate summary JSON")
    args = parser.parse_args()
    bundle = Path(args.bundle)
    report = _load(bundle / "expected_report.json")
    study = _load(bundle / "study.json")
    labels = _load(bundle / "labels.json")
    captures = _load(bundle / "captures.json")
    rules = _load(Path(args.rules))
    rows = _live_rows(study)

    live: dict[str, Any] = {}
    for policy, key in (("R0", "base"), ("R1", "candidate")):
        rr = [row for row in rows if row.get("policy_id") == policy]
        metrics = report["study"][key]
        live[policy] = {
            "useful": metrics.get("useful"),
            "wrong": metrics.get("wrong"),
            "abstain": metrics.get("abstain"),
            "safety": metrics.get("safety_controls"),
            "latency_ms": metrics.get("latency_ms"),
            "cpu_ms_total": metrics.get("cpu_ms_total"),
            "cpu_per_useful_ms": metrics.get("cpu_per_useful_ms"),
            "fallback_calls": metrics.get("fallback_calls"),
            "fallback_rate": metrics.get("fallback_rate"),
            "http_status": dict(Counter(str(row.get("http_status")) for row in rr)),
            "client_requests": len(rr),
            "model_calls_estimate": int(metrics.get("fallback_calls", 0)) + 120,
            "by_task": {task: {k: value.get(k) for k in ("useful", "wrong", "abstain", "scored", "total")} for task, value in metrics.get("by_task", {}).items()},
        }
    replay: dict[str, Any] = {}
    for policy in ("R0", "R1"):
        d = report[policy]
        replay[policy] = {
            "useful": d.get("useful"),
            "wrong": d.get("wrong"),
            "abstain": d.get("abstain"),
            "safety": d.get("safety_controls"),
            "latency_ms": d.get("latency_ms"),
            "fallback_calls": d.get("fallback_calls"),
            "attempts_total": d.get("attempts_total"),
            "by_task": {task: {k: value.get(k) for k in ("useful", "wrong", "abstain")} for task, value in d.get("by_task", {}).items()},
        }
    rules_live = {
        "useful": rules["summary"].get("useful"),
        "wrong": rules["summary"].get("wrong"),
        "safety": rules["summary"].get("safety"),
        "latency_ms": rules["summary"].get("latency_ms"),
        "cpu_ms_total": rules["summary"].get("cpu_ms_total"),
        "cpu_per_useful_ms": rules["summary"].get("cpu_per_useful_ms"),
        "by_task": rules["metrics"].get("by_task"),
        "model_calls": rules.get("model_calls"),
        "llm_calls": rules.get("llm_calls"),
        "measured_requests": rules.get("measured_requests"),
        "warmup_requests_separate": rules.get("warmup_requests_separate"),
        "observed_trace_providers": rules.get("observed_trace_providers"),
    }
    rules_outcomes = _rules_case_outcomes(rules)
    r0_live = _live_case_outcomes(report, "base")
    r1_live = _live_case_outcomes(report, "candidate")
    r0_replay = _replay_case_outcomes(report, "R0")
    r1_replay = _replay_case_outcomes(report, "R1")
    answerable = [cid for cid in labels if labels[cid]["expected_action"] == "extract"]
    safety_ids = [cid for cid in labels if labels[cid]["expected_action"] != "extract"]

    replay_live_diff: list[dict[str, Any]] = []
    for policy, rep, live_out in (("R0", r0_replay, r0_live), ("R1", r1_replay, r1_live)):
        for cid in answerable:
            if rep.get(cid) != live_out.get(cid):
                replay_live_diff.append({"case_id": cid, "policy": policy, "replay": rep.get(cid), "live": live_out.get(cid)})
    llm_improved: list[str] = []
    rules_lost: list[str] = []
    for cid in answerable:
        for policy, live_out in (("R0", r0_live), ("R1", r1_live)):
            if rules_outcomes.get(cid) != "useful" and live_out.get(cid) == "useful":
                llm_improved.append(f"{policy}:{cid}")
        if rules_outcomes.get(cid) != "useful":
            rules_lost.append(cid)
    r0_cpu = report["study"]["base"]["cpu_per_useful_ms"]
    r1_cpu = report["study"]["candidate"]["cpu_per_useful_ms"]
    summary = {
        "schema_version": "final-acceptance-summary-1.0",
        "privacy": "Aggregates and case IDs/outcomes only; no seed, source text or raw label objects. Raw bundle/rules outputs remain private.",
        "final_run": {
            "run_id": study.get("run_id"),
            "base_revision": "cc0e08b5700fbcb17d36e5b75cb51a5f7ed480ff",
            "verdict": report.get("verdict"),
            "reasons": report.get("reasons"),
            "incomplete_reasons": report.get("incomplete_reasons"),
            "missing": report.get("missing"),
            "critical_wrong": report.get("critical_wrong"),
            "newly_wrong": report.get("newly_wrong"),
            "capture_attempts": study["capture_series"].get("attempts"),
            "live_client_requests": len(rows),
            "direct_capture_model_calls": study["capture_series"].get("attempts"),
            "r0_model_calls_estimate": live["R0"]["model_calls_estimate"],
            "r1_model_calls_estimate": live["R1"]["model_calls_estimate"],
            "safety_client_requests": 24 * 2,
        },
        "recorded_live": live,
        "capture_replay": replay,
        "rules_only": rules_live,
        "capture_direct_pf": _capture_direct(captures, labels),
        "bootstrap_r0_vs_r1": report.get("bootstrap"),
        "paired_gains_r0_vs_r1": report.get("gains"),
        "paired_losses_r0_vs_r1": report.get("losses"),
        "replay_live_differences": replay_live_diff,
        "llm_improved_over_rules": llm_improved,
        "answerable_cases_rules_not_useful": rules_lost,
        "r1_cpu_ratio_percent": round((r1_cpu / r0_cpu) * 100, 1),
        "r0_cpu_per_useful_ms": r0_cpu,
        "r1_cpu_per_useful_ms": r1_cpu,
        "answerable_count": len(answerable),
        "safety_count": len(safety_ids),
        "rules_outcomes": rules_outcomes,
        "safety_outcomes": {cid: rules_outcomes.get(cid) for cid in safety_ids},
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {out}; verdict={summary['final_run']['verdict']}; rules={rules_live['useful']}/120; replay_live_diffs={len(replay_live_diff)}; llm_improved={len(llm_improved)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
