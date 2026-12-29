#!/usr/bin/env python3
"""Compare R0 and R1 live routes and replay outcomes for a development study."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from fallback_verdict_eval.evidence import load_bundle
from fallback_verdict_eval.replay import compare_bundle
from fallback_verdict_eval.scorer import score_answer
from fallback_verdict_eval.study import TERMINAL_ACTIONS

SOFT = "SOFT_TRIGGER_MULTIPLE_DURATIONS"


def _capture_answer(capture: dict[str, Any]) -> dict[str, Any] | None:
    if capture.get("http_status") != 200 or capture.get("refusal"):
        return None
    try:
        value = json.loads(capture.get("content", ""))
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _soft_trigger(row: dict[str, Any]) -> bool:
    return any(
        attempt.get("trigger_reason") == SOFT for attempt in (row.get("trace_attempts") or [])
    )


def _case_soft_trigger(case: dict[str, Any]) -> bool:
    return any(attempt.get("trigger_reason") == SOFT for attempt in case.get("attempts", []))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", default="examples/study/development-preview3")
    parser.add_argument("--out", default="examples/study/development-preview3-route-analysis.json")
    args = parser.parse_args()
    bundle = load_bundle(Path(args.bundle))
    report = compare_bundle(bundle)
    study = bundle.study
    assert study is not None
    labels = bundle.labels
    answerable = [cid for cid in bundle.case_order if labels[cid]["expected_action"] == "extract"]
    live: dict[str, dict[str, dict[str, Any]]] = {"R0": {}, "R1": {}}
    for row in study["live_series"]["rows"]:
        if row["case_id"] in answerable:
            live[row["policy_id"]][row["case_id"]] = row
    for policy_id, key in (("R0", "base"), ("R1", "candidate")):
        live_cases = report["study"][key]["cases"]
        for cid in answerable:
            live[policy_id][cid]["useful"] = bool(live_cases[cid]["useful"])
            live[policy_id][cid]["outcome"] = live_cases[cid].get("outcome")
    capture = {
        "R0": {cid: report["R0"]["cases"][cid] for cid in answerable},
        "R1": {cid: report["R1"]["cases"][cid] for cid in answerable},
    }

    primary_content_correct: list[str] = []
    primary_content_wrong: list[str] = []
    for cid in answerable:
        answer = _capture_answer(bundle.captures[cid]["P"])
        scored = score_answer(labels[cid], answer, terminal_action=TERMINAL_ACTIONS["ANSWER"])
        if scored.outcome == "useful":
            primary_content_correct.append(cid)
        elif scored.outcome == "wrong":
            primary_content_wrong.append(cid)
    primary_served = [cid for cid in answerable if capture["R0"][cid].get("served_by") == "P"]
    primary_correct_served = [
        cid
        for cid in primary_served
        if capture["R0"][cid].get("outcome") == "useful"
    ]
    both_called = [cid for cid in answerable if capture["R0"][cid].get("fallback_called")]

    r1_soft_capture = [cid for cid in answerable if _case_soft_trigger(capture["R1"][cid])]
    r1_extra_only_capture = [
        cid
        for cid in r1_soft_capture
        if not capture["R0"][cid].get("fallback_called")
    ]
    # The live trace API does not expose the soft-trigger reason, so the live
    # extra-rule count is the policy-level fallback delta: R1 fell back where R0
    # did not.  The capture replay has the explicit soft-trigger reason.
    r1_soft_live = [cid for cid in answerable if _soft_trigger(live["R1"][cid])]
    r1_extra_only_live = [
        cid
        for cid in answerable
        if live["R1"][cid].get("fallback_called") and not live["R0"][cid].get("fallback_called")
    ]
    r1_soft_but_r0_fallback_live = [
        cid
        for cid in answerable
        if live["R1"][cid].get("fallback_called") and live["R0"][cid].get("fallback_called")
    ]

    live_route_changes = [
        cid
        for cid in answerable
        if live["R0"][cid].get("fallback_called") != live["R1"][cid].get("fallback_called")
        or live["R0"][cid].get("served_by") != live["R1"][cid].get("served_by")
        or live["R0"][cid].get("terminal_code") != live["R1"][cid].get("terminal_code")
    ]
    capture_route_changes = [
        cid
        for cid in answerable
        if capture["R0"][cid].get("fallback_called") != capture["R1"][cid].get("fallback_called")
        or capture["R0"][cid].get("served_by") != capture["R1"][cid].get("served_by")
        or capture["R0"][cid].get("terminal") != capture["R1"][cid].get("terminal")
    ]
    live_gains = [cid for cid in answerable if live["R1"][cid]["useful"] and not live["R0"][cid]["useful"]]
    live_losses = [cid for cid in answerable if live["R0"][cid]["useful"] and not live["R1"][cid]["useful"]]
    capture_gains = [cid for cid in answerable if capture["R1"][cid].get("outcome") == "useful" and capture["R0"][cid].get("outcome") != "useful"]
    capture_losses = [cid for cid in answerable if capture["R0"][cid].get("outcome") == "useful" and capture["R1"][cid].get("outcome") != "useful"]

    replay_vs_live: dict[str, dict[str, Any]] = {}
    for policy_id, key in (("R0", "base"), ("R1", "candidate")):
        live_cases = report["study"][key]["cases"]
        differences = []
        for cid in answerable:
            replay_useful = capture[policy_id][cid].get("outcome") == "useful"
            live_useful = bool(live_cases[cid]["useful"])
            if replay_useful != live_useful:
                differences.append(
                    {
                        "case_id": cid,
                        "replay_useful": replay_useful,
                        "live_useful": live_useful,
                        "replay_outcome": capture[policy_id][cid].get("outcome"),
                        "live_outcome": live_cases[cid].get("outcome"),
                    }
                )
        replay_vs_live[policy_id] = {
            "replay_useful": sum(capture[policy_id][cid].get("outcome") == "useful" for cid in answerable),
            "live_useful": sum(bool(live_cases[cid]["useful"]) for cid in answerable),
            "difference_cases": differences,
        }

    output = {
        "schema_version": "route-analysis-1.0",
        "bundle_id": bundle.manifest["bundle_id"],
        "run_id": study.get("run_id"),
        "answerable_cases": len(answerable),
        "primary": {
            "content_correct_capture": len(primary_content_correct),
            "content_wrong_capture": len(primary_content_wrong),
            "served_capture": len(primary_served),
            "served_correct_capture": len(primary_correct_served),
            "r0_both_models_called_capture": len(both_called),
        },
        "r1_extra_rule": {
            "soft_trigger_capture": len(r1_soft_capture),
            "soft_trigger_only_capture": len(r1_extra_only_capture),
            "soft_trigger_live_trace_exposed": len(r1_soft_live),
            "r1_fallback_beyond_r0_live": len(r1_extra_only_live),
            "r1_fallback_with_r0_fallback_live": len(r1_soft_but_r0_fallback_live),
            "r1_fallback_beyond_r0_cases_live": r1_extra_only_live,
            "r1_fallback_with_r0_fallback_cases_live": r1_soft_but_r0_fallback_live,
            "note": "Live trace attempts do not expose trigger_reason; live extra-rule count is R1 fallback minus R0 fallback. Capture replay uses the explicit SOFT_TRIGGER_MULTIPLE_DURATIONS reason.",
        },
        "routes": {
            "live_route_changes": len(live_route_changes),
            "capture_route_changes": len(capture_route_changes),
            "live_cases": live_route_changes,
            "capture_cases": capture_route_changes,
        },
        "outcomes": {
            "live_gains": live_gains,
            "live_losses": live_losses,
            "capture_gains": capture_gains,
            "capture_losses": capture_losses,
            "live_reported_gains": report.get("gains", []),
            "live_reported_losses": report.get("losses", []),
        },
        "replay_vs_live": replay_vs_live,
        "notes": [
            "primary.content_correct_capture counts the P capture content against the label, regardless of runtime dispatch.",
            "primary.served_correct_capture counts R0 replay cases served_by=P with a useful outcome.",
            "soft_trigger_only counts cases where R1's extra rule fired although R0 did not fall back.",
            "gains/losses use the effective useful field (correct, timely, served).",
        ],
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(output, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(output, indent=2, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
