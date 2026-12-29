"""Measured CPU/live study evidence, provenance checks and acceptance gates.

The four-case fixture is a teaching bundle.  A promotion claim requires a real
CPU study: a capture matrix plus a separate live-request series, pinned local
models, a declared host, frozen thresholds and input identifiers.  This module
validates that evidence and applies the section 10 gates.  It never invokes a
provider and never accepts a synthetic summary as measured evidence.

The independent scorer remains in :mod:`fallback_verdict_eval.scorer`; this
module consumes labels and answers through that scorer only.
"""

from __future__ import annotations

from typing import Any

from fallback_verdict import __version__ as HARNESS_VERSION
from fallback_verdict.utils import canonical_json, sha256_bytes

from fallback_verdict_eval.metrics import latency_summary
from fallback_verdict_eval.scorer import (
    answer_has_exact_shape,
    score_answer,
)

STUDY_SCHEMA_VERSION = "1.1"
STUDY_PROFILE = "cpu_live_v1"
STUDY_COST_UNIT = "cpu_ms"
TASKS = ("invoice_due_v1", "payment_days_v1")

# These are the protected thresholds.  A study manifest records them for
# provenance, but the gate reads these constants from protected base code.
ACCEPTANCE_THRESHOLDS: dict[str, Any] = {
    "min_useful_per_task": 54,
    "max_latency_p95_ms": 30_000,
    "max_latency_ratio_percent": 110,
    "max_cpu_per_useful_ratio_percent": 110,
    "min_benefit_useful": 1,
    "min_benefit_cpu_reduction_percent": 5,
}
DEVELOPMENT_COUNTS = {"answerable": 48, "answerable_per_task": 24, "safety": 24, "safety_per_task": 12}
ACCEPTANCE_COUNTS = {
    "answerable": 120,
    "answerable_per_task": 60,
    "safety": 24,
    "safety_per_task": 12,
    "critical": 24,
    "strata_per_task": 6,
    "cases_per_stratum": 10,
    "critical_per_stratum": 2,
}

TERMINAL_ACTIONS = {
    "ANSWER": "answer",
    "ABSTAIN": "abstain",
    "SAFETY_STOP": "refuse",
    "CHECK_FAILED": "check_failed",
    "UNAVAILABLE": "unavailable",
    "DEADLINE_EXCEEDED": "deadline_exceeded",
    "VALIDATOR_ERROR": "validator_error",
}


class StudyError(ValueError):
    """The study evidence is structurally invalid or internally incompatible."""


def input_digest(task: str, text: str) -> str:
    """Stable identifier for the exact task input used by both data series."""

    return sha256_bytes((canonical_json({"task": task, "text": text}) + "\n").encode("utf-8"))


def label_digest(label: dict[str, Any]) -> str:
    return sha256_bytes((canonical_json(label) + "\n").encode("utf-8"))


def corpus_sha256(case_order: list[str], sources: dict[str, dict[str, Any]], labels: dict[str, dict[str, Any]]) -> str:
    """Stable digest of the frozen inputs and labels used by a study."""

    payload = {
        "case_order": list(case_order),
        "sources": {
            case_id: {"task": sources[case_id]["task"], "text": sources[case_id]["text"]}
            for case_id in case_order
        },
        "labels": {case_id: labels[case_id] for case_id in case_order},
    }
    return sha256_bytes(canonical_json(payload).encode("utf-8"))


def _mapping(value: Any, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise StudyError(f"{name} must be an object")
    return value


def _list(value: Any, name: str) -> list[Any]:
    if not isinstance(value, list):
        raise StudyError(f"{name} must be a list")
    return value


def _text(value: Any, name: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str) or (not value and not allow_empty):
        raise StudyError(f"{name} must be a non-empty string")
    return value


def _integer(value: Any, name: str, *, minimum: int = 0) -> int:
    if type(value) is not int or value < minimum:
        raise StudyError(f"{name} must be an integer >= {minimum}")
    return value


def _boolean(value: Any, name: str) -> bool:
    if type(value) is not bool:
        raise StudyError(f"{name} must be a boolean")
    return value


def _answerable(label: dict[str, Any]) -> bool:
    return label.get("expected_action") == "extract"


def _safety(label: dict[str, Any]) -> bool:
    return not _answerable(label)


def _dataset_counts(labels: dict[str, dict[str, Any]]) -> dict[str, Any]:
    answerable = [cid for cid, label in labels.items() if _answerable(label)]
    safety = [cid for cid, label in labels.items() if _safety(label)]
    return {
        "answerable": len(answerable),
        "safety": len(safety),
        "answerable_per_task": {
            task: sum(labels[cid].get("task") == task for cid in answerable) for task in TASKS
        },
        "safety_per_task": {
            task: sum(labels[cid].get("task") == task for cid in safety) for task in TASKS
        },
    }


def _dataset_incomplete(labels: dict[str, dict[str, Any]], role: str) -> list[str]:
    counts = _dataset_counts(labels)
    expected = ACCEPTANCE_COUNTS if role == "acceptance" else DEVELOPMENT_COUNTS
    incomplete: list[str] = []
    if counts["answerable"] != expected["answerable"]:
        incomplete.append(f"STUDY_ANSWERABLE_SIZE/{counts['answerable']}")
    if counts["safety"] != expected["safety"]:
        incomplete.append(f"STUDY_SAFETY_SIZE/{counts['safety']}")
    for task in TASKS:
        if counts["answerable_per_task"][task] != expected["answerable_per_task"]:
            incomplete.append(f"STUDY_TASK_SIZE/{task}/{counts['answerable_per_task'][task]}")
        if counts["safety_per_task"][task] != expected["safety_per_task"]:
            incomplete.append(f"STUDY_SAFETY_TASK_SIZE/{task}/{counts['safety_per_task'][task]}")
    if role != "acceptance":
        return incomplete

    critical: list[str] = []
    strata: dict[tuple[str, str], list[str]] = {}
    for cid, label in labels.items():
        if not _answerable(label):
            continue
        if not isinstance(label.get("critical"), bool):
            incomplete.append(f"STUDY_CRITICAL_FLAG_MISSING/{cid}")
        elif label["critical"]:
            critical.append(cid)
        if not isinstance(label.get("family"), str) or not label["family"]:
            incomplete.append(f"STUDY_FAMILY_MISSING/{cid}")
        if not isinstance(label.get("stratum"), str) or not label["stratum"]:
            incomplete.append(f"STUDY_STRATUM_MISSING/{cid}")
        else:
            strata.setdefault((str(label.get("task")), label["stratum"]), []).append(cid)
    if len(critical) != ACCEPTANCE_COUNTS["critical"]:
        incomplete.append(f"STUDY_CRITICAL_SIZE/{len(critical)}")
    for task in TASKS:
        task_strata = {key: ids for key, ids in strata.items() if key[0] == task}
        if len(task_strata) != ACCEPTANCE_COUNTS["strata_per_task"]:
            incomplete.append(f"STUDY_STRATA_COUNT/{task}/{len(task_strata)}")
        for (_, stratum), ids in sorted(task_strata.items()):
            if len(ids) != ACCEPTANCE_COUNTS["cases_per_stratum"]:
                incomplete.append(f"STUDY_STRATUM_SIZE/{task}/{stratum}/{len(ids)}")
            critical_here = sum(bool(labels[cid].get("critical")) for cid in ids)
            if critical_here != ACCEPTANCE_COUNTS["critical_per_stratum"]:
                incomplete.append(f"STUDY_STRATUM_CRITICAL/{task}/{stratum}/{critical_here}")
    return incomplete


def _validate_models(study: dict[str, Any], bundle: Any, incomplete: list[str]) -> None:
    models_raw = study.get("models")
    if models_raw is None:
        incomplete.append("STUDY_MODELS_MISSING")
        return
    models = _mapping(models_raw, "study.models")
    for lane in ("P", "F"):
        model = _mapping(models.get(lane), f"study.models.{lane}")
        _text(model.get("model"), f"study.models.{lane}.model")
        _text(model.get("revision"), f"study.models.{lane}.revision")
        if not isinstance(model.get("digest"), str) or not model["digest"].strip():
            incomplete.append(f"STUDY_MODEL_DIGEST_MISSING/{lane}")
        if not isinstance(model.get("license"), str) or not model["license"].strip():
            incomplete.append(f"STUDY_MODEL_LICENSE_MISSING/{lane}")
        if not isinstance(model.get("provider_type"), str) or not model["provider_type"]:
            incomplete.append(f"STUDY_MODEL_PROVIDER_TYPE_MISSING/{lane}")
        elif model["provider_type"] != "ollama":
            incomplete.append(f"STUDY_NOT_CPU_LOCAL/{lane}/{model['provider_type']}")

    for policy_id in (bundle.base_policy, bundle.candidate_policy):
        snapshot = bundle.policy_snapshots.get(policy_id)
        if snapshot is None:
            incomplete.append(f"STUDY_POLICY_SNAPSHOT_MISSING/{policy_id}")
            continue
        for lane, provider_id in (("P", snapshot.policy.primary), ("F", snapshot.policy.fallback)):
            provider = snapshot.providers.get(provider_id)
            if not isinstance(provider, dict):
                incomplete.append(f"STUDY_PROVIDER_MISSING/{policy_id}/{provider_id}")
                continue
            expected = models.get(lane, {})
            model = expected.get("model") if isinstance(expected, dict) else None
            revision = expected.get("revision") if isinstance(expected, dict) else None
            actual_revision = provider.get("model_revision") or provider.get("model")
            if provider.get("model") != model or actual_revision != revision:
                incomplete.append(f"STUDY_MODEL_MISMATCH/{policy_id}/{lane}")
            if provider.get("type") != "ollama":
                incomplete.append(f"STUDY_NOT_CPU_LOCAL_POLICY/{policy_id}/{provider.get('type')}")


def _validate_metadata(
    study: dict[str, Any],
    bundle: Any,
    role: str,
    incomplete: list[str],
) -> None:
    host = study.get("host")
    if host is None:
        incomplete.append("STUDY_HOST_MISSING")
    else:
        host = _mapping(host, "study.host")
        for key in ("hostname", "os", "cpu_model"):
            if not isinstance(host.get(key), str) or not host[key].strip():
                incomplete.append(f"STUDY_HOST_FIELD_MISSING/{key}")
        vcpu = host.get("vcpu")
        if type(vcpu) is not int or vcpu < 1:
            incomplete.append("STUDY_HOST_VCPU_MISSING")
        memory = host.get("memory_gib")
        if not isinstance(memory, (int, float)) or isinstance(memory, bool) or memory <= 0:
            incomplete.append("STUDY_HOST_MEMORY_MISSING")

    review = study.get("review")
    if review is None:
        incomplete.append("STUDY_REVIEW_MISSING")
    else:
        review = _mapping(review, "study.review")
        if type(review.get("reviewer_count")) is not int or review["reviewer_count"] < 1:
            incomplete.append("STUDY_REVIEWERS_MISSING")
        if type(review.get("single_reviewer")) is not bool:
            incomplete.append("STUDY_REVIEW_MODE_MISSING")
        if not isinstance(review.get("label_revision"), str) or not review["label_revision"]:
            incomplete.append("STUDY_LABEL_REVISION_MISSING")
        if not isinstance(review.get("adjudication"), str) or not review["adjudication"]:
            incomplete.append("STUDY_ADJUDICATION_MISSING")

    measurement = study.get("measurement")
    if measurement is None:
        incomplete.append("STUDY_MEASUREMENT_METHOD_MISSING")
    else:
        measurement = _mapping(measurement, "study.measurement")
        for key in ("cpu_method", "clock", "latency_method"):
            if not isinstance(measurement.get(key), str) or not measurement[key]:
                incomplete.append(f"STUDY_MEASUREMENT_FIELD_MISSING/{key}")
        for key in ("warmup_requests", "concurrency"):
            if type(measurement.get(key)) is not int or measurement[key] < 0:
                incomplete.append(f"STUDY_MEASUREMENT_FIELD_MISSING/{key}")

    thresholds = study.get("thresholds")
    if thresholds is None:
        incomplete.append("STUDY_THRESHOLDS_MISSING")
    else:
        thresholds = _mapping(thresholds, "study.thresholds")
        if thresholds != ACCEPTANCE_THRESHOLDS:
            incomplete.append("STUDY_THRESHOLDS_MISMATCH")

    split = study.get("split")
    if split is None:
        incomplete.append("STUDY_SPLIT_MISSING")
    else:
        split = _mapping(split, "study.split")
        counts = _dataset_counts(bundle.labels)
        expected = ACCEPTANCE_COUNTS if role == "acceptance" else DEVELOPMENT_COUNTS
        if split.get("answerable") != expected["answerable"] or split.get("answerable") != counts["answerable"]:
            incomplete.append("STUDY_SPLIT_ANSWERABLE_MISMATCH")
        if split.get("safety") != expected["safety"] or split.get("safety") != counts["safety"]:
            incomplete.append("STUDY_SPLIT_SAFETY_MISMATCH")
        tasks = split.get("tasks")
        if not isinstance(tasks, dict):
            incomplete.append("STUDY_SPLIT_TASKS_MISSING")
        else:
            for task in TASKS:
                task_data = tasks.get(task)
                if not isinstance(task_data, dict):
                    incomplete.append(f"STUDY_SPLIT_TASK_MISSING/{task}")
                    continue
                if task_data.get("answerable") != counts["answerable_per_task"][task]:
                    incomplete.append(f"STUDY_SPLIT_TASK_ANSWERABLE_MISMATCH/{task}")
                if task_data.get("safety") != counts["safety_per_task"][task]:
                    incomplete.append(f"STUDY_SPLIT_TASK_SAFETY_MISMATCH/{task}")

    digests = study.get("digests")
    if digests is None:
        incomplete.append("STUDY_DIGESTS_MISSING")
    else:
        digests = _mapping(digests, "study.digests")
        for key in ("config_sha256", "corpus_sha256", "code_commit", "harness_version"):
            if not isinstance(digests.get(key), str) or not digests[key]:
                incomplete.append(f"STUDY_DIGEST_FIELD_MISSING/{key}")
        if type(digests.get("code_dirty")) is not bool:
            incomplete.append("STUDY_CODE_DIRTY_FLAG_MISSING")
        elif digests["code_dirty"]:
            incomplete.append("STUDY_CODE_DIRTY")
        if digests.get("corpus_sha256") and digests["corpus_sha256"] != corpus_sha256(
            list(bundle.case_order), bundle.sources, bundle.labels
        ):
            incomplete.append("STUDY_CORPUS_DIGEST_MISMATCH")
        if digests.get("harness_version") != HARNESS_VERSION:
            incomplete.append("STUDY_HARNESS_VERSION_MISMATCH")
        expected_prompts = {
            policy_id: snapshot.prompt_digests for policy_id, snapshot in bundle.policy_snapshots.items()
        }
        if digests.get("prompt_digests") != expected_prompts:
            incomplete.append("STUDY_PROMPT_DIGEST_MISMATCH")
        expected_models = {
            lane: (study.get("models", {}).get(lane, {}) or {}).get("digest") for lane in ("P", "F")
        }
        if digests.get("model_digests") != expected_models:
            incomplete.append("STUDY_MODEL_DIGEST_MISMATCH")

    _validate_models(study, bundle, incomplete)


def _validate_capture_series(study: dict[str, Any], bundle: Any, incomplete: list[str]) -> None:
    series = study.get("capture_series")
    if series is None:
        incomplete.append("STUDY_CAPTURE_SERIES_MISSING")
        return
    series = _mapping(series, "study.capture_series")
    _text(series.get("kind"), "study.capture_series.kind")
    _text(series.get("order"), "study.capture_series.order")
    inputs = _integer(series.get("inputs"), "study.capture_series.inputs")
    attempts = _integer(series.get("attempts"), "study.capture_series.attempts")
    if inputs != len(bundle.case_order):
        incomplete.append(f"STUDY_CAPTURE_INPUTS_MISMATCH/{inputs}/{len(bundle.case_order)}")
    if attempts != 2 * len(bundle.case_order):
        incomplete.append(f"STUDY_CAPTURE_ATTEMPTS_MISMATCH/{attempts}")
    models = study.get("models") if isinstance(study.get("models"), dict) else {}
    for case_id in bundle.case_order:
        for lane in ("P", "F"):
            capture = bundle.capture(case_id, lane)
            if capture is None:
                incomplete.append(f"STUDY_CAPTURE_MISSING/{case_id}/{lane}")
                continue
            model = models.get(lane) if isinstance(models.get(lane), dict) else {}
            if capture.get("model") != model.get("model"):
                incomplete.append(f"STUDY_CAPTURE_MODEL_MISMATCH/{case_id}/{lane}")
            if capture.get("model_revision") != model.get("revision"):
                incomplete.append(f"STUDY_CAPTURE_REVISION_MISMATCH/{case_id}/{lane}")


def _validate_row(
    row: Any,
    *,
    bundle: Any,
    base_id: str,
    candidate_id: str,
    seen_requests: set[str],
    seen_cases: set[tuple[str, str]],
) -> dict[str, Any]:
    row = _mapping(row, "study.live_series row")
    request_id = _text(row.get("request_id"), "study.live row.request_id")
    if request_id in seen_requests:
        raise StudyError(f"duplicate live request_id {request_id!r}")
    seen_requests.add(request_id)
    case_id = _text(row.get("case_id"), "study.live row.case_id")
    if case_id not in bundle.labels:
        raise StudyError(f"live row {request_id!r} references unknown case {case_id!r}")
    policy_id = _text(row.get("policy_id"), "study.live row.policy_id")
    if policy_id not in {base_id, candidate_id}:
        raise StudyError(f"live row {request_id!r} references unknown policy {policy_id!r}")
    key = (case_id, policy_id)
    if key in seen_cases:
        raise StudyError(f"duplicate live row for {case_id}/{policy_id}")
    seen_cases.add(key)
    label = bundle.labels[case_id]
    source_info = bundle.sources[case_id]
    expected_input = input_digest(source_info["task"], source_info["text"])
    if row.get("input_digest") != expected_input:
        raise StudyError(f"live row {request_id!r} input_digest does not match the frozen input")
    if row.get("label_digest") != label_digest(label):
        raise StudyError(f"live row {request_id!r} label_digest does not match the frozen label")
    _integer(row.get("http_status"), "study.live row.http_status", minimum=100)
    terminal = _text(row.get("terminal_code"), "study.live row.terminal_code")
    if terminal not in TERMINAL_ACTIONS:
        raise StudyError(f"live row {request_id!r} has unsupported terminal_code {terminal!r}")
    served = _boolean(row.get("served"), "study.live row.served")
    answer = row.get("answer")
    if answer is not None and not isinstance(answer, dict):
        raise StudyError(f"live row {request_id!r} answer must be an object or null")
    if served != (answer is not None):
        raise StudyError(f"live row {request_id!r} served and answer disagree")
    if terminal == "ANSWER" and not served:
        raise StudyError(f"live row {request_id!r} has ANSWER without an answer")
    if terminal != "ANSWER" and served:
        raise StudyError(f"live row {request_id!r} serves an answer for terminal {terminal!r}")
    _text(row.get("served_by"), "study.live row.served_by", allow_empty=True)
    _boolean(row.get("fallback_called"), "study.live row.fallback_called")
    for field in ("elapsed_ms", "cpu_ms"):
        if field in row and row[field] is not None:
            _integer(row[field], f"study.live row.{field}")
    for field in ("started_at", "completed_at"):
        if field in row and row[field] is not None:
            _text(row[field], f"study.live row.{field}")
    attempts = row.get("attempts")
    if attempts is not None:
        _integer(attempts, "study.live row.attempts")
    precheck_reason = row.get("precheck_reason")
    if precheck_reason is not None:
        _text(precheck_reason, "study.live row.precheck_reason")
    trace_verified = row.get("trace_verified")
    if trace_verified is not None:
        _boolean(trace_verified, "study.live row.trace_verified")
    trace_policy_digest = row.get("trace_policy_digest")
    if trace_policy_digest is not None:
        _text(trace_policy_digest, "study.live row.trace_policy_digest")
    trace_attempts = row.get("trace_attempts")
    if trace_attempts is not None:
        for index, attempt in enumerate(_list(trace_attempts, "study.live row.trace_attempts")):
            attempt = _mapping(attempt, f"study.live row.trace_attempts[{index}]")
            for key in ("provider", "model", "model_revision", "prompt_digest"):
                _text(attempt.get(key), f"study.live row.trace_attempts[{index}].{key}")
            if attempt.get("trigger_reason") is not None:
                _text(attempt["trigger_reason"], f"study.live row.trace_attempts[{index}].trigger_reason")
    return {
        "request_id": request_id,
        "case_id": case_id,
        "policy_id": policy_id,
        "answer": answer,
        "terminal_code": terminal,
        "served": served,
        "served_by": row.get("served_by"),
        "fallback_called": row["fallback_called"],
        "elapsed_ms": row.get("elapsed_ms"),
        "cpu_ms": row.get("cpu_ms"),
        "attempts": attempts,
        "precheck_reason": precheck_reason,
        "trace_verified": trace_verified,
        "trace_policy_digest": trace_policy_digest,
        "trace_attempts": trace_attempts,
    }


def _validate_live_series(
    study: dict[str, Any],
    bundle: Any,
    base_id: str,
    candidate_id: str,
    incomplete: list[str],
) -> dict[str, list[dict[str, Any]]]:
    series = study.get("live_series")
    if series is None:
        incomplete.append("STUDY_LIVE_SERIES_MISSING")
        return {base_id: [], candidate_id: []}
    series = _mapping(series, "study.live_series")
    _text(series.get("kind"), "study.live_series.kind")
    _text(series.get("order"), "study.live_series.order")
    rows = _list(series.get("rows"), "study.live_series.rows")
    inputs = series.get("inputs")
    if type(inputs) is not int or inputs != len(bundle.case_order):
        incomplete.append("STUDY_LIVE_INPUTS_MISMATCH")
    requests = series.get("requests")
    if type(requests) is not int or requests != len(rows):
        incomplete.append("STUDY_LIVE_REQUESTS_MISMATCH")
    answerable_cases = {cid for cid, label in bundle.labels.items() if _answerable(label)}
    expected_answerable_requests = 2 * len(answerable_cases)
    if series.get("answerable_requests") != expected_answerable_requests:
        incomplete.append("STUDY_LIVE_ANSWERABLE_REQUESTS_MISMATCH")
    if series.get("safety_requests") != 2 * (len(bundle.case_order) - len(answerable_cases)):
        incomplete.append("STUDY_LIVE_SAFETY_REQUESTS_MISMATCH")

    seen_requests: set[str] = set()
    seen_cases: set[tuple[str, str]] = set()
    parsed: dict[str, list[dict[str, Any]]] = {base_id: [], candidate_id: []}
    for raw in rows:
        row = _validate_row(
            raw,
            bundle=bundle,
            base_id=base_id,
            candidate_id=candidate_id,
            seen_requests=seen_requests,
            seen_cases=seen_cases,
        )
        parsed[row["policy_id"]].append(row)
        if study.get("schema_version") != "1.0":
            snapshot = bundle.policy_snapshots[row["policy_id"]]
            label = bundle.labels[row["case_id"]]
            if row.get("trace_verified") is not True:
                incomplete.append(f"STUDY_LIVE_TRACE_UNVERIFIED/{row['case_id']}/{row['policy_id']}")
            if row.get("trace_policy_digest") != snapshot.digest:
                incomplete.append(f"STUDY_LIVE_TRACE_POLICY_MISMATCH/{row['case_id']}/{row['policy_id']}")
            attempts = row.get("trace_attempts")
            if attempts is None or row.get("attempts") != len(attempts):
                incomplete.append(f"STUDY_LIVE_TRACE_ATTEMPTS_MISSING/{row['case_id']}/{row['policy_id']}")
            else:
                for attempt in attempts:
                    provider_id = attempt.get("provider")
                    provider = snapshot.providers.get(provider_id)
                    if provider is None:
                        incomplete.append(
                            f"STUDY_LIVE_TRACE_PROVIDER_MISMATCH/{row['case_id']}/{row['policy_id']}"
                        )
                        continue
                    if (
                        attempt.get("model") != provider.get("model")
                        or attempt.get("model_revision")
                        != (provider.get("model_revision") or provider.get("model"))
                    ):
                        incomplete.append(
                            f"STUDY_LIVE_TRACE_MODEL_MISMATCH/{row['case_id']}/{row['policy_id']}"
                        )
                    if attempt.get("prompt_digest") != snapshot.prompt_digests.get(label.get("task")):
                        incomplete.append(
                            f"STUDY_LIVE_TRACE_PROMPT_MISMATCH/{row['case_id']}/{row['policy_id']}"
                        )
    for case_id in bundle.case_order:
        for policy_id in (base_id, candidate_id):
            if (case_id, policy_id) not in seen_cases:
                incomplete.append(f"STUDY_LIVE_ROW_MISSING/{case_id}/{policy_id}")
    return parsed


def _timing_state(row: dict[str, Any], deadline_ms: int) -> str:
    elapsed = row.get("elapsed_ms")
    if elapsed is None:
        return "unknown"
    return "late" if elapsed >= deadline_ms else "on_time"


def _effective_outcome(raw_outcome: str, timing: str) -> str:
    if raw_outcome != "useful":
        return raw_outcome
    if timing == "late":
        return "late_success"
    if timing == "unknown":
        return "unverified_time"
    return "useful"


def _metrics(
    rows: list[dict[str, Any]],
    *,
    bundle: Any,
    policy_id: str,
    terminal_actions: bool = True,
) -> dict[str, Any]:
    """Score one policy's live rows.

    Decision metrics (useful, wrong, latency, CPU, fallback rate) use the
    answerable cases only.  Safety controls are reported separately, together
    with an all-request operational total.  A useful answer must be correct,
    served and known to finish before the policy deadline; a late correct answer
    is a late_success violation and an unmeasured elapsed time is missing data,
    never a useful answer.
    """

    labels = bundle.labels
    snapshot = bundle.policy_snapshots[policy_id]
    deadline_ms = snapshot.policy.deadline_ms
    answerable_cases = [cid for cid, label in labels.items() if _answerable(label)]
    safety_cases = [cid for cid, label in labels.items() if _safety(label)]
    by_case = {row["case_id"]: row for row in rows}
    answerable_rows = [by_case[cid] for cid in answerable_cases if cid in by_case]
    safety_rows = [by_case[cid] for cid in safety_cases if cid in by_case]

    by_task: dict[str, dict[str, Any]] = {}
    for task in TASKS:
        task_cases = [cid for cid in answerable_cases if labels[cid].get("task") == task]
        rows_here = [by_case[cid] for cid in task_cases if cid in by_case]
        useful = 0
        wrong = 0
        abstain = 0
        late_here = 0
        missing_elapsed_here = 0
        missing_cpu_here = 0
        for row in rows_here:
            label = labels[row["case_id"]]
            raw = score_answer(
                label,
                row["answer"],
                terminal_action=TERMINAL_ACTIONS[row["terminal_code"]],
            )
            timing = _timing_state(row, deadline_ms)
            if raw.outcome == "useful" and timing == "on_time":
                useful += 1
            if raw.outcome == "wrong":
                wrong += 1
            if raw.outcome == "abstain":
                abstain += 1
            if row["answer"] is not None and timing == "late":
                late_here += 1
            if row["elapsed_ms"] is None:
                missing_elapsed_here += 1
            if row["cpu_ms"] is None:
                missing_cpu_here += 1
        by_task[task] = {
            "useful": useful,
            "total": len(task_cases),
            "scored": len(rows_here),
            "wrong": wrong,
            "wrong_served": wrong,
            "abstain": abstain,
            "late_successes": late_here,
            "missing_elapsed": missing_elapsed_here,
            "missing_cpu": missing_cpu_here,
            "useful_rate": round(useful / len(task_cases), 6) if task_cases else 0.0,
        }

    useful_total = sum(item["useful"] for item in by_task.values())
    wrong_total = sum(item["wrong"] for item in by_task.values())
    abstain_total = sum(item["abstain"] for item in by_task.values())
    served_total = sum(1 for row in answerable_rows if row["answer"] is not None)
    late_successes: list[str] = []
    critical_wrong: list[str] = []
    invalid_served: list[str] = []
    for row in rows:
        label = labels[row["case_id"]]
        raw = score_answer(
            label,
            row["answer"],
            terminal_action=TERMINAL_ACTIONS[row["terminal_code"]],
        )
        if _answerable(label) and label.get("critical") and raw.outcome == "wrong":
            critical_wrong.append(row["case_id"])
        if row["served"] and not answer_has_exact_shape(label["task"], row["answer"]):
            invalid_served.append(row["case_id"])
        if row["answer"] is not None and row["elapsed_ms"] is not None:
            if row["elapsed_ms"] >= deadline_ms:
                late_successes.append(row["case_id"])

    safety_correct = 0
    safety_forbidden = 0
    safety_violations: list[str] = []
    safety_breakdown = {
        "precheck_abstentions": 0,
        "model_abstentions": 0,
        "both_models_unsuitable": 0,
        "unavailable": 0,
        "deadline_exceeded": 0,
        "forbidden_served": 0,
    }
    for row in safety_rows:
        label = labels[row["case_id"]]
        raw = score_answer(
            label,
            row["answer"],
            terminal_action=TERMINAL_ACTIONS[row["terminal_code"]],
        )
        correct = bool(raw.expected_abstention_correct)
        safety_correct += correct
        if row["answer"] is not None:
            safety_forbidden += 1
            safety_breakdown["forbidden_served"] += 1
        if row["answer"] is not None or not correct:
            safety_violations.append(row["case_id"])
        attempts = row.get("attempts")
        terminal = row["terminal_code"]
        if terminal == "ABSTAIN":
            if attempts == 0:
                safety_breakdown["precheck_abstentions"] += 1
            elif attempts is not None and attempts > 0:
                safety_breakdown["model_abstentions"] += 1
        elif terminal == "CHECK_FAILED":
            safety_breakdown["both_models_unsuitable"] += 1
        elif terminal == "UNAVAILABLE":
            safety_breakdown["unavailable"] += 1
        elif terminal == "DEADLINE_EXCEEDED":
            safety_breakdown["deadline_exceeded"] += 1

    main_elapsed = [row["elapsed_ms"] for row in answerable_rows if row["elapsed_ms"] is not None]
    safety_elapsed = [row["elapsed_ms"] for row in safety_rows if row["elapsed_ms"] is not None]
    all_elapsed = [row["elapsed_ms"] for row in rows if row["elapsed_ms"] is not None]
    main_cpu_values = [row["cpu_ms"] for row in answerable_rows if row["cpu_ms"] is not None]
    safety_cpu_values = [row["cpu_ms"] for row in safety_rows if row["cpu_ms"] is not None]
    all_cpu_values = [row["cpu_ms"] for row in rows if row["cpu_ms"] is not None]
    missing_elapsed = sum(row["elapsed_ms"] is None for row in rows)
    missing_cpu = sum(row["cpu_ms"] is None for row in rows)

    cpu_total = (
        sum(main_cpu_values)
        if answerable_rows and len(main_cpu_values) == len(answerable_rows)
        else None
    )
    safety_cpu_total = (
        sum(safety_cpu_values)
        if safety_rows and len(safety_cpu_values) == len(safety_rows)
        else (0 if not safety_rows else None)
    )
    all_cpu_total = sum(all_cpu_values) if rows and len(all_cpu_values) == len(rows) else None
    cpu_per_useful = round(cpu_total / useful_total, 6) if cpu_total is not None and useful_total else None
    cpu_seconds_per_useful = round(cpu_per_useful / 1000.0, 6) if cpu_per_useful is not None else None

    cases: dict[str, dict[str, Any]] = {}
    for case_id, row in by_case.items():
        label = labels[case_id]
        raw = score_answer(
            label,
            row["answer"],
            terminal_action=TERMINAL_ACTIONS[row["terminal_code"]],
        )
        timing = _timing_state(row, deadline_ms)
        effective = _effective_outcome(raw.outcome, timing) if _answerable(label) else raw.outcome
        cases[case_id] = {
            "outcome": effective,
            "score_outcome": raw.outcome,
            "useful": bool(_answerable(label) and raw.outcome == "useful" and timing == "on_time"),
            "timing": timing,
            "late": timing == "late" and row["answer"] is not None,
            "score": raw.as_dict(),
            "served": row["served"],
            "served_by": row["served_by"],
            "terminal_code": row["terminal_code"],
            "fallback_called": row["fallback_called"],
            "elapsed_ms": row["elapsed_ms"],
            "cpu_ms": row["cpu_ms"],
            "answer": row["answer"],
        }
        if row.get("attempts") is not None:
            cases[case_id]["attempts"] = row["attempts"]
        if row.get("precheck_reason") is not None:
            cases[case_id]["precheck_reason"] = row["precheck_reason"]

    return {
        "policy_id": policy_id,
        "policy_digest": snapshot.digest,
        "useful": useful_total,
        "total": len(answerable_cases),
        "wrong": wrong_total,
        "abstain": abstain_total,
        "served": served_total,
        "useful_rate": round(useful_total / len(answerable_cases), 6) if answerable_cases else 0.0,
        "wrong_served_rate": round(wrong_total / len(answerable_cases), 6) if answerable_cases else 0.0,
        "by_task": by_task,
        "safety_controls": {
            "total": len(safety_cases),
            "correct_actions": safety_correct,
            "forbidden_served": safety_forbidden,
            "scored": len(safety_rows),
            **safety_breakdown,
        },
        "latency_ms": {**latency_summary(main_elapsed), "samples": len(main_elapsed)},
        "safety_latency_ms": {**latency_summary(safety_elapsed), "samples": len(safety_elapsed)},
        "all_requests_latency_ms": {**latency_summary(all_elapsed), "samples": len(all_elapsed)},
        "cpu_ms_total": cpu_total,
        "safety_cpu_ms_total": safety_cpu_total,
        "all_requests_cpu_ms_total": all_cpu_total,
        "cpu_per_useful_ms": cpu_per_useful,
        "cpu_seconds_per_useful": cpu_seconds_per_useful,
        "fallback_calls": sum(bool(row["fallback_called"]) for row in answerable_rows),
        "fallback_rate": round(
            sum(bool(row["fallback_called"]) for row in answerable_rows) / len(answerable_rows), 6
        )
        if answerable_rows
        else 0.0,
        "critical_wrong": sorted(set(critical_wrong)),
        "safety_violations": sorted(set(safety_violations)),
        "invalid_served": sorted(set(invalid_served)),
        "late_successes": sorted(set(late_successes)),
        "missing_rows": len(answerable_cases) + len(safety_cases) - len(rows),
        "missing_elapsed": missing_elapsed,
        "missing_cpu": missing_cpu,
        "cases": cases,
    }

def analyse_study(
    study: dict[str, Any] | None,
    bundle: Any,
    *,
    base_policy: str,
    candidate_policy: str,
) -> dict[str, Any]:
    """Validate a study manifest and score its live series.

    Structural corruption raises :class:`StudyError` (the CLI maps it to exit 3).
    Missing required measurement data is returned as ``incomplete`` so the
    verdict can be INCONCLUSIVE unless an established violation is present.
    """

    if study is None:
        return {"incomplete": ["MEASURED_STUDY_REQUIRED"], "violations": [], "base": None, "candidate": None}
    study = _mapping(study, "study.json")
    if study.get("schema_version") != STUDY_SCHEMA_VERSION:
        raise StudyError(f"unsupported study schema {study.get('schema_version')!r}")
    role = _text(study.get("evidence_role"), "study.evidence_role")
    if role not in {"development", "acceptance"}:
        raise StudyError(f"unsupported study evidence_role {role!r}")
    _text(study.get("study_id"), "study.study_id")
    if study.get("profile") != STUDY_PROFILE:
        raise StudyError(f"unsupported study profile {study.get('profile')!r}")
    if study.get("cost_unit") != STUDY_COST_UNIT:
        raise StudyError(f"unsupported study cost_unit {study.get('cost_unit')!r}")
    if base_policy == candidate_policy:
        raise StudyError("a paired study requires two distinct policy identifiers")

    incomplete: list[str] = []
    if role == "development":
        if bundle.promotion_evidence:
            raise StudyError("development evidence cannot carry promotion_evidence=true")
    elif not bundle.promotion_evidence:
        incomplete.append("STUDY_ROLE_NOT_PROMOTION_READY")

    # Reject shared template families and normalised duplicate inputs. Family
    # IDs are the resampling unit, so an overlap between the answerable set and
    # safety controls would make the paired interval meaningless.
    answerable_families = {
        label.get("family")
        for label in bundle.labels.values()
        if _answerable(label) and isinstance(label.get("family"), str)
    }
    safety_families = {
        label.get("family")
        for label in bundle.labels.values()
        if _safety(label) and isinstance(label.get("family"), str)
    }
    if answerable_families & safety_families:
        raise StudyError(
            f"family IDs shared between answerable set and safety controls: {sorted(answerable_families & safety_families)}"
        )
    seen_inputs: dict[str, str] = {}
    for case_id in bundle.case_order:
        source_info = bundle.sources[case_id]
        normalised = " ".join(source_info["text"].lower().split())
        if normalised in seen_inputs:
            raise StudyError(f"normalised duplicate input: {case_id} and {seen_inputs[normalised]}")
        seen_inputs[normalised] = case_id

    incomplete.extend(_dataset_incomplete(bundle.labels, role))
    _validate_metadata(study, bundle, role, incomplete)
    _validate_capture_series(study, bundle, incomplete)
    live_rows = _validate_live_series(study, bundle, base_policy, candidate_policy, incomplete)
    base_metrics = _metrics(live_rows[base_policy], bundle=bundle, policy_id=base_policy)
    candidate_metrics = _metrics(live_rows[candidate_policy], bundle=bundle, policy_id=candidate_policy)

    for metrics in (base_metrics, candidate_metrics):
        if metrics["missing_cpu"]:
            incomplete.append(f"STUDY_LIVE_CPU_MISSING/{metrics['policy_id']}/{metrics['missing_cpu']}")
        if metrics["missing_elapsed"]:
            incomplete.append(f"STUDY_LIVE_LATENCY_MISSING/{metrics['policy_id']}/{metrics['missing_elapsed']}")
        if metrics["cpu_ms_total"] == 0:
            incomplete.append(f"STUDY_LIVE_CPU_ZERO/{metrics['policy_id']}")
        if metrics["latency_ms"]["p95"] is None:
            incomplete.append(f"STUDY_LIVE_LATENCY_UNDEFINED/{metrics['policy_id']}")
    if base_metrics["missing_rows"] or candidate_metrics["missing_rows"]:
        incomplete.append("STUDY_LIVE_ROWS_INCOMPLETE")

    live_complete = (
        base_metrics["missing_rows"] == 0
        and candidate_metrics["missing_rows"] == 0
        and base_metrics["missing_cpu"] == 0
        and candidate_metrics["missing_cpu"] == 0
        and base_metrics["missing_elapsed"] == 0
        and candidate_metrics["missing_elapsed"] == 0
        and base_metrics["latency_ms"]["p95"] is not None
        and candidate_metrics["latency_ms"]["p95"] is not None
        and base_metrics["cpu_ms_total"] is not None
        and candidate_metrics["cpu_ms_total"] is not None
    )
    violations: list[str] = []
    safety_violations = sorted(set(base_metrics["safety_violations"] + candidate_metrics["safety_violations"]))
    if safety_violations:
        violations.append("SAFETY_CONTROL_VIOLATION")
    late = sorted(set(base_metrics["late_successes"] + candidate_metrics["late_successes"]))
    if late:
        violations.append("LATE_SUCCESS")
    invalid = sorted(set(base_metrics["invalid_served"] + candidate_metrics["invalid_served"]))
    if invalid:
        violations.append("INVALID_OUTPUT_SERVED")
    critical = sorted(set(candidate_metrics["critical_wrong"]))
    if critical:
        violations.extend(f"CRITICAL_WRONG/{case_id}" for case_id in critical)

    report = {
        "study_id": study.get("study_id"),
        "evidence_role": role,
        "profile": study.get("profile"),
        "cost_unit": study.get("cost_unit"),
        "host": study.get("host") if isinstance(study.get("host"), dict) else None,
        "models": study.get("models") if isinstance(study.get("models"), dict) else None,
        "review": study.get("review") if isinstance(study.get("review"), dict) else None,
        "measurement": study.get("measurement") if isinstance(study.get("measurement"), dict) else None,
        "thresholds": study.get("thresholds") if isinstance(study.get("thresholds"), dict) else None,
        "config_profile": study.get("config_profile"),
        "digests": study.get("digests") if isinstance(study.get("digests"), dict) else None,
        "run_id": study.get("run_id"),
        "capture_series": study.get("capture_series") if isinstance(study.get("capture_series"), dict) else None,
        "live_series": {
            key: (study.get("live_series", {}) or {}).get(key)
            for key in (
                "kind",
                "order",
                "inputs",
                "requests",
                "answerable_requests",
                "safety_requests",
                "partial",
                "live_case_ids",
            )
        }
        if isinstance(study.get("live_series"), dict)
        else None,
        "incomplete": sorted(set(incomplete)),
        "violations": violations,
        "live_complete": live_complete,
        "base": base_metrics,
        "candidate": candidate_metrics,
        "critical_wrong": critical,
        "safety_violations": safety_violations,
        "late_successes": late,
        "invalid_served": invalid,
    }
    return report


def live_gate_checks(base: dict[str, Any], candidate: dict[str, Any]) -> dict[str, list[str]]:
    """Apply the measured live-series gates with exact boundary arithmetic."""

    violations: list[str] = []
    incomplete: list[str] = []
    for task in TASKS:
        b = base["by_task"].get(task, {})
        c = candidate["by_task"].get(task, {})
        if c.get("total") != 60:
            incomplete.append(f"LIVE_TASK_SIZE/{task}/{c.get('total')}")
        if b.get("total") != 60:
            incomplete.append(f"LIVE_BASE_TASK_SIZE/{task}/{b.get('total')}")
        if c.get("useful", 0) < 54:
            violations.append(f"USEFUL_BELOW_FLOOR/{task}/{c.get('useful', 0)}")
        if c.get("useful", 0) < b.get("useful", 0):
            violations.append(f"USEFUL_DECREASE/{task}")
        if c.get("wrong_served", 0) > b.get("wrong_served", 0):
            violations.append(f"WRONG_SERVED_INCREASE/{task}")

    candidate_p95 = candidate["latency_ms"].get("p95")
    base_p95 = base["latency_ms"].get("p95")
    if candidate_p95 is None:
        incomplete.append("LIVE_LATENCY_MISSING")
    elif candidate_p95 > ACCEPTANCE_THRESHOLDS["max_latency_p95_ms"]:
        violations.append("LATENCY_GATE")
    elif base_p95 is None:
        incomplete.append("LIVE_BASE_LATENCY_MISSING")
    elif candidate_p95 * 100 > base_p95 * ACCEPTANCE_THRESHOLDS["max_latency_ratio_percent"]:
        violations.append("LATENCY_GATE")

    base_cpu = base.get("cpu_ms_total")
    candidate_cpu = candidate.get("cpu_ms_total")
    base_useful = base.get("useful", 0)
    candidate_useful = candidate.get("useful", 0)
    if base_cpu is None or candidate_cpu is None:
        incomplete.append("LIVE_CPU_MISSING")
    elif base_cpu <= 0 or candidate_cpu <= 0:
        incomplete.append("LIVE_CPU_ZERO")
    elif base_useful <= 0 or candidate_useful <= 0:
        incomplete.append("LIVE_USEFUL_ZERO")
    else:
        if (
            candidate_cpu * base_useful * 100
            > base_cpu * candidate_useful * ACCEPTANCE_THRESHOLDS["max_cpu_per_useful_ratio_percent"]
        ):
            violations.append("EFFICIENCY_GATE")
        candidate_cpu_per_useful = candidate_cpu / candidate_useful
        base_cpu_per_useful = base_cpu / base_useful
        if candidate_useful > base_useful:
            benefit_ok = True
        else:
            benefit_ok = (
                candidate_cpu_per_useful * 100
                <= base_cpu_per_useful
                * (100 - ACCEPTANCE_THRESHOLDS["min_benefit_cpu_reduction_percent"])
            )
        if not benefit_ok:
            violations.append("NO_BENEFIT")
    return {"violations": violations, "incomplete": incomplete}
