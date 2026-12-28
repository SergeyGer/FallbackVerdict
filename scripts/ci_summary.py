#!/usr/bin/env python3
"""Render a report JSON as a GitHub job summary and a Markdown table."""

from __future__ import annotations

import json
import sys
from pathlib import Path


def render(report: dict) -> str:
    base_id = report["base_policy"]
    candidate_id = report["candidate_policy"]
    base = report[base_id]
    candidate = report[candidate_id]
    lines = [
        f"## FallbackVerdict comparison — {report['verdict']}",
        "",
        f"**Evidence:** `{report['evidence_type']}` · {report['evidence_label']}",
        "",
        f"**Policy change:** {', '.join(c['field'] for c in report['policy_diff']) or 'none'}",
        "",
        f"**Blocking reasons:** {', '.join(report['reasons']) or 'none'}",
        "",
    ]
    if report.get("incomplete_reasons"):
        lines.append(f"**Incomplete evidence:** {', '.join(report['incomplete_reasons'])}")
        lines.append("")
    lines.extend(
        [
            "| Policy | Useful | Total | Wrong | Abstain | Cost (µ$) | Cost/useful (µ$) | Fallback calls |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
            f"| {base_id} | {base['useful']} | {base['total']} | {base['wrong']} | {base['abstain']} | {base['cost_microusd']} | {base['cost_per_useful_microusd']} | {base['fallback_calls']} |",
            f"| {candidate_id} | {candidate['useful']} | {candidate['total']} | {candidate['wrong']} | {candidate['abstain']} | {candidate['cost_microusd']} | {candidate['cost_per_useful_microusd']} | {candidate['fallback_calls']} |",
            "",
            f"**Gains:** {', '.join(report['gains']) or 'none'} · **Losses:** {', '.join(report['losses']) or 'none'} · **Newly wrong:** {', '.join(report['newly_wrong']) or 'none'}",
            "",
            "| Case | Task | Critical | R0 outcome | R1 outcome | R0 cost | R1 cost |",
            "| --- | --- | --- | --- | --- | ---: | ---: |",
        ]
    )
    for case_id in base["cases"]:
        b = base["cases"][case_id]
        c = candidate["cases"][case_id]
        lines.append(
            f"| {case_id} | {b['task']} | {'yes' if c['critical'] else 'no'} | {b['outcome']} | {c['outcome']} | {b['cost_microusd']} | {c['cost_microusd']} |"
        )
    lines.extend(
        [
            "",
            "Replay exit code: **1** (expected BLOCK) · Verification: **0** for a faithful reproduction.",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: ci_summary.py REPORT.json", file=sys.stderr)
        return 2
    report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    print(render(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
