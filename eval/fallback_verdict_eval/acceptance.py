"""Acceptance commitment, review and preflight helpers (preview.4).

The commitment contains only hashes, counts, environment and policy metadata.
The seed, corpus and label-review artifacts stay private outside the repository.
No function here calls a model; ``ollama_model_digests`` reads /api/tags only.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import socket
import subprocess
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fallback_verdict import __version__ as HARNESS_VERSION
from fallback_verdict.utils import canonical_json

from fallback_verdict_eval.corpus import generate_corpus
from fallback_verdict_eval.study import (
    ACCEPTANCE_COUNTS,
    ACCEPTANCE_THRESHOLDS,
    STUDY_SCHEMA_VERSION,
    corpus_sha256,
)

ROOT = Path(__file__).resolve().parents[2]
SEED_DOMAIN = "fallback-verdict-acceptance-seed:"
COMMITMENT_SCHEMA_VERSION = "acceptance-commitment-1.1"
REVIEW_SCHEMA_VERSION = "acceptance-review-1.0"
BOOTSTRAP_SEED = 20261228
BOOTSTRAP_RESAMPLES = 10000
CODE_PATHS = (
    "backend",
    "eval",
    "scripts",
    "config",
    "schemas",
    "frontend/src",
    "frontend/package.json",
    "frontend/package-lock.json",
    "Dockerfile",
    "docker-compose.yml",
    "pyproject.toml",
    "Makefile",
)
_SHA = re.compile(r"^[0-9a-f]{64}$")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def canonical_digest(value: Any) -> str:
    return sha256_bytes(canonical_json(value).encode("utf-8"))


def now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def seed_commitment(seed: int) -> str:
    return sha256_bytes(f"{SEED_DOMAIN}{int(seed)}".encode())


def labels_sha256(corpus: dict[str, Any]) -> str:
    return canonical_digest({cid: corpus["labels"][cid] for cid in corpus["case_order"]})


def sources_sha256(corpus: dict[str, Any]) -> str:
    return canonical_digest({cid: corpus["sources"][cid] for cid in corpus["case_order"]})


def case_order_sha256(corpus: dict[str, Any]) -> str:
    return canonical_digest(corpus["case_order"])


def _template_signature(text: str) -> tuple[str, ...]:
    lines: list[str] = []
    for line in text.splitlines():
        body = line.split(" ", 1)[1] if re.match(r"^L\d+ ", line) else line
        if body.lower().startswith("reference "):
            continue
        lines.append(re.sub(r"\d+", "#", body.lower().strip()))
    return tuple(sorted(lines))


def source_template_sha256(corpus: dict[str, Any]) -> str:
    payload = {
        cid: list(_template_signature(corpus["sources"][cid]["text"]))
        for cid in corpus["case_order"]
    }
    return canonical_digest(payload)


def label_digest(label: dict[str, Any]) -> str:
    return canonical_digest(label)


def label_digests(corpus: dict[str, Any]) -> dict[str, str]:
    return {cid: label_digest(corpus["labels"][cid]) for cid in corpus["case_order"]}


def corpus_hashes(corpus: dict[str, Any]) -> dict[str, Any]:
    return {
        "corpus_sha256": corpus_sha256(corpus["case_order"], corpus["sources"], corpus["labels"]),
        "sources_sha256": sources_sha256(corpus),
        "labels_sha256": labels_sha256(corpus),
        "case_order_sha256": case_order_sha256(corpus),
        "source_template_sha256": source_template_sha256(corpus),
        "counts": dict(corpus["counts"]),
        "label_digests": label_digests(corpus),
    }


def host_fingerprint() -> dict[str, Any]:
    cpu_model = "unknown"
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        for line in cpuinfo.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.lower().startswith("model name") and ":" in line:
                cpu_model = line.split(":", 1)[1].strip()
                break
    memory_gib = 0.0
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        for line in meminfo.read_text(encoding="utf-8").splitlines():
            if line.startswith("MemTotal:"):
                memory_gib = round(int(line.split()[1]) / 1024 / 1024, 2)
                break
    try:
        ollama_version = subprocess.run(
            ["ollama", "--version"], text=True, capture_output=True, check=False, timeout=15
        ).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        ollama_version = "unknown"
    return {
        "hostname": socket.gethostname(),
        "os": platform.system().lower(),
        "kernel": platform.release(),
        "platform": platform.platform(),
        "cpu_model": cpu_model,
        "vcpu": os.cpu_count() or 0,
        "memory_gib": memory_gib,
        "python": platform.python_version(),
        "ollama_version": ollama_version,
    }


def git_state(repo: Path = ROOT) -> tuple[str, bool]:
    head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True, capture_output=True, check=False)
    status = subprocess.run(["git", "-C", str(repo), "status", "--porcelain"], text=True, capture_output=True, check=False)
    if head.returncode != 0:
        return "unknown", True
    return head.stdout.strip(), bool(status.stdout.strip() if status.returncode == 0 else True)


def code_tree_sha256(repo: Path = ROOT) -> str:
    files: list[dict[str, str]] = []
    for item in CODE_PATHS:
        target = repo / item
        if target.is_file():
            files.append({"path": item, "sha256": sha256_file(target)})
        elif target.is_dir():
            for path in sorted(target.rglob("*")):
                if not path.is_file() or "__pycache__" in path.parts or path.suffix in {".pyc", ".pyo"}:
                    continue
                files.append({"path": str(path.relative_to(repo)), "sha256": sha256_file(path)})
    return canonical_digest(files)


def ollama_model_digests(
    base_url: str | None = None,
    *models: str,
    timeout: float = 10.0,
) -> dict[str, str]:
    url = (base_url or os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434")).rstrip("/")
    with urllib.request.urlopen(f"{url}/api/tags", timeout=timeout) as response:  # noqa: S310 - local study URL
        payload = json.loads(response.read().decode("utf-8"))
    available: dict[str, str] = {}
    for item in payload.get("models", []):
        name = item.get("name") or item.get("model")
        digest = item.get("digest")
        if isinstance(name, str) and isinstance(digest, str):
            available[name] = digest
    missing = [model for model in models if model not in available]
    if missing:
        raise SystemExit(f"Ollama metadata missing model(s): {', '.join(missing)}")
    return {model: available[model] for model in models}


def expected_thresholds() -> dict[str, Any]:
    return dict(ACCEPTANCE_THRESHOLDS)


def expected_bootstrap() -> dict[str, Any]:
    return {"seed": BOOTSTRAP_SEED, "resamples": BOOTSTRAP_RESAMPLES}


def build_commitment(
    *,
    corpus: dict[str, Any],
    seed: int,
    config_path: Path,
    primary_model: str,
    fallback_model: str,
    model_digests: dict[str, str],
    host: dict[str, Any] | None = None,
    operator: str,
    purpose: str,
    threshold_values: dict[str, Any] | None = None,
    bootstrap: dict[str, Any] | None = None,
    repo: Path = ROOT,
) -> dict[str, Any]:
    from fallback_verdict.policy import PolicyRegistry

    if not primary_model or not fallback_model or set(model_digests) != {primary_model, fallback_model}:
        raise ValueError("model tags and digests must match the selected primary/fallback pair")
    code_commit, code_dirty = git_state(repo)
    if purpose == "final" and code_dirty:
        raise SystemExit("final acceptance commitment requires a clean git worktree")
    # The policy digest binds the actual model revisions (the same values the
    # final acceptance run sets before creating its PolicyRegistry).  Do not
    # silently bind only the tag defaults.
    model_env = {
        "FV_PRIMARY_MODEL": primary_model,
        "FV_PRIMARY_MODEL_REVISION": model_digests[primary_model],
        "FV_FALLBACK_MODEL": fallback_model,
        "FV_FALLBACK_MODEL_REVISION": model_digests[fallback_model],
    }
    previous_model_env = {key: os.environ.get(key) for key in model_env}
    os.environ.update(model_env)
    try:
        registry = PolicyRegistry(config_path)
    finally:
        for key, value in previous_model_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
    if primary_model != registry.config.providers["local_p"].model or fallback_model != registry.config.providers["local_f"].model:
        raise ValueError("primary/fallback tags must match the selected study config's local_p/local_f models")
    r0 = registry.snapshot("R0")
    r1 = registry.snapshot("R1")
    digests = corpus_hashes(corpus)
    return {
        "schema_version": COMMITMENT_SCHEMA_VERSION,
        "purpose": purpose,
        "committed_at": now(),
        "operator": operator,
        "harness_version": HARNESS_VERSION,
        "runner_revision": "fallback-verdict-runner-v3",
        "study_profile": "cpu_live_v1",
        "study_schema_version": STUDY_SCHEMA_VERSION,
        "generator_revision": corpus["generator_revision"],
        "corpus_schema_version": corpus.get("schema_version"),
        "counts": digests["counts"],
        "answerable": ACCEPTANCE_COUNTS["answerable"],
        "safety_controls": ACCEPTANCE_COUNTS["safety"],
        "corpus_sha256": digests["corpus_sha256"],
        "sources_sha256": digests["sources_sha256"],
        "labels_sha256": digests["labels_sha256"],
        "case_order_sha256": digests["case_order_sha256"],
        "source_template_sha256": digests["source_template_sha256"],
        "seed_commitment": seed_commitment(seed),
        "config_path": str(config_path.relative_to(repo)),
        "config_sha256": sha256_file(config_path),
        "policy_digests": {"R0": r0.digest, "R1": r1.digest},
        "prompt_digests": {"R0": r0.prompt_digests, "R1": r1.prompt_digests},
        "model_tags": {"P": primary_model, "F": fallback_model},
        "model_digests": {"P": model_digests[primary_model], "F": model_digests[fallback_model]},
        "code_commit": code_commit,
        "code_dirty": code_dirty,
        "code_tree_sha256": code_tree_sha256(repo),
        "host": host or host_fingerprint(),
        "thresholds": dict(threshold_values or expected_thresholds()),
        "bootstrap": dict(bootstrap or expected_bootstrap()),
        "review_required": True,
        "review_schema_version": REVIEW_SCHEMA_VERSION,
        "model_runs": 0,
        "note": (
            "Only hashes/counts/environment are published. The seed, private corpus, labels and review "
            "artifacts stay outside the repository. A final run must verify this commitment before any model call."
        ),
    }


def _all_digests_valid(value: Any) -> bool:
    return isinstance(value, str) and _SHA.fullmatch(value) is not None


def validate_commitment_static(
    commitment: dict[str, Any],
    corpus: dict[str, Any],
    *,
    seed: int | None = None,
    config_path: Path | None = None,
    registry: Any | None = None,
    repo: Path = ROOT,
    host: dict[str, Any] | None = None,
    regenerate: bool = True,
) -> list[str]:
    """Check everything that does not require the model server."""

    errors: list[str] = []
    if commitment.get("schema_version") != COMMITMENT_SCHEMA_VERSION:
        errors.append("commitment schema mismatch")
    if commitment.get("purpose") not in {"final", "test"}:
        errors.append("commitment purpose is not final/test")
    if commitment.get("review_required") is not True:
        errors.append("commitment does not require an approved review")
    if commitment.get("review_schema_version") != REVIEW_SCHEMA_VERSION:
        errors.append("review schema version mismatch")
    if commitment.get("code_dirty") is not False and commitment.get("purpose") == "final":
        errors.append("final commitment records a dirty worktree")
    digests = corpus_hashes(corpus)
    for key in ("corpus_sha256", "sources_sha256", "labels_sha256", "case_order_sha256", "source_template_sha256"):
        if commitment.get(key) != digests[key]:
            errors.append(f"{key} mismatch")
    if commitment.get("counts") != digests["counts"]:
        errors.append("counts mismatch")
    if seed is not None and commitment.get("seed_commitment") != seed_commitment(int(seed)):
        errors.append("seed commitment mismatch")
    if seed is not None and regenerate:
        generated = generate_corpus("acceptance", seed=int(seed))
        if list(generated["case_order"]) != list(corpus["case_order"]):
            errors.append("regenerated case order differs from the frozen corpus")
        if generated["sources"] != corpus["sources"]:
            errors.append("regenerated sources differ from the frozen corpus")
        if generated["labels"] != corpus["labels"]:
            errors.append("regenerated labels differ from the frozen corpus")
        if generated["counts"] != corpus["counts"]:
            errors.append("regenerated counts differ from the frozen corpus")
    if commitment.get("seed_commitment") is None or not _all_digests_valid(commitment.get("seed_commitment")):
        errors.append("seed commitment missing")
    if commitment.get("thresholds") != expected_thresholds():
        errors.append("thresholds mismatch")
    if commitment.get("bootstrap") != expected_bootstrap():
        errors.append("bootstrap settings mismatch")
    current_host = host or host_fingerprint()
    if commitment.get("host") != current_host:
        errors.append("host/hardware differs from the commitment")
    recorded_commit = commitment.get("code_commit")
    if not isinstance(recorded_commit, str) or not recorded_commit:
        errors.append("code commit missing")
    else:
        ancestor = subprocess.run(
            ["git", "-C", str(repo), "merge-base", "--is-ancestor", recorded_commit, "HEAD"],
            text=True,
            capture_output=True,
            check=False,
        )
        if ancestor.returncode == 1:
            errors.append("recorded code commit is not an ancestor of HEAD")
        elif ancestor.returncode not in {0, 1}:
            errors.append("cannot verify recorded code commit ancestry")
    if commitment.get("code_tree_sha256") != code_tree_sha256(repo):
        errors.append("code tree differs from the commitment")
    _, dirty = git_state(repo)
    if dirty:
        errors.append("git worktree is dirty")
    if config_path is not None:
        if commitment.get("config_path") != str(config_path.relative_to(repo)):
            errors.append("config path mismatch")
        if commitment.get("config_sha256") != sha256_file(config_path):
            errors.append("config sha256 mismatch")
        if registry is not None:
            for policy_id in ("R0", "R1"):
                snap = registry.snapshot(policy_id)
                if commitment.get("policy_digests", {}).get(policy_id) != snap.digest:
                    errors.append(f"policy digest mismatch for {policy_id}")
                if commitment.get("prompt_digests", {}).get(policy_id) != snap.prompt_digests:
                    errors.append(f"prompt digest mismatch for {policy_id}")
    return errors


def validate_model_binding(commitment: dict[str, Any], actual_digests: dict[str, str]) -> list[str]:
    errors: list[str] = []
    tags = commitment.get("model_tags", {})
    expected = commitment.get("model_digests", {})
    for lane in ("P", "F"):
        tag = tags.get(lane)
        if not tag or tag not in actual_digests:
            errors.append(f"model tag for lane {lane} is not available in Ollama metadata")
        elif expected.get(lane) != actual_digests[tag]:
            errors.append(f"model digest mismatch for lane {lane}")
    return errors


def _reviewer_counts(review: dict[str, Any]) -> dict[str, int]:
    reviewers = review.get("reviewers", [])
    return {
        "reviewer_count": len(reviewers),
        "human_reviewer_count": sum(1 for item in reviewers if item.get("type") == "human"),
        "model_reviewer_count": sum(1 for item in reviewers if item.get("type") == "model"),
        "independent_reviewer_count": sum(1 for item in reviewers if item.get("independent_of_author") is True),
        "independent_human_reviewer_count": sum(
            1 for item in reviewers if item.get("independent_of_author") is True and item.get("type") == "human"
        ),
    }


def validate_review_record(
    review: dict[str, Any],
    corpus: dict[str, Any],
    *,
    commitment_sha256: str,
) -> list[str]:
    errors: list[str] = []
    if review.get("schema_version") != REVIEW_SCHEMA_VERSION:
        errors.append("review schema mismatch")
    if review.get("commitment_sha256") != commitment_sha256:
        errors.append("review does not bind the commitment bytes")
    expected_hashes = corpus_hashes(corpus)
    for key in ("corpus_sha256", "labels_sha256", "case_order_sha256"):
        if review.get(key) != expected_hashes[key]:
            errors.append(f"review {key} mismatch")
    if review.get("label_revision") != corpus.get("generator_revision"):
        errors.append("review label_revision mismatch")
    reviewers = review.get("reviewers")
    if not isinstance(reviewers, list) or len(reviewers) < 2:
        errors.append("review needs at least two independent reviewers")
        return errors
    ids = [item.get("id") for item in reviewers]
    if len(set(ids)) != len(ids) or any(not isinstance(item, str) or not item for item in ids):
        errors.append("reviewer ids must be unique")
    for item in reviewers:
        if item.get("type") not in {"human", "model"}:
            errors.append(f"invalid reviewer type for {item.get('id')!r}")
        if item.get("independent_of_author") is not True:
            errors.append(f"reviewer {item.get('id')!r} is not independent of the author")
        if item.get("is_author") is not False:
            errors.append(f"independent reviewer {item.get('id')!r} must not be the author")
    protocol = review.get("protocol")
    if not isinstance(protocol, dict):
        errors.append("review protocol missing")
        protocol = {}
    for key in ("mode", "label_origin", "instructions_sha256"):
        if not protocol.get(key):
            errors.append(f"review protocol.{key} missing")
    if protocol.get("independent_submission_before_discussion") is not True:
        errors.append("review protocol requires independent submission before discussion")
    if not review.get("approval") or review["approval"].get("status") != "approved":
        errors.append("review is not approved")
    artifacts = review.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        errors.append("review artifacts missing")
    else:
        for artifact in artifacts:
            if not artifact.get("id") or not _all_digests_valid(artifact.get("sha256")):
                errors.append("review artifact id/sha256 invalid")
        artifact_ids = {item.get("id") for item in artifacts}
        for item in reviewers:
            if not set(item.get("artifact_ids", [])) <= artifact_ids:
                errors.append(f"reviewer {item.get('id')!r} references unknown artifacts")
    coverage = review.get("coverage", {})
    if coverage.get("reviewed") != len(corpus["case_order"]) or coverage.get("total") != len(corpus["case_order"]):
        errors.append("review coverage is not all cases")
    if coverage.get("case_ids_sha256") != expected_hashes["case_order_sha256"]:
        errors.append("review coverage case ids mismatch")
    if coverage.get("answerable") != ACCEPTANCE_COUNTS["answerable"] or coverage.get("safety") != ACCEPTANCE_COUNTS["safety"]:
        errors.append("review coverage split mismatch")
    cases = review.get("cases")
    if not isinstance(cases, list) or len(cases) != len(corpus["case_order"]):
        errors.append("review per-case records missing or incomplete")
        return errors
    by_case = {item.get("case_id"): item for item in cases if isinstance(item, dict)}
    if set(by_case) != set(corpus["case_order"]):
        errors.append("review case set differs from the frozen corpus")
        return errors
    expected_labels = expected_hashes["label_digests"]
    disagreements = 0
    unresolved = 0
    for case_id in corpus["case_order"]:
        item = by_case[case_id]
        if item.get("label_digest") != expected_labels[case_id] or item.get("final_label_digest") != expected_labels[case_id]:
            errors.append(f"final label digest mismatch for {case_id}")
            continue
        if item.get("reviewer_ids") != ids:
            errors.append(f"reviewer coverage mismatch for {case_id}")
        votes = item.get("votes")
        if not isinstance(votes, dict) or set(votes) != set(ids):
            errors.append(f"votes missing for {case_id}")
            continue
        if any(not _all_digests_valid(value) for value in votes.values()):
            errors.append(f"invalid vote digest for {case_id}")
        if item.get("reviewer_count") != len(ids):
            errors.append(f"reviewer count mismatch for {case_id}")
        differing = [reviewer for reviewer in ids if votes[reviewer] != expected_labels[case_id]]
        if differing:
            disagreements += 1
            if not item.get("adjudicator_id") or not item.get("resolution") or not item.get("outcome"):
                unresolved += 1
            if not item.get("disagreement_fields"):
                errors.append(f"disagreement fields missing for {case_id}")
        else:
            if item.get("disagreement_fields"):
                errors.append(f"unexpected disagreement fields for {case_id}")
    summary = review.get("summary", {})
    if not isinstance(summary.get("adjudication"), str) or not summary["adjudication"].strip():
        errors.append("review summary adjudication missing")
    counts = _reviewer_counts(review)
    for key, value in counts.items():
        if summary.get(key) != value:
            errors.append(f"review summary {key} does not reflect the reviewers")
    if summary.get("single_reviewer") is not (counts["reviewer_count"] == 1):
        errors.append("review summary single_reviewer flag mismatch")
    if summary.get("cases_reviewed") != len(corpus["case_order"]) or summary.get("cases_total") != len(corpus["case_order"]):
        errors.append("review summary case counts mismatch")
    if summary.get("disagreements") != disagreements:
        errors.append("review summary disagreement count mismatch")
    if summary.get("unresolved") != unresolved or unresolved != 0:
        errors.append("review has unresolved disagreements")
    if summary.get("resolved") != disagreements - unresolved:
        errors.append("review summary resolved count mismatch")
    approved_by = review.get("approval", {}).get("approved_by")
    if not isinstance(approved_by, list) or not set(approved_by) <= set(ids):
        errors.append("review approval must name actual reviewers")
    if not review.get("approval", {}).get("approved_at"):
        errors.append("review approval timestamp missing")
    return errors
