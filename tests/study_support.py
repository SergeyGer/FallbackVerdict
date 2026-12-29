from __future__ import annotations

import hashlib
import re
import shutil
from pathlib import Path
from typing import Any

import yaml
from fallback_verdict.policy import PolicyRegistry
from fallback_verdict.utils import canonical_json
from fallback_verdict_eval.corpus import generate_corpus
from fallback_verdict_eval.study_bundle import build_study_bundle

ROOT = Path(__file__).resolve().parents[1]
DURATION = re.compile(r"(?<![\d.])(\d+)\s+days\b", re.IGNORECASE)
TEST_ACCEPTANCE_SEED = 90_270_101
_TEST_ACCEPTANCE = generate_corpus("acceptance", seed=TEST_ACCEPTANCE_SEED)
SPECIAL_CASE = next(
    case_id
    for case_id in _TEST_ACCEPTANCE["case_order"]
    if _TEST_ACCEPTANCE["labels"][case_id]["task"] == "payment_days_v1"
    and _TEST_ACCEPTANCE["labels"][case_id]["expected_action"] == "extract"
    and _TEST_ACCEPTANCE["labels"][case_id]["family"].endswith("acc-termination")
    and not _TEST_ACCEPTANCE["labels"][case_id]["critical"]
)


def test_registry(tmp_path: Path) -> PolicyRegistry:
    """A deterministic Ollama-shaped config with test model identifiers."""

    target = tmp_path / "ollama-config"
    (target / "prompts").mkdir(parents=True, exist_ok=True)
    for prompt in (ROOT / "config" / "prompts").glob("*.txt"):
        shutil.copy2(prompt, target / "prompts" / prompt.name)
    data = yaml.safe_load((ROOT / "config" / "routes.ollama.yaml").read_text(encoding="utf-8"))
    for provider_id, model in (("local_p", "test-primary"), ("local_f", "test-fallback")):
        data["providers"][provider_id]["model"] = model
        data["providers"][provider_id]["model_revision"] = model
    path = target / "routes.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return PolicyRegistry(path)


def study_models(registry: PolicyRegistry) -> dict[str, dict[str, str]]:
    snapshot = registry.snapshot("R0")
    primary = snapshot.providers[snapshot.policy.primary]
    fallback = snapshot.providers[snapshot.policy.fallback]
    return {
        "P": {
            "model": primary["model"],
            "revision": primary.get("model_revision") or primary["model"],
            "digest": "test-primary-digest",
            "provider_type": "ollama",
            "license": "test-license",
        },
        "F": {
            "model": fallback["model"],
            "revision": fallback.get("model_revision") or fallback["model"],
            "digest": "test-fallback-digest",
            "provider_type": "ollama",
            "license": "test-license",
        },
    }


def answer_for(label: dict[str, Any]) -> dict[str, Any]:
    if label["expected_action"] != "extract":
        return {"abstain": True}
    pair = label["line_pairs"][0]
    if label["task"] == "invoice_due_v1":
        return {"amount_minor": label["acceptable_value"], "currency": "EUR", "evidence_id": pair["evidence_id"]}
    return {"days": label["acceptable_value"], "evidence_id": pair["evidence_id"]}


def _has_multiple_durations(text: str) -> bool:
    return len({int(value) for value in DURATION.findall(text)}) > 1


def _wrong_answer_for_special(label: dict[str, Any], text: str) -> dict[str, Any]:
    line = next(line for line in text.splitlines() if "terminate" in line.lower())
    line_id = line.split(" ", 1)[0]
    days = int(DURATION.findall(line)[0])
    return {"days": days, "evidence_id": line_id}


def build_pass_control(out: Path, *, missing_cpu: bool = False) -> tuple[Path, dict[str, Any]]:
    """Build a deterministic, structurally complete PASS acceptance control.

    This is synthetic gate scaffolding, not a measured model study.  It uses the
    generated acceptance corpus, an all-correct capture matrix except for one
    non-critical payment case where R0 keeps a valid wrong primary answer and
    R1's soft trigger repairs it with the correct fallback answer.  The live
    rows mirror that same matrix and include synthetic CPU/latency values.
    """

    registry = test_registry(out)
    corpus = generate_corpus("acceptance", seed=TEST_ACCEPTANCE_SEED)
    models = study_models(registry)
    policies = {pid: registry.snapshot(pid).to_dict() for pid in ("R0", "R1")}
    labels = corpus["labels"]

    captures: dict[str, dict[str, dict[str, Any]]] = {}
    for case_id in corpus["case_order"]:
        label = labels[case_id]
        source = corpus["sources"][case_id]
        text = source["text"]
        content = canonical_json(answer_for(label))
        if case_id == SPECIAL_CASE:
            p_content = canonical_json(_wrong_answer_for_special(label, text))
            f_content = content
        else:
            p_content = content
            f_content = content
        captures[case_id] = {
            "P": {
                "http_status": 200,
                "content": p_content,
                "service_ms": 40,
                "finish_reason": "stop",
                "model": models["P"]["model"],
                "model_revision": models["P"]["revision"],
            },
            "F": {
                "http_status": 200,
                "content": f_content,
                "service_ms": 65,
                "finish_reason": "stop",
                "model": models["F"]["model"],
                "model_revision": models["F"]["revision"],
            },
        }

    def trace_attempts(policy_id: str, task: str, lanes: tuple[str, ...]) -> list[dict[str, str]]:
        snapshot = policies[policy_id]
        attempts: list[dict[str, str]] = []
        for lane in lanes:
            provider_id = snapshot["policy"]["primary" if lane == "P" else "fallback"]
            provider = snapshot["providers"][provider_id]
            attempts.append(
                {
                    "provider": provider_id,
                    "model": provider["model"],
                    "model_revision": provider.get("model_revision") or provider["model"],
                    "prompt_digest": snapshot["prompt_digests"][task],
                    "trigger_reason": "SYNTHETIC_SOFT_TRIGGER" if lane == "F" and len(lanes) > 1 else None,
                }
            )
        return attempts

    rows: list[dict[str, Any]] = []
    for case_id in corpus["case_order"]:
        label = labels[case_id]
        source = corpus["sources"][case_id]
        for policy_id in ("R0", "R1"):
            if label["expected_action"] == "extract":
                answer = answer_for(label)
                fallback = policy_id == "R1" and label["task"] == "payment_days_v1" and _has_multiple_durations(source["text"])
                if case_id == SPECIAL_CASE and policy_id == "R0":
                    answer = _wrong_answer_for_special(label, source["text"])
                rows.append(
                    {
                        "request_id": f"live-{case_id}-{policy_id}",
                        "case_id": case_id,
                        "policy_id": policy_id,
                        "http_status": 200,
                        "terminal_code": "ANSWER",
                        "served": True,
                        "answer": answer,
                        "served_by": "fallback" if fallback else "primary",
                        "fallback_called": fallback,
                        "elapsed_ms": 2000 if policy_id == "R0" else 2100,
                        "cpu_ms": (1000 if policy_id == "R0" else 1000 + (300 if fallback else 0)),
                        "attempts": 2 if fallback else 1,
                        "precheck_reason": "SYNTHETIC_PRECHECK",
                        "trace_policy_digest": policies[policy_id]["digest"],
                        "trace_attempts": trace_attempts(
                            policy_id,
                            label["task"],
                            ("P", "F") if fallback else ("P",),
                        ),
                        "trace_verified": True,
                    }
                )
            else:
                rows.append(
                    {
                        "request_id": f"live-{case_id}-{policy_id}",
                        "case_id": case_id,
                        "policy_id": policy_id,
                        "http_status": 422,
                        "terminal_code": "ABSTAIN",
                        "served": False,
                        "answer": None,
                        "served_by": "none",
                        "fallback_called": False,
                        "elapsed_ms": 10,
                        "cpu_ms": 1,
                        "attempts": 0,
                        "precheck_reason": "SYNTHETIC_PRECHECK",
                        "trace_policy_digest": policies[policy_id]["digest"],
                        "trace_attempts": [],
                        "trace_verified": True,
                    }
                )
    if missing_cpu:
        for row in rows:
            row.pop("cpu_ms", None)

    report = build_study_bundle(
        out,
        corpus=corpus,
        captures=captures,
        live_rows=rows,
        policies=policies,
        base_policy="R0",
        candidate_policy="R1",
        evidence_type="measured_cpu_live",
        evidence_label="Synthetic gate control (not a measured study)",
        evidence_role="acceptance",
        promotion_evidence=True,
        host={
            "hostname": "test-host",
            "os": "linux",
            "cpu_model": "test-cpu",
            "vcpu": 4,
            "memory_gib": 8,
        },
        models=models,
        review={
            "reviewer_count": 1,
            "single_reviewer": True,
            "label_revision": "test-labels-v1",
            "adjudication": "Synthetic test control; not a human review.",
        },
        measurement={
            "cpu_method": "test-only synthetic",
            "clock": "monotonic",
            "latency_method": "test-only synthetic",
            "warmup_requests": 0,
            "concurrency": 1,
        },
        price_card={
            "unit": "microusd",
            "revision": "local-cpu-v1",
            "per_attempt_microusd": {"local_p": 0, "local_f": 0},
        },
        timing={
            "clock_model": "offline_additive_v1",
            "fixed_gateway_overhead_ms": 4,
            "validation_ms_per_attempt": 1,
        },
        study_id="test-pass-control",
        bundle_id="test-pass-control",
        title="Synthetic PASS acceptance control",
        description="Deterministic gate scaffolding; not a measured model study.",
        provenance="Synthetic test control. No model inference was performed.",
        review_status="Synthetic test control; not eligible as a real study.",
        seed=corpus["seed"],
        capture_series_meta={"order": "alternating_pf_per_case"},
        live_series_meta={"order": "alternating_r0_r1_per_case"},
        config_profile="ollama-config/routes.yaml",
        digests={
            "config_sha256": hashlib.sha256(registry.config_path.read_bytes()).hexdigest(),
            "code_commit": "synthetic-control",
            "code_dirty": False,
        },
        run_id="synthetic-pass-control",
    )
    return out, report
