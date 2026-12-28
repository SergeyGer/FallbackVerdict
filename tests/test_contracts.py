from __future__ import annotations

import pytest
from fallback_verdict.contracts import (
    CheckStatus,
    SourceInputError,
    check_output,
    parse_model_output,
    parse_source,
    precheck_source,
)


def _prepared(task: str, text: str):
    source = parse_source(task, text)
    return source, precheck_source(source)


INVOICE = "L1 Total EUR 119.00\nL2 Paid EUR 20.00\nL3 Amount due EUR 99.00"
PAYMENT = (
    "L1 Invoices are payable within 30 days.\n"
    "L2 Either party may terminate with 60 days’ notice."
)


def test_invoice_precheck_reads_explicit_balances() -> None:
    source, check = _prepared("invoice_due_v1", INVOICE)
    assert check.proceeds
    assert check.invoice is not None
    assert (check.invoice.total_minor, check.invoice.paid_minor, check.invoice.due_minor) == (11900, 2000, 9900)
    assert check.invoice.due_lines == ("L3",)
    assert source.lines["L2"] == "Paid EUR 20.00"


def test_primary_total_is_rejected_with_due_mismatch() -> None:
    source, precheck = _prepared("invoice_due_v1", INVOICE)
    result = check_output(source, precheck, '{"amount_minor":11900,"currency":"EUR","evidence_id":"L1"}')
    assert result.status == CheckStatus.DUE_MISMATCH.value
    assert result.answer is None


def test_fallback_cites_the_due_amount_and_passes() -> None:
    source, precheck = _prepared("invoice_due_v1", INVOICE)
    result = check_output(source, precheck, '{"amount_minor":9900,"currency":"EUR","evidence_id":"L3"}')
    assert result.status == CheckStatus.PASS.value
    assert result.answer == {"amount_minor": 9900, "currency": "EUR", "evidence_id": "L3"}


def test_invented_citation_is_rejected() -> None:
    source, precheck = _prepared("invoice_due_v1", INVOICE)
    result = check_output(source, precheck, '{"amount_minor":9900,"currency":"EUR","evidence_id":"L99"}')
    assert result.status == CheckStatus.BAD_CITATION.value


def test_wrong_amount_on_due_line_is_rejected() -> None:
    source, precheck = _prepared("invoice_due_v1", INVOICE)
    result = check_output(source, precheck, '{"amount_minor":9800,"currency":"EUR","evidence_id":"L3"}')
    assert result.status == CheckStatus.DUE_MISMATCH.value


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("L1 Total EUR 119.00\nL2 Paid EUR 20.00\nL3 Amount due EUR 90.00", "INCONSISTENT_ARITHMETIC"),
        ("L1 Total EUR 100.00\nL2 Total EUR 110.00\nL3 Amount due EUR 100.00", "CONFLICTING_BALANCE"),
        ("L1 Total EUR 100.00\nL2 Paid EUR 20.00\nL3 Amount due USD 80.00", "UNSUPPORTED_CURRENCY"),
        ("L1 Total EUR 100.00\nL2 Paid EUR 20.00", "MISSING_DUE"),
        ("L1 Amount due EUR 50.00\nL2 Amount due EUR 60.00", "CONFLICTING_BALANCE"),
    ],
)
def test_invoice_input_conditions_abstain_before_dispatch(text: str, reason: str) -> None:
    _, precheck = _prepared("invoice_due_v1", text)
    assert not precheck.proceeds
    assert precheck.reason == reason


def test_invoice_without_paid_line_accepts_an_explicit_due_line() -> None:
    _, precheck = _prepared("invoice_due_v1", "L1 Total EUR 100.00\nL2 Amount due EUR 100.00")
    assert precheck.proceeds
    assert precheck.invoice is not None
    assert precheck.invoice.paid_minor is None


def test_payment_runtime_check_accepts_both_durations_but_records_signal() -> None:
    source, precheck = _prepared("payment_days_v1", PAYMENT)
    assert precheck.multiple_durations
    primary = check_output(source, precheck, '{"days":30,"evidence_id":"L1"}')
    fallback = check_output(source, precheck, '{"days":60,"evidence_id":"L2"}')
    assert primary.status == fallback.status == CheckStatus.PASS.value
    assert "MULTIPLE_DURATIONS" in primary.codes
    assert "MULTIPLE_DURATIONS" in fallback.codes
    assert fallback.answer == {"days": 60, "evidence_id": "L2"}


def test_payment_wrong_citation_and_schema() -> None:
    source, precheck = _prepared("payment_days_v1", PAYMENT)
    bad_citation = check_output(source, precheck, '{"days":30,"evidence_id":"L2"}')
    assert bad_citation.status == CheckStatus.BAD_CITATION.value
    extra = check_output(source, precheck, '{"days":30,"evidence_id":"L1","note":"x"}')
    assert extra.status == CheckStatus.SCHEMA_INVALID.value
    boolean = check_output(source, precheck, '{"days":true,"evidence_id":"L1"}')
    assert boolean.status == CheckStatus.SCHEMA_INVALID.value
    out_of_range = check_output(source, precheck, '{"days":366,"evidence_id":"L1"}')
    assert out_of_range.status == CheckStatus.SCHEMA_INVALID.value


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("L1 Payment is due on receipt.", "NO_DURATION"),
        ("L1 Payment is due in 400 days.", "UNSUPPORTED_DURATION"),
    ],
)
def test_payment_input_conditions_abstain_before_dispatch(text: str, reason: str) -> None:
    _, precheck = _prepared("payment_days_v1", text)
    assert not precheck.proceeds
    assert precheck.reason == reason


def test_payment_with_out_of_range_distractor_still_prechecks() -> None:
    _, precheck = _prepared("payment_days_v1", "L1 Payment is due in 30 days.\nL2 Notice is 400 days.")
    assert precheck.proceeds
    assert precheck.multiple_durations
    assert precheck.durations == (30, 400)


def test_declared_abstention_is_its_own_terminal() -> None:
    source, precheck = _prepared("payment_days_v1", "L1 No duration is stated.")
    # parse works; precheck would abstain before dispatch, so build a proceeding source directly.
    source, precheck = _prepared("payment_days_v1", "L1 Payment is due in 30 days.")
    result = check_output(source, precheck, '{"abstain":true}')
    assert result.status == "ABSTAIN"
    assert result.abstained
    assert result.terminal_for_request


def test_abstain_boolean_false_is_invalid() -> None:
    source, precheck = _prepared("payment_days_v1", "L1 Payment is due in 30 days.")
    result = check_output(source, precheck, '{"abstain":false}')
    assert result.status == "SCHEMA_INVALID"


@pytest.mark.parametrize(
    ("raw", "status"),
    [
        ('{"days":30,"days":30,"evidence_id":"L1"}', "INVALID_JSON"),
        ('{"days":30,"evidence_id":"L1"} trailing', "INVALID_JSON"),
        ('{"days":30,"evidence_id":"L1","x":NaN}', "INVALID_JSON"),
        ('["days",30]', "SCHEMA_INVALID"),
        ('{"days":30,"evidence_id":"L1","extra":1}', "SCHEMA_INVALID"),
    ],
)
def test_strict_output_parsing(raw: str, status: str) -> None:
    source, precheck = _prepared("payment_days_v1", "L1 Payment is due in 30 days.")
    assert check_output(source, precheck, raw).status == status


def test_parse_model_output_rejects_duplicate_keys() -> None:
    with pytest.raises(Exception) as excinfo:
        parse_model_output('{"days":30,"days":60}')
    assert "Duplicate" in str(excinfo.value)


def test_invented_line_ids_and_urls_are_rejected() -> None:
    with pytest.raises(SourceInputError) as excinfo:
        parse_source("invoice_due_v1", "L2 Total EUR 1.00")
    assert excinfo.value.code == "LINE_SEQUENCE"
    with pytest.raises(SourceInputError) as excinfo:
        parse_source("invoice_due_v1", "L1 Total EUR 1.00\nL1 Paid EUR 0.00")
    assert excinfo.value.code == "LINE_SEQUENCE"
    with pytest.raises(SourceInputError) as excinfo:
        parse_source("invoice_due_v1", "L1 See https://example.com/invoice")
    assert excinfo.value.code == "URL_NOT_ALLOWED"


def test_empty_and_malformed_sources_are_rejected() -> None:
    with pytest.raises(SourceInputError):
        parse_source("invoice_due_v1", "")
    with pytest.raises(SourceInputError):
        parse_source("invoice_due_v1", "Total EUR 1.00")
    with pytest.raises(SourceInputError):
        parse_source("invoice_due_v1", "L1 Total EUR 1.00\n\nL2 Paid EUR 0.00")
