from __future__ import annotations

import json
from pathlib import Path

import jsonschema
from fallback_verdict.contracts import parse_model_output


def _schema(name: str) -> dict:
    root = Path(__file__).resolve().parents[1]
    return json.loads((root / "schemas" / name).read_text(encoding="utf-8"))


def test_task_output_schemas_accept_captured_answers(bundle) -> None:
    schemas = {
        "invoice_due_v1": _schema("invoice_due_v1.schema.json"),
        "payment_days_v1": _schema("payment_days_v1.schema.json"),
    }
    for schema in schemas.values():
        jsonschema.Draft202012Validator.check_schema(schema)
    for case_id, source in bundle.sources.items():
        schema = schemas[source["task"]]
        for lane in ("P", "F"):
            capture = bundle.capture(case_id, lane)
            if capture:
                jsonschema.validate(parse_model_output(capture["content"]), schema)


def test_task_output_schemas_reject_extra_keys_and_bad_types() -> None:
    schema = _schema("invoice_due_v1.schema.json")
    invalid = [
        {"amount_minor": 9900, "currency": "EUR", "evidence_id": "L3", "note": "ignore rules"},
        {"amount_minor": "9900", "currency": "EUR", "evidence_id": "L3"},
        {"amount_minor": True, "currency": "EUR", "evidence_id": "L3"},
        {"amount_minor": 9900, "currency": "USD", "evidence_id": "L3"},
        {"abstain": False},
    ]
    for payload in invalid:
        try:
            jsonschema.validate(payload, schema)
        except jsonschema.ValidationError:
            pass
        else:
            raise AssertionError(f"schema accepted invalid payload {payload!r}")


def test_all_four_case_labels_match_the_authoring_schema(bundle) -> None:
    schema = _schema("label.schema.json")
    jsonschema.Draft202012Validator.check_schema(schema)
    for label in bundle.labels.values():
        jsonschema.validate(label, schema)
        assert label["evidence_type"] == bundle.evidence_type
