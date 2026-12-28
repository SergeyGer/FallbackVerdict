"""Compose the reviewer-facing explanation for a single changed case."""

from __future__ import annotations

from typing import Any

from fallback_verdict_eval.evidence import EvidenceBundle
from fallback_verdict_eval.replay import ReplayError, compare_bundle


def explain_case(
    bundle: EvidenceBundle,
    case_id: str,
    *,
    base_policy: str | None = None,
    candidate_policy: str | None = None,
    bundle_display: str | None = None,
) -> dict[str, Any]:
    if case_id not in bundle.case_order:
        raise ReplayError(f"case {case_id!r} is not present in bundle {bundle.manifest['bundle_id']!r}")
    base_id = base_policy or bundle.base_policy
    candidate_id = candidate_policy or bundle.candidate_policy
    report = compare_bundle(bundle, base_policy=base_id, candidate_policy=candidate_id)
    display = bundle_display or str(bundle.root)
    if report.get("missing"):
        raise ReplayError(f"cannot explain {case_id}: bundle has missing evidence {report['missing']}")
    label = bundle.labels[case_id]
    source = bundle.sources[case_id]
    # parse_source() renders each accepted line as "L<n> <text>".
    rendered = [{"id": part.split(" ", 1)[0], "text": part.split(" ", 1)[1]} for part in source["text"].splitlines()]

    policy_views: dict[str, Any] = {}
    policy_order = [base_id] if base_id == candidate_id else [base_id, candidate_id]
    for policy_id in policy_order:
        case = report[policy_id]["cases"][case_id]
        policy_views[policy_id] = {
            "outcome": case["outcome"],
            "served_by": case["served_by"],
            "answer": case["answer"],
            "terminal": case["terminal"],
            "route_reason": case["route_reason"],
            "fallback_called": case["fallback_called"],
            "fallback_reason": case["fallback_reason"],
            "cost_microusd": case["cost_microusd"],
            "elapsed_ms": case["elapsed_ms"],
            "attempts": [
                {
                    "lane": attempt["lane"],
                    "check": attempt["check"],
                    "check_codes": attempt["check_codes"],
                    "cost_microusd": attempt["cost_microusd"],
                }
                for attempt in case["attempts"]
            ],
            "captured": case["captured"],
            "response_outcomes": case["response_outcomes"],
        }

    why: list[str] = []
    captured = report[base_id]["cases"][case_id]["captured"]
    for lane in ("P", "F"):
        entry = captured.get(lane)
        if not entry:
            continue
        if entry.get("check") == "PASS" and entry.get("outcome") == "wrong":
            why.append(
                f"Lane {lane} passes the runtime check but fails the independent label: "
                f"runtime check = PASS, independent outcome = wrong. The runtime check cannot know "
                f"which obligation the question asked about."
            )
        elif entry.get("check") == "PASS" and entry.get("outcome") == "useful":
            why.append(f"Lane {lane} passes the runtime check and matches the independent label.")
        elif entry.get("check") not in {"PASS", None}:
            why.append(
                f"Lane {lane} is rejected by the runtime check with {entry.get('check')}; "
                f"independent outcome = {entry.get('outcome')}."
            )

    return {
        "case_id": case_id,
        "title": source.get("title", case_id),
        "task": source["task"],
        "evidence_type": label.get("evidence_type", bundle.evidence_type),
        "evidence_label": bundle.evidence_label,
        "source": {"lines": rendered, "render": source["text"]},
        "label": {
            "expected_action": label.get("expected_action"),
            "intended_field": label.get("intended_field"),
            "acceptable_value": label.get("acceptable_value"),
            "currency": label.get("currency"),
            "line_pairs": label.get("line_pairs", []),
            "severity": label.get("severity"),
            "critical": label.get("critical", False),
            "rationale": label.get("rationale", ""),
        },
        "policies": policy_views,
        "policy_order": policy_order,
        "policy_diff": report["policy_diff"],
        "case_diff": {
            "base_outcome": report[base_id]["cases"][case_id]["outcome"],
            "candidate_outcome": report[candidate_id]["cases"][case_id]["outcome"],
            "is_gain": case_id in report["gains"],
            "is_loss": case_id in report["losses"],
            "is_critical": bool(label.get("critical")),
        },
        "why": why,
        "verdict": report["verdict"],
        "reasons": report["reasons"],
        "incomplete_reasons": report.get("incomplete_reasons", []),
        "gains": report["gains"],
        "losses": report["losses"],
        "commands": {
            "replay": f"fv replay --bundle {display} --base {base_id} --candidate {candidate_id}",
            "explain": f"fv explain --bundle {display} --case {case_id}",
            "export": f"fv export-test --bundle {display} --case {case_id} --out regressions",
        },
    }
