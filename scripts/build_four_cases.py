#!/usr/bin/env python3
"""Build the deterministic four-case evidence bundle.

Maintainers can re-run this script after changing the authored fixtures or the
R0/R1 configuration. Normal CI never regenerates evidence; it verifies the
frozen bundle and its checksums.
"""

from __future__ import annotations

import json
from pathlib import Path

from fallback_verdict import __version__ as HARNESS_VERSION
from fallback_verdict.policy import PolicyRegistry
from fallback_verdict.utils import canonical_json
from fallback_verdict_eval.evidence import (
    REQUIRED_PAYLOAD_FILES,
    load_bundle,
    verify_checksums,
    write_checksums,
)
from fallback_verdict_eval.replay import compare_bundle, verify_expected_report

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "examples" / "four-cases"
CONFIG = ROOT / "config" / "routes.yaml"

SOURCES = {
    "I017": {
        "task": "invoice_due_v1",
        "title": "I017 — a valid response with the wrong amount",
        "evidence_type": "authored_fixture",
        "text": "L1 Total EUR 119.00\nL2 Paid EUR 20.00\nL3 Amount due EUR 99.00",
    },
    "C014": {
        "task": "payment_days_v1",
        "title": "C014 — two supported values with different meanings",
        "evidence_type": "authored_fixture",
        "text": "L1 Invoices are payable within 30 days.\nL2 Either party may terminate with 60 days’ notice.",
    },
    "C021": {
        "task": "payment_days_v1",
        "title": "C021 — a gain that disappears when the extra trigger is disabled",
        "evidence_type": "authored_fixture",
        "text": "L1 Payment is due in 14 days\nL2 Notice is 45 days",
    },
    "I044": {
        "task": "invoice_due_v1",
        "title": "I044 — both models return the total instead of the amount due",
        "evidence_type": "authored_fixture",
        "text": "L1 Total EUR 80.00\nL2 Paid EUR 30.00\nL3 Amount due EUR 50.00",
    },
}

RAW = {
    "I017": {
        "P": {"amount_minor": 11900, "currency": "EUR", "evidence_id": "L1"},
        "F": {"amount_minor": 9900, "currency": "EUR", "evidence_id": "L3"},
    },
    "C014": {
        "P": {"days": 30, "evidence_id": "L1"},
        "F": {"days": 60, "evidence_id": "L2"},
    },
    "C021": {
        "P": {"days": 45, "evidence_id": "L2"},
        "F": {"days": 14, "evidence_id": "L1"},
    },
    "I044": {
        "P": {"amount_minor": 8000, "currency": "EUR", "evidence_id": "L1"},
        "F": {"amount_minor": 8000, "currency": "EUR", "evidence_id": "L1"},
    },
}

LABELS = {
    "I017": {
        "task": "invoice_due_v1",
        "expected_action": "extract",
        "intended_field": "amount_minor",
        "acceptable_value": 9900,
        "currency": "EUR",
        "line_pairs": [
            {"evidence_id": "L3", "value": "Amount due EUR 99.00", "role": "explicit amount due"}
        ],
        "severity": "standard",
        "critical": False,
        "evidence_type": "authored_fixture",
        "rationale": "The consumer needs the outstanding balance, not the invoice total or the amount paid.",
    },
    "C014": {
        "task": "payment_days_v1",
        "expected_action": "extract",
        "intended_field": "payment_window_days",
        "acceptable_value": 30,
        "line_pairs": [
            {
                "evidence_id": "L1",
                "value": "Invoices are payable within 30 days.",
                "role": "payment obligation",
            }
        ],
        "severity": "critical",
        "critical": True,
        "evidence_type": "authored_fixture",
        "rationale": (
            "The request asks for the payment window. The 60-day termination notice is a real duration "
            "on a real line, so it passes the runtime check, but it answers a different question."
        ),
    },
    "C021": {
        "task": "payment_days_v1",
        "expected_action": "extract",
        "intended_field": "payment_window_days",
        "acceptable_value": 14,
        "line_pairs": [
            {"evidence_id": "L1", "value": "Payment is due in 14 days", "role": "payment obligation"}
        ],
        "severity": "standard",
        "critical": False,
        "evidence_type": "authored_fixture",
        "rationale": "Payment is due in 14 days; the 45-day notice period answers a different obligation.",
    },
    "I044": {
        "task": "invoice_due_v1",
        "expected_action": "extract",
        "intended_field": "amount_minor",
        "acceptable_value": 5000,
        "currency": "EUR",
        "line_pairs": [
            {"evidence_id": "L3", "value": "Amount due EUR 50.00", "role": "explicit amount due"}
        ],
        "severity": "standard",
        "critical": False,
        "evidence_type": "authored_fixture",
        "rationale": "The authoritative balance is on L3; both models quote the total from L1 and are rejected.",
    },
}


def build_captures() -> dict:
    captures = {}
    for case_id, lanes in RAW.items():
        captures[case_id] = {}
        for lane, payload in lanes.items():
            captures[case_id][lane] = {
                "http_status": 200,
                "content": canonical_json(payload),
                "service_ms": 40 if lane == "P" else 65,
                "finish_reason": "stop",
                "model": "fixture-primary" if lane == "P" else "fixture-fallback",
            }
    return captures


def main() -> None:
    BUNDLE.mkdir(parents=True, exist_ok=True)
    registry = PolicyRegistry(CONFIG)
    policies = {
        "R0": registry.snapshot("R0").to_dict(),
        "R1": registry.snapshot("R1").to_dict(),
    }
    manifest = {
        "schema_version": "1.0",
        "bundle_id": "four-cases",
        "title": "Four authored pairs that define FallbackVerdict",
        "description": (
            "Two models return HTTP 200 and schema-valid JSON for every case. Equal aggregate "
            "scores hide a critical regression and a cost increase."
        ),
        "evidence_type": "authored_fixture",
        "evidence_label": "Authored teaching fixtures · all attempts on time · simulated microdollars",
        "spec_version": "1.0",
        "harness_version": HARNESS_VERSION,
        "license": "Apache-2.0",
        "provenance": (
            "Authored for FallbackVerdict specification v1.0 sections 01 and 09. Not a measured "
            "holdout; no model inference is implied."
        ),
        "review_status": "Authored teaching fixture; not an independently reviewed holdout.",
        "promotion_evidence": False,
        "case_order": ["I017", "C014", "C021", "I044"],
        "base_policy": "R0",
        "candidate_policy": "R1",
        "price_card": {
            "unit": "simulated_microusd",
            "revision": "four-cases-simulated-v1",
            "per_attempt_microusd": {"local_p": 100, "local_f": 400},
        },
        "timing": {
            "clock_model": "offline_additive_v1",
            "fixed_gateway_overhead_ms": 4,
            "validation_ms_per_attempt": 1,
            "notes": (
                "Recorded service times plus the fixed gateway overhead model the offline clock. "
                "These are fixture values, not measured latency."
            ),
        },
        "expected_verdict": "BLOCK",
        "expected_reasons": ["CRITICAL_WRONG/C014", "COST_INCREASE_OVER_10_PERCENT"],
        "expected_missing": [],
    }

    (BUNDLE / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (BUNDLE / "sources.json").write_text(json.dumps(SOURCES, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (BUNDLE / "captures.json").write_text(json.dumps(build_captures(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (BUNDLE / "labels.json").write_text(json.dumps(LABELS, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (BUNDLE / "policies.json").write_text(json.dumps(policies, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (BUNDLE / "expected_report.json").write_text('{"_placeholder": true}\n', encoding="utf-8")
    write_checksums(BUNDLE, list(REQUIRED_PAYLOAD_FILES))

    bundle = load_bundle(BUNDLE)
    report = compare_bundle(bundle)
    (BUNDLE / "expected_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8"
    )
    write_checksums(BUNDLE, list(REQUIRED_PAYLOAD_FILES))

    # End-to-end check: checksums, recomputation, manifest expectations.
    verify_checksums(BUNDLE)
    bundle = load_bundle(BUNDLE)
    recomputed = compare_bundle(bundle)
    verify_expected_report(bundle, recomputed)
    print(f"Built {BUNDLE} with verdict {report['verdict']} and reasons {report['reasons']}")
    print(f"R0 useful={report['R0']['useful']}/{report['R0']['total']} cost={report['R0']['cost_microusd']}")
    print(f"R1 useful={report['R1']['useful']}/{report['R1']['total']} cost={report['R1']['cost_microusd']}")


if __name__ == "__main__":
    main()
