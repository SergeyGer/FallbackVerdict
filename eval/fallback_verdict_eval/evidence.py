"""Versioned evidence bundles, checksums and strict JSON loading."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fallback_verdict.contracts import SourceDocument, parse_source
from fallback_verdict.policy import ConfigError, PolicySnapshot, snapshot_from_dict
from fallback_verdict.utils import canonical_json, sha256_bytes

from fallback_verdict_eval.scorer import LabelError, validate_label

BUNDLE_SCHEMA_VERSION = "1.0"
OPTIONAL_STUDY_FILE = "study.json"
REQUIRED_PAYLOAD_FILES = (
    "manifest.json",
    "sources.json",
    "captures.json",
    "labels.json",
    "policies.json",
    "expected_report.json",
)
CHECKSUM_FILE = "checksums.sha256"
_CHECKSUM_LINE = re.compile(r"^([0-9a-f]{64})  ([\w./-]+)$")


class EvidenceError(RuntimeError):
    """The evidence bundle is malformed, incomplete or has been tampered with."""


class StrictJSONError(ValueError):
    pass


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise StrictJSONError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise StrictJSONError(f"non-finite JSON constant {value!r}")


def _loads_strict(raw: str) -> Any:
    try:
        return json.loads(raw, object_pairs_hook=_no_duplicates, parse_constant=_reject_constant)
    except StrictJSONError:
        raise
    except (json.JSONDecodeError, ValueError) as exc:
        raise StrictJSONError(str(exc)) from exc


def load_json_strict(path: Path) -> Any:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise EvidenceError(f"cannot read {path}: {exc}") from exc
    try:
        return _loads_strict(raw)
    except StrictJSONError as exc:
        raise EvidenceError(f"invalid JSON in {path}: {exc}") from exc


def strict_loads(raw: str) -> Any:
    """Strict JSON parse for tests and CLI convenience."""

    return _loads_strict(raw)


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def checksum_lines(root: Path, files: list[str]) -> list[str]:
    lines = []
    for name in sorted(files):
        path = root / name
        if not path.is_file():
            raise EvidenceError(f"cannot checksum missing file {name!r}")
        lines.append(f"{sha256_file(path)}  {name}")
    return lines


def write_checksums(root: Path, files: list[str]) -> Path:
    path = root / CHECKSUM_FILE
    path.write_text("\n".join(checksum_lines(root, files)) + "\n", encoding="utf-8")
    return path


def _parse_checksums(root: Path) -> dict[str, str]:
    path = root / CHECKSUM_FILE
    if not path.is_file():
        raise EvidenceError(f"bundle is missing {CHECKSUM_FILE}")
    entries: dict[str, str] = {}
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        match = _CHECKSUM_LINE.fullmatch(line)
        if not match:
            raise EvidenceError(f"malformed checksum line {line_number} in {CHECKSUM_FILE}")
        digest, name = match.groups()
        candidate = (root / name).resolve()
        if candidate.parent != root.resolve() and root.resolve() not in candidate.parents:
            raise EvidenceError(f"checksum path escapes the bundle: {name!r}")
        if name in entries:
            raise EvidenceError(f"duplicate checksum entry for {name!r}")
        entries[name] = digest
    return entries


def verify_checksums(root: Path) -> dict[str, str]:
    """Verify every file listed in checksums.sha256 and require all payloads."""

    root = root.resolve()
    entries = _parse_checksums(root)
    missing_entries = [name for name in REQUIRED_PAYLOAD_FILES if name not in entries]
    if missing_entries:
        raise EvidenceError(f"checksum manifest is missing required files: {missing_entries}")
    for name, expected in entries.items():
        path = root / name
        if not path.is_file():
            raise EvidenceError(f"file listed in {CHECKSUM_FILE} is missing: {name}")
        actual = sha256_file(path)
        if actual != expected:
            raise EvidenceError(f"checksum mismatch for {name}: expected {expected[:12]}…, got {actual[:12]}…")
    return entries


@dataclass(frozen=True)
class EvidenceBundle:
    root: Path
    manifest: dict[str, Any]
    sources: dict[str, dict[str, Any]]
    captures: dict[str, dict[str, Any]]
    labels: dict[str, dict[str, Any]]
    policy_snapshots: dict[str, PolicySnapshot]
    expected_report: dict[str, Any]
    checksums: dict[str, str]
    study: dict[str, Any] | None = None

    @property
    def case_order(self) -> list[str]:
        return list(self.manifest["case_order"])

    @property
    def evidence_type(self) -> str:
        return str(self.manifest["evidence_type"])

    @property
    def evidence_label(self) -> str:
        return str(self.manifest["evidence_label"])

    @property
    def promotion_evidence(self) -> bool:
        return bool(self.manifest.get("promotion_evidence", False))

    @property
    def base_policy(self) -> str:
        return str(self.manifest["base_policy"])

    @property
    def candidate_policy(self) -> str:
        return str(self.manifest["candidate_policy"])

    def source_document(self, case_id: str) -> SourceDocument:
        source = self.sources[case_id]
        return parse_source(source["task"], source["text"])

    def capture(self, case_id: str, lane: str) -> dict[str, Any] | None:
        value = self.captures.get(case_id, {}).get(lane)
        return value if isinstance(value, dict) else None


def _require_mapping(value: Any, name: str, *, allow_empty: bool = False) -> dict[str, Any]:
    if not isinstance(value, dict) or (not value and not allow_empty):
        raise EvidenceError(f"{name} must be a non-empty JSON object")
    return value


def _validate_manifest(manifest: dict[str, Any]) -> None:
    required = {
        "schema_version",
        "bundle_id",
        "title",
        "evidence_type",
        "evidence_label",
        "case_order",
        "base_policy",
        "candidate_policy",
        "price_card",
        "timing",
        "promotion_evidence",
        "expected_verdict",
    }
    missing = sorted(required - set(manifest))
    if missing:
        raise EvidenceError(f"manifest is missing keys: {missing}")
    if manifest["schema_version"] != BUNDLE_SCHEMA_VERSION:
        raise EvidenceError(
            f"unsupported bundle schema {manifest['schema_version']!r}; expected {BUNDLE_SCHEMA_VERSION!r}"
        )
    if not isinstance(manifest["case_order"], list) or not manifest["case_order"]:
        raise EvidenceError("manifest.case_order must be a non-empty list")
    if len(set(manifest["case_order"])) != len(manifest["case_order"]):
        raise EvidenceError("manifest.case_order must not contain duplicates")
    timing = manifest["timing"]
    if not isinstance(timing, dict):
        raise EvidenceError("manifest.timing must be an object")
    for key in ("fixed_gateway_overhead_ms", "validation_ms_per_attempt"):
        if type(timing.get(key)) is not int or timing[key] < 0:
            raise EvidenceError(f"timing.{key} must be a non-negative integer")
    price_card = manifest["price_card"]
    if not isinstance(price_card, dict) or not isinstance(price_card.get("per_attempt_microusd"), dict):
        raise EvidenceError("manifest.price_card.per_attempt_microusd must be an object")
    if not isinstance(manifest["expected_verdict"], str):
        raise EvidenceError("manifest.expected_verdict must be a string")


def _load_manifest_policy_data(root: Path) -> tuple[dict[str, Any], dict[str, dict[str, Any]], dict[str, dict[str, Any]], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    manifest = _require_mapping(load_json_strict(root / "manifest.json"), "manifest.json")
    _validate_manifest(manifest)
    sources = _require_mapping(load_json_strict(root / "sources.json"), "sources.json")
    captures = _require_mapping(load_json_strict(root / "captures.json"), "captures.json")
    labels = _require_mapping(load_json_strict(root / "labels.json"), "labels.json")
    policies_raw = _require_mapping(load_json_strict(root / "policies.json"), "policies.json")
    return manifest, sources, captures, labels, policies_raw


def load_bundle(root: str | Path, *, verify_integrity: bool = True) -> EvidenceBundle:
    root = Path(root).resolve()
    if not root.is_dir():
        raise EvidenceError(f"bundle directory does not exist: {root}")
    checksums: dict[str, str] = {}
    if verify_integrity:
        checksums = verify_checksums(root)
    manifest, sources, captures, labels, policies_raw = _load_manifest_policy_data(root)
    expected_report = _require_mapping(load_json_strict(root / "expected_report.json"), "expected_report.json")
    study: dict[str, Any] | None = None
    study_file = manifest.get("study_file")
    if study_file is not None:
        if not isinstance(study_file, str) or not study_file or "/" in study_file or "\\" in study_file:
            raise EvidenceError("manifest.study_file must be a plain file name")
        if study_file not in checksums:
            raise EvidenceError(f"study file {study_file!r} is not covered by {CHECKSUM_FILE}")
        study = _require_mapping(load_json_strict(root / study_file), study_file)
    case_order: list[str] = list(manifest["case_order"])
    if set(sources) != set(case_order):
        raise EvidenceError("sources.json keys must match manifest.case_order exactly")
    if set(captures) != set(case_order):
        raise EvidenceError("captures.json keys must match manifest.case_order exactly")
    if set(labels) != set(case_order):
        raise EvidenceError("labels.json keys must match manifest.case_order exactly")

    snapshots: dict[str, PolicySnapshot] = {}
    for policy_id, raw in policies_raw.items():
        try:
            snapshots[policy_id] = snapshot_from_dict(raw) if isinstance(raw, dict) else snapshot_from_dict({"id": policy_id})
        except ConfigError as exc:
            raise EvidenceError(f"invalid policy snapshot {policy_id!r}: {exc}") from exc
    for policy_id in (manifest["base_policy"], manifest["candidate_policy"]):
        if policy_id not in snapshots:
            raise EvidenceError(f"manifest references missing policy snapshot {policy_id!r}")

    price_card = manifest["price_card"]
    unit = price_card.get("unit")
    revision = price_card.get("revision")
    charges = price_card["per_attempt_microusd"]
    for policy in snapshots.values():
        for provider_id in (policy.policy.primary, policy.policy.fallback):
            if provider_id not in policy.providers:
                raise EvidenceError(f"snapshot {policy.id!r} is missing state for provider {provider_id!r}")
            provider = policy.providers[provider_id]
            pricing = provider.get("pricing")
            if not isinstance(pricing, dict):
                raise EvidenceError(f"snapshot {policy.id!r} provider {provider_id!r} has no pricing")
            if pricing.get("unit") != unit or pricing.get("revision") != revision:
                raise EvidenceError(f"price card {unit!r}/{revision!r} does not match snapshot {policy.id!r}")
            expected = charges.get(provider_id)
            if type(expected) is not int or expected < 0:
                raise EvidenceError(f"price card is missing integer charge for provider {provider_id!r}")
            if pricing.get("fixed_microusd") != expected:
                raise EvidenceError(f"price card charge for {provider_id!r} disagrees with snapshot {policy.id!r}")
            if pricing.get("input_microusd_per_million", 0) or pricing.get("output_microusd_per_million", 0):
                raise EvidenceError("four-case fixture price cards must use fixed per-attempt charges only")

    for case_id in case_order:
        source = sources[case_id]
        if not isinstance(source, dict):
            raise EvidenceError(f"source {case_id} must be an object")
        if source.get("task") not in {"invoice_due_v1", "payment_days_v1"}:
            raise EvidenceError(f"source {case_id} has an unsupported task")
        text = source.get("text")
        if not isinstance(text, str):
            raise EvidenceError(f"source {case_id} must contain text")
        try:
            parse_source(source["task"], text)
        except Exception as exc:
            raise EvidenceError(f"source {case_id} is invalid: {exc}") from exc
        label = labels[case_id]
        try:
            validate_label(label)
        except LabelError as exc:
            raise EvidenceError(f"label {case_id} is invalid: {exc}") from exc
        if label.get("task") != source.get("task"):
            raise EvidenceError(f"label {case_id} task does not match its source")
        if label.get("evidence_type") and label["evidence_type"] != manifest["evidence_type"]:
            raise EvidenceError(f"label {case_id} evidence_type does not match the bundle")
        capture_set = captures[case_id]
        if not isinstance(capture_set, dict):
            raise EvidenceError(f"captures {case_id} must be an object")
        for lane in ("P", "F"):
            capture = capture_set.get(lane)
            if capture is None:
                continue
            if not isinstance(capture, dict):
                raise EvidenceError(f"capture {case_id}/{lane} must be an object")
            if type(capture.get("service_ms")) is not int or capture["service_ms"] < 0:
                raise EvidenceError(f"capture {case_id}/{lane} requires non-negative integer service_ms")
            status = capture.get("http_status", 200)
            if type(status) is not int:
                raise EvidenceError(f"capture {case_id}/{lane} http_status must be an integer")
            if status == 200 and not isinstance(capture.get("content"), str):
                raise EvidenceError(f"capture {case_id}/{lane} requires raw string content")

    return EvidenceBundle(
        root=root,
        manifest=manifest,
        sources=sources,
        captures=captures,
        labels=labels,
        policy_snapshots=snapshots,
        expected_report=expected_report,
        checksums=checksums,
        study=study,
    )


def canonical_digest(value: Any) -> str:
    return sha256_bytes(canonical_json(value).encode("utf-8"))
