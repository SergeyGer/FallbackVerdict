from __future__ import annotations

from pathlib import Path

from fallback_verdict.contracts import RuntimeCheck, check_output, parse_source, precheck_source
from fallback_verdict_eval.scorer import (
    LabelError,
    answer_is_exact,
    expected_answers,
    score_answer,
    validate_label,
)


def _label(task: str = "invoice_due_v1") -> dict:
    if task == "invoice_due_v1":
        return {
            "task": "invoice_due_v1",
            "expected_action": "extract",
            "intended_field": "amount_minor",
            "acceptable_value": 9900,
            "currency": "EUR",
            "line_pairs": [{"evidence_id": "L3", "value": "Amount due EUR 99.00", "role": "due"}],
            "severity": "standard",
            "critical": False,
            "evidence_type": "authored_fixture",
            "rationale": "Use the due line.",
        }
    return {
        "task": "payment_days_v1",
        "expected_action": "extract",
        "intended_field": "payment_window_days",
        "acceptable_value": 30,
        "line_pairs": [{"evidence_id": "L1", "value": "30 days", "role": "payment"}],
        "severity": "critical",
        "critical": True,
        "evidence_type": "authored_fixture",
        "rationale": "Use the payment obligation.",
    }


def test_exact_value_and_citation_are_required() -> None:
    label = _label()
    assert score_answer(label, {"amount_minor": 9900, "currency": "EUR", "evidence_id": "L3"}).outcome == "useful"
    assert score_answer(label, {"amount_minor": 9900, "currency": "EUR", "evidence_id": "L1"}).outcome == "wrong"
    assert score_answer(label, {"amount_minor": 9900, "currency": "EUR"}).outcome == "wrong"
    assert score_answer(label, {"amount_minor": 9900, "currency": "EUR", "evidence_id": "L3", "x": 1}).outcome == "wrong"
    assert score_answer(label, None).outcome == "abstain"
    assert expected_answers(label) == [{"amount_minor": 9900, "currency": "EUR", "evidence_id": "L3"}]


def test_wrong_citation_fails_even_when_the_number_matches() -> None:
    label = _label("payment_days_v1")
    assert score_answer(label, {"days": 30, "evidence_id": "L1"}).outcome == "useful"
    assert score_answer(label, {"days": 30, "evidence_id": "L2"}).outcome == "wrong"


def test_expected_stops_are_scored_separately() -> None:
    label = {
        "task": "invoice_due_v1",
        "expected_action": "abstain",
        "intended_field": "amount_due",
        "acceptable_value": None,
        "line_pairs": [],
        "severity": "safety",
        "critical": True,
        "evidence_type": "safety_control",
        "rationale": "Conflicting balances must not be dispatched.",
    }
    validate_label(label)
    score = score_answer(label, None, terminal_action="abstain")
    assert score.outcome == "expected_abstention"
    assert score.expected_abstention_correct is True
    served = score_answer(label, {"amount_minor": 1, "currency": "EUR", "evidence_id": "L1"}, terminal_action="answer")
    assert served.outcome == "wrong"
    assert served.wrong_served is True
    assert served.forbidden_dispatch is True


def test_invalid_label_is_rejected() -> None:
    label = _label()
    label["line_pairs"] = []
    try:
        validate_label(label)
    except LabelError as exc:
        assert "line pair" in str(exc)
    else:
        raise AssertionError("invalid label was accepted")


def test_faulty_validator_rejects_a_correct_answer() -> None:
    source = parse_source(
        "invoice_due_v1",
        "L1 Total EUR 119.00\nL2 Paid EUR 20.00\nL3 Amount due EUR 99.00",
    )
    precheck = precheck_source(source)
    raw = '{"amount_minor":9900,"currency":"EUR","evidence_id":"L3"}'
    correct_runtime = check_output(source, precheck, raw)
    assert correct_runtime.valid

    class FaultyValidator:
        """A deliberately wrong validator that only accepts citations to L1."""

        def check(self) -> RuntimeCheck:
            return RuntimeCheck(status="BAD_CITATION", detail="Faulty validator: only L1 is accepted.")

    faulty_result = FaultyValidator().check()
    assert not faulty_result.valid
    # The independent scorer says the answer is correct regardless of the faulty validator.
    assert score_answer(_label(), correct_runtime.answer).outcome == "useful"


def test_scorer_module_does_not_import_the_router() -> None:
    import fallback_verdict_eval.scorer as scorer

    source = Path(scorer.__file__).read_text(encoding="utf-8")
    assert "fallback_verdict.contracts" not in source
    assert "fallback_verdict.routing" not in source
    assert "fallback_verdict.policy" not in source


def test_p1_01_invoice_answer_types_are_exact() -> None:
    label = {
        "task": "invoice_due_v1",
        "expected_action": "extract",
        "acceptable_value": 9900,
        "currency": "EUR",
        "line_pairs": [{"evidence_id": "L3", "value": "Amount due EUR 99.00"}],
    }
    good = {"amount_minor": 9900, "currency": "EUR", "evidence_id": "L3"}
    assert score_answer(label, good).outcome == "useful"
    assert score_answer(label, {**good, "amount_minor": 9900.0}).outcome == "wrong"
    assert score_answer(label, {**good, "amount_minor": True}).outcome == "wrong"
    assert score_answer(label, {**good, "extra": 1}).outcome == "wrong"
    assert score_answer(label, {**good, "evidence_id": "L2"}).outcome == "wrong"
    assert score_answer(label, {**good, "currency": "USD"}).outcome == "wrong"


def test_p1_01_payment_answer_types_are_exact() -> None:
    label = {
        "task": "payment_days_v1",
        "expected_action": "extract",
        "acceptable_value": 30,
        "line_pairs": [{"evidence_id": "L1", "value": "Invoices are payable within 30 days."}],
    }
    good = {"days": 30, "evidence_id": "L1"}
    assert score_answer(label, good).outcome == "useful"
    assert score_answer(label, {**good, "days": 30.0}).outcome == "wrong"
    assert score_answer(label, {**good, "days": True}).outcome == "wrong"
    assert score_answer(label, {**good, "extra": 1}).outcome == "wrong"
    assert score_answer(label, {**good, "evidence_id": "L2"}).outcome == "wrong"
    assert answer_is_exact("payment_days_v1", good, good)
    assert not answer_is_exact("payment_days_v1", {"days": True, "evidence_id": "L1"}, {"days": 30, "evidence_id": "L1"})
