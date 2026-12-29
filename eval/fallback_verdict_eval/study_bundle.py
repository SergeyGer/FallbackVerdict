"""Assemble a measured CPU/live evidence bundle from a corpus and measurements.

The builder never manufactures measurements.  Callers must supply the capture
matrix, the live request rows, host details and model identities.  The builder
adds frozen labels, computed identifiers, a study manifest, checksums and the
deterministic expected report.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fallback_verdict import __version__ as HARNESS_VERSION

from fallback_verdict_eval.evidence import (
    OPTIONAL_STUDY_FILE,
    REQUIRED_PAYLOAD_FILES,
    load_bundle,
    verify_checksums,
    write_checksums,
)
from fallback_verdict_eval.replay import compare_bundle, verify_expected_report
from fallback_verdict_eval.study import (
    ACCEPTANCE_THRESHOLDS,
    STUDY_COST_UNIT,
    STUDY_PROFILE,
    STUDY_SCHEMA_VERSION,
    corpus_sha256,
    input_digest,
    label_digest,
)


class StudyBundleError(ValueError):
    pass


def _answerable_ids(corpus: dict[str, Any]) -> list[str]:
    return [
        case_id
        for case_id in corpus["case_order"]
        if corpus["labels"][case_id]["expected_action"] == "extract"
    ]


def _safety_ids(corpus: dict[str, Any]) -> list[str]:
    return [
        case_id
        for case_id in corpus["case_order"]
        if corpus["labels"][case_id]["expected_action"] != "extract"
    ]


def build_study_manifest(
    *,
    corpus: dict[str, Any],
    study_id: str,
    evidence_role: str,
    host: dict[str, Any],
    models: dict[str, Any],
    review: dict[str, Any],
    measurement: dict[str, Any],
    capture_series: dict[str, Any],
    live_rows: list[dict[str, Any]],
    live_series_meta: dict[str, Any] | None = None,
    provenance: str = "",
    config_profile: str | None = None,
    digests: dict[str, Any] | None = None,
    run_id: str | None = None,
) -> dict[str, Any]:
    answerable = _answerable_ids(corpus)
    safety = _safety_ids(corpus)
    split = {
        "answerable": len(answerable),
        "safety": len(safety),
        "tasks": {
            task: {
                "answerable": sum(corpus["labels"][cid]["task"] == task for cid in answerable),
                "safety": sum(corpus["labels"][cid]["task"] == task for cid in safety),
            }
            for task in ("invoice_due_v1", "payment_days_v1")
        },
    }
    live_meta = dict(live_series_meta or {})
    live_meta.update(
        {
            "kind": "paired_live_requests",
            "order": "alternating_r0_r1_per_case",
            "inputs": len(corpus["case_order"]),
            "requests": len(live_rows),
            "answerable_requests": 2 * len(answerable),
            "safety_requests": 2 * len(safety),
            "rows": live_rows,
        }
    )
    study: dict[str, Any] = {
        "schema_version": STUDY_SCHEMA_VERSION,
        "study_id": study_id,
        "evidence_role": evidence_role,
        "profile": STUDY_PROFILE,
        "cost_unit": STUDY_COST_UNIT,
        "description": provenance or "Measured local CPU study evidence.",
        "host": host,
        "models": models,
        "review": review,
        "measurement": measurement,
        "thresholds": dict(ACCEPTANCE_THRESHOLDS),
        "split": split,
        "capture_series": capture_series,
        "live_series": live_meta,
    }
    if provenance:
        study["provenance"] = provenance
    if config_profile:
        study["config_profile"] = config_profile
    if digests is not None:
        study["digests"] = digests
    if run_id is not None:
        study["run_id"] = run_id
    return study


def enrich_live_rows(corpus: dict[str, Any], rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Attach frozen input and label identifiers to measured live rows."""

    enriched: list[dict[str, Any]] = []
    for row in rows:
        case_id = row.get("case_id")
        if case_id not in corpus["labels"]:
            raise StudyBundleError(f"live row references unknown case {case_id!r}")
        source = corpus["sources"][case_id]
        label = corpus["labels"][case_id]
        copy = dict(row)
        copy["input_digest"] = input_digest(source["task"], source["text"])
        copy["label_digest"] = label_digest(label)
        enriched.append(copy)
    return enriched


def build_study_bundle(
    out: str | Path,
    *,
    corpus: dict[str, Any],
    captures: dict[str, dict[str, dict[str, Any]]],
    live_rows: list[dict[str, Any]],
    policies: dict[str, dict[str, Any]],
    base_policy: str,
    candidate_policy: str,
    evidence_type: str,
    evidence_label: str,
    evidence_role: str,
    promotion_evidence: bool,
    host: dict[str, Any],
    models: dict[str, Any],
    review: dict[str, Any],
    measurement: dict[str, Any],
    price_card: dict[str, Any],
    timing: dict[str, Any],
    study_id: str,
    bundle_id: str,
    title: str,
    description: str,
    provenance: str,
    review_status: str,
    seed: int | None = None,
    capture_series_meta: dict[str, Any] | None = None,
    live_series_meta: dict[str, Any] | None = None,
    config_profile: str | None = None,
    digests: dict[str, Any] | None = None,
    run_id: str | None = None,
) -> dict[str, Any]:
    target = Path(out)
    target.mkdir(parents=True, exist_ok=True)
    sources = {
        cid: dict(corpus["sources"][cid], evidence_type=evidence_type)
        for cid in corpus["case_order"]
    }
    # Labels remain byte-for-byte the frozen corpus labels so their digests
    # match the live rows.  The manifest carries the bundle evidence type.
    labels = {cid: dict(corpus["labels"][cid]) for cid in corpus["case_order"]}
    rows = enrich_live_rows(corpus, live_rows)
    capture_meta = dict(capture_series_meta or {})
    capture_meta.update(
        {
            "kind": "paired_capture_matrix",
            "order": "alternating_pf_per_case",
            "inputs": len(corpus["case_order"]),
            "attempts": 2 * len(corpus["case_order"]),
        }
    )
    computed_digests = {
        "config_sha256": (digests or {}).get("config_sha256", ""),
        "corpus_sha256": corpus_sha256(corpus["case_order"], corpus["sources"], corpus["labels"]),
        "code_commit": (digests or {}).get("code_commit", ""),
        "code_dirty": bool((digests or {}).get("code_dirty", False)),
        "harness_version": HARNESS_VERSION,
        "model_digests": {
            lane: (models.get(lane, {}) or {}).get("digest") for lane in ("P", "F")
        },
        "prompt_digests": {
            policy_id: policies[policy_id].get("prompt_digests", {})
            for policy_id in (base_policy, candidate_policy)
        },
    }
    study = build_study_manifest(
        corpus=corpus,
        study_id=study_id,
        evidence_role=evidence_role,
        host=host,
        models=models,
        review=review,
        measurement=measurement,
        capture_series=capture_meta,
        live_rows=rows,
        live_series_meta=live_series_meta,
        provenance=provenance,
        config_profile=config_profile,
        digests=computed_digests,
        run_id=run_id,
    )
    manifest: dict[str, Any] = {
        "schema_version": "1.0",
        "bundle_id": bundle_id,
        "title": title,
        "description": description,
        "evidence_type": evidence_type,
        "evidence_label": evidence_label,
        "spec_version": "1.0",
        "harness_version": __import__("fallback_verdict").__version__,
        "license": "Apache-2.0",
        "provenance": provenance,
        "review_status": review_status,
        "promotion_evidence": promotion_evidence,
        "case_order": list(corpus["case_order"]),
        "base_policy": base_policy,
        "candidate_policy": candidate_policy,
        "price_card": price_card,
        "timing": timing,
        "study_file": OPTIONAL_STUDY_FILE,
        "expected_verdict": "INCONCLUSIVE",
        "expected_missing": [],
    }
    if seed is not None:
        manifest["corpus_seed"] = seed
        manifest["generator_revision"] = corpus.get("generator_revision")
    (target / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (target / "sources.json").write_text(
        json.dumps(sources, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (target / "labels.json").write_text(
        json.dumps(labels, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (target / "captures.json").write_text(
        json.dumps(captures, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (target / "policies.json").write_text(
        json.dumps(policies, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (target / "study.json").write_text(
        json.dumps(study, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (target / "expected_report.json").write_text('{"_placeholder": true}\n', encoding="utf-8", newline="\n")
    payloads = [*REQUIRED_PAYLOAD_FILES, OPTIONAL_STUDY_FILE]
    write_checksums(target, payloads)
    bundle = load_bundle(target)
    report = compare_bundle(bundle)
    manifest["expected_verdict"] = report["verdict"]
    manifest["expected_reasons"] = report["reasons"]
    manifest["expected_missing"] = report["missing"]
    (target / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (target / "expected_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    write_checksums(target, payloads)
    verify_checksums(target)
    bundle = load_bundle(target)
    recomputed = compare_bundle(bundle)
    verify_expected_report(bundle, recomputed)
    return report
