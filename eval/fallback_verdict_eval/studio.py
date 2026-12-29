"""Build deterministic static-site data from the CLI's own report artifacts."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

from fallback_verdict import __version__ as HARNESS_VERSION

from fallback_verdict_eval.evidence import EvidenceBundle
from fallback_verdict_eval.explain import explain_case
from fallback_verdict_eval.regression import export_regression
from fallback_verdict_eval.replay import ReplayError, compare_bundle

EXPORT_VERSION = "1.0.0"

# One permitted setting changes at a time. The list is deliberately bounded and
# precomputed by the same engine that produces the CLI and CI verdict.
SCENARIOS: list[dict[str, Any]] = [
    {
        "id": "as_proposed",
        "label": "R1 as proposed",
        "short": "As proposed",
        "field": None,
        "value": None,
        "description": "The candidate policy exactly as configured: escalate on multiple durations.",
        "candidate_overrides": {},
    },
    {
        "id": "trigger_off",
        "label": "Disable the soft trigger",
        "short": "Trigger off",
        "field": "escalate_on_multiple_durations",
        "value": False,
        "description": "Keep every other R1 setting, but stop replacing a runtime-valid primary on multiple durations.",
        "candidate_overrides": {"escalate_on_multiple_durations": False},
    },
    {
        "id": "attempt_limit_1",
        "label": "Limit the candidate to one attempt",
        "short": "1 attempt",
        "field": "max_attempts",
        "value": 1,
        "description": "A single dispatch is permitted. A rejected primary produces an abstention instead of a rescue.",
        "candidate_overrides": {"max_attempts": 1},
    },
    {
        "id": "deadline_1100",
        "label": "Shorten the deadline to 1,100 ms",
        "short": "Deadline 1,100 ms",
        "field": "deadline_ms",
        "value": 1100,
        "description": (
            "Below the 2,000 ms fallback minimum after the finalisation reserve, so F cannot start. "
            "Recorded service times are fixture inputs, not measured latency."
        ),
        "candidate_overrides": {"deadline_ms": 1100},
    },
]


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _case_explanation(bundle: EvidenceBundle, case_id: str, bundle_display: str) -> dict[str, Any]:
    data = explain_case(
        bundle,
        case_id,
        base_policy=bundle.base_policy,
        candidate_policy=bundle.candidate_policy,
        bundle_display=bundle_display,
    )
    # The static site has no access to a shell; the shortest path is a fixture
    # download or the replay command.
    return data


def _compact_case(explanation: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
    case_id = explanation["case_id"]
    return {
        "schema_version": "1.0",
        "harness_version": HARNESS_VERSION,
        "evidence_type": explanation["evidence_type"],
        "evidence_label": explanation["evidence_label"],
        "case_id": case_id,
        "title": explanation["title"],
        "task": explanation["task"],
        "source": explanation["source"],
        "label": explanation["label"],
        "captures": explanation["policies"][report["base_policy"]]["captured"],
        "policies": explanation["policies"],
        "policy_diff": explanation["policy_diff"],
        "verdict": report["verdict"],
        "reasons": report["reasons"],
        "incomplete_reasons": report.get("incomplete_reasons", []),
        "why": explanation["why"],
        "commands": explanation["commands"],
    }


def _scenario_summary(
    base_report: dict[str, Any],
    scenario_report: dict[str, Any],
    bundle: EvidenceBundle,
) -> dict[str, Any]:
    base_id = base_report["base_policy"]
    candidate_id = base_report["candidate_policy"]
    before = base_report[candidate_id]
    after = scenario_report[candidate_id]
    affected: list[dict[str, Any]] = []
    candidate_gains: list[str] = []
    candidate_losses: list[str] = []
    for case_id in bundle.case_order:
        before_case = before["cases"][case_id]
        after_case = after["cases"][case_id]
        if before_case["outcome"] != "useful" and after_case["outcome"] == "useful":
            candidate_gains.append(case_id)
        if before_case["outcome"] == "useful" and after_case["outcome"] != "useful":
            candidate_losses.append(case_id)
        if (
            before_case["outcome"] != after_case["outcome"]
            or before_case["served_by"] != after_case["served_by"]
        ):
            affected.append(
                {
                    "case_id": case_id,
                    "critical": bool(before_case["critical"]),
                    "before": {
                        "outcome": before_case["outcome"],
                        "served_by": before_case["served_by"],
                        "answer": before_case["answer"],
                        "route_reason": before_case["route_reason"],
                        "cost_microusd": before_case["cost_microusd"],
                    },
                    "after": {
                        "outcome": after_case["outcome"],
                        "served_by": after_case["served_by"],
                        "answer": after_case["answer"],
                        "route_reason": after_case["route_reason"],
                        "cost_microusd": after_case["cost_microusd"],
                    },
                }
            )
    return {
        "verdict": scenario_report["verdict"],
        "reasons": scenario_report["reasons"],
        "incomplete_reasons": scenario_report.get("incomplete_reasons", []),
        "candidate_useful": after["useful"],
        "candidate_total": after["total"],
        "candidate_wrong": after["wrong"],
        "candidate_abstain": after["abstain"],
        "candidate_cost_microusd": after["cost_microusd"],
        "candidate_cost_per_useful_microusd": after["cost_per_useful_microusd"],
        "candidate_fallback_calls": after["fallback_calls"],
        "candidate_gains": candidate_gains,
        "candidate_losses": candidate_losses,
        "useful_delta": after["useful"] - before["useful"],
        "cost_delta_microusd": after["cost_microusd"] - before["cost_microusd"],
        "affected_case_ids": [item["case_id"] for item in affected],
        "affected_cases": affected,
        "base_useful": scenario_report[base_id]["useful"],
        "base_total": scenario_report[base_id]["total"],
    }


def build_studio_data(
    bundle: EvidenceBundle,
    out_dir: str | Path,
    *,
    bundle_display: str = "examples/four-cases",
) -> dict[str, Any]:
    """Generate studio.json, report exports, compact cases and regression files."""

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    exports_root = out / "exports" / f"v{EXPORT_VERSION}"
    if exports_root.exists():
        shutil.rmtree(exports_root)
    exports_root.mkdir(parents=True, exist_ok=True)

    base_id = bundle.base_policy
    candidate_id = bundle.candidate_policy
    report = compare_bundle(bundle)
    explanations = {
        case_id: _case_explanation(bundle, case_id, bundle_display)
        for case_id in bundle.case_order
    }

    exports: list[dict[str, Any]] = []

    def register(
        export_id: str,
        label: str,
        description: str,
        href: str,
        path: Path,
        media_type: str,
    ) -> None:
        exports.append(
            {
                "id": export_id,
                "label": label,
                "description": description,
                "href": href,
                "media_type": media_type,
                "sha256": _sha256_file(path),
                "version": EXPORT_VERSION,
            }
        )

    report_path = exports_root / f"four-cases-report-v{EXPORT_VERSION}.json"
    _write_json(report_path, report)
    register(
        "full-report",
        "Full report",
        "Both policies, every changed answer, attempts, runtime checks, costs, policy diff and verdict reasons.",
        f"data/exports/v{EXPORT_VERSION}/{report_path.name}",
        report_path,
        "application/json",
    )

    for case_id in bundle.case_order:
        compact = _compact_case(explanations[case_id], report)
        path = exports_root / f"{case_id}-case-v{EXPORT_VERSION}.json"
        _write_json(path, compact)
        register(
            f"case-{case_id}",
            f"{case_id} compact case",
            "Source lines, independent label, both captured answers, runtime checks, policy outcomes and why it matters.",
            f"data/exports/v{EXPORT_VERSION}/{path.name}",
            path,
            "application/json",
        )

    regression_dir = exports_root / f"C014-regression-v{EXPORT_VERSION}"
    export_regression(bundle, "C014", exports_root)
    # export_regression creates exports_root/C014; move it to the versioned name.
    source_dir = exports_root / "C014"
    if source_dir.exists():
        if regression_dir.exists():
            shutil.rmtree(regression_dir)
        source_dir.rename(regression_dir)
    case_path = regression_dir / "case.json"
    test_path = regression_dir / "test_C014.py"
    readme_path = regression_dir / "README.md"
    if not (case_path.is_file() and test_path.is_file() and readme_path.is_file()):
        raise ReplayError("regression export did not produce the expected files")
    register(
        "regression-fixture-C014",
        "C014 regression fixture",
        "Self-contained JSON fixture with source, captures, independent label, policy predicate and both policy snapshots.",
        f"data/exports/v{EXPORT_VERSION}/{regression_dir.name}/case.json",
        case_path,
        "application/json",
    )
    register(
        "regression-test-C014",
        "C014 regression test",
        "Generated pytest module. It passes for R0 and fails for R1 until the harmful replacement is fixed.",
        f"data/exports/v{EXPORT_VERSION}/{regression_dir.name}/test_C014.py",
        test_path,
        "text/x-python",
    )

    scenario_defs = []
    for scenario in SCENARIOS:
        overrides = scenario["candidate_overrides"]
        scenario_report = (
            report
            if not overrides
            else compare_bundle(bundle, candidate_overrides=overrides)
        )
        scenario_defs.append(
            {
                "id": scenario["id"],
                "label": scenario["label"],
                "short": scenario["short"],
                "field": scenario["field"],
                "value": scenario["value"],
                "description": scenario["description"],
                "candidate_overrides": overrides,
                "report": scenario_report,
                "summary": _scenario_summary(report, scenario_report, bundle),
            }
        )

    commands = {
        "replay": f"fv replay --bundle {bundle_display} --base {base_id} --candidate {candidate_id}",
        "verify": f"fv verify --bundle {bundle_display}",
        "explain": f"fv explain --bundle {bundle_display} --case C014",
        "export": f"fv export-test --bundle {bundle_display} --case C014 --out regressions",
        "serve": "fv serve",
    }

    data = {
        "schema_version": "1.0",
        "harness_version": HARNESS_VERSION,
        "export_version": EXPORT_VERSION,
        "bundle_id": bundle.manifest["bundle_id"],
        "title": bundle.manifest.get("title", bundle.manifest["bundle_id"]),
        "description": bundle.manifest.get("description", ""),
        "provenance": bundle.manifest.get("provenance", ""),
        "review_status": bundle.manifest.get("review_status", ""),
        "evidence_type": bundle.evidence_type,
        "evidence_label": bundle.evidence_label,
        "promotion_evidence": bundle.promotion_evidence,
        "spec_version": bundle.manifest.get("spec_version", "1.0"),
        "base_policy": base_id,
        "candidate_policy": candidate_id,
        "initial_case": "C014",
        "report": report,
        "cases": [explanations[case_id] for case_id in bundle.case_order],
        "policy_diff": report["policy_diff"],
        "policy_snapshots": {
            base_id: {
                "id": base_id,
                "digest": bundle.policy_snapshots[base_id].digest,
                "policy": bundle.policy_snapshots[base_id].policy.model_dump(mode="json"),
            },
            candidate_id: {
                "id": candidate_id,
                "digest": bundle.policy_snapshots[candidate_id].digest,
                "policy": bundle.policy_snapshots[candidate_id].policy.model_dump(mode="json"),
            },
        },
        "price_card": bundle.manifest["price_card"],
        "timing": bundle.manifest["timing"],
        "scenarios": scenario_defs,
        "controls": [
            {
                "field": "escalate_on_multiple_durations",
                "label": "Soft trigger",
                "current": True,
                "options": [
                    {"value": True, "scenario": "as_proposed", "label": "Enabled"},
                    {"value": False, "scenario": "trigger_off", "label": "Disabled"},
                ],
            },
            {
                "field": "max_attempts",
                "label": "Attempt limit",
                "current": 2,
                "options": [
                    {"value": 2, "scenario": "as_proposed", "label": "2 attempts"},
                    {"value": 1, "scenario": "attempt_limit_1", "label": "1 attempt"},
                ],
            },
            {
                "field": "deadline_ms",
                "label": "Deadline",
                "current": 30000,
                "options": [
                    {"value": 30000, "scenario": "as_proposed", "label": "30,000 ms"},
                    {"value": 1100, "scenario": "deadline_1100", "label": "1,100 ms"},
                ],
            },
        ],
        "exports": exports,
        "commands": commands,
        "command_notes": [
            "fv replay exits 1 for the expected BLOCK; this is a policy result, not a tool failure.",
            "fv verify exits 0 when checksums and the expected report are faithfully reproduced.",
            "fv export-test passes for R0 and fails for R1 until the harmful replacement is fixed.",
        ],
        "profile_status": {
            "fixture_replay": "REPRODUCED",
            "real_model_study": "NOT RUN",
            "cloud_profile": "NOT RUN",
            "usability_target": "UNTESTED",
            "software_status": "PREVIEW",
        },
        "limitations": [
            "Four authored teaching cases, not a measured holdout.",
            "Service times and prices are fixture values, not measured latency or spend.",
            "The 120-case real CPU capture study and cloud profile are NOT RUN for this preview.",
        ],
    }
    (out / "studio.json").write_text(
        json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return data


def tree_digest(out_dir: str | Path) -> dict[str, str]:
    root = Path(out_dir)
    return {
        str(path.relative_to(root)): _sha256_file(path)
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }
