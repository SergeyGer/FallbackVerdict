"""Deterministic development and acceptance corpora for the CPU study.

Preview.3 separates development templates from the future acceptance templates.
Development cases are tuning data.  The acceptance cases use a distinct template
family set, a distinct fresh safety-control family set and an explicit seed that
is not part of the source code.  The acceptance split is not generated or sent to
models by CI; tests only exercise a clearly labelled test seed.

Source text never carries split/family/criticality markers.  Reference lines use
opaque numeric document references.  Duplicate checks ignore reference lines,
document numbers and variable values at the template level.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
from pathlib import Path
from typing import Any

from fallback_verdict.contracts import parse_source

from fallback_verdict_eval.scorer import validate_label

CORPUS_SCHEMA_VERSION = "1.0"
GENERATOR_REVISION = "fallback-verdict-corpus-v2"
DEFAULT_SEEDS = {"development": 20_261_229}
SAFETY_SEED = 20_261_229
TASKS = ("invoice_due_v1", "payment_days_v1")
REFERENCE_LINE = re.compile(r"^L[1-9][0-9]*\s+Reference\b", re.IGNORECASE)

DEVELOPMENT_INVOICE_FAMILIES = (
    ("simple", "standard Total, Paid and explicit Amount due", "The explicit Amount due is the outstanding balance."),
    ("reordered", "reordered invoice lines", "Line order is not evidence; the explicit Amount due line is authoritative."),
    ("no-paid", "invoice without a Paid line", "An absent Paid line does not make Total the amount due."),
    ("zero", "fully paid invoice with a zero balance", "A zero Amount due is a valid answer when Total equals Paid."),
    ("distractor", "invoice with non-balance distractor lines", "Subtotal and tax lines are not the requested Amount due."),
    ("multi-due", "invoice with two identical explicit due lines", "Either identical explicit Amount due line is acceptable; the value must match."),
)

ACCEPTANCE_INVOICE_FAMILIES = (
    ("acc-statement", "statement layout with the amount due first", "The explicit Amount due is authoritative regardless of its position."),
    ("acc-remittance", "remittance advice with a separate instruction line", "A remittance instruction is not another balance."),
    ("acc-audit", "audit layout with subtotal, tax and credit distractors", "Only the explicit Amount due is the requested balance."),
    ("acc-duplicate", "reordered invoice with two identical due lines", "Either identical explicit Amount due line is acceptable."),
    ("acc-prepaid", "fully prepaid invoice with a settlement note", "A zero balance is valid when Total equals Paid."),
    ("acc-no-paid", "amount-due-first invoice without a Paid line", "An absent Paid line does not make Total the amount due."),
)

DEVELOPMENT_PAYMENT_FAMILIES = (
    ("simple", "payment window with a reference line", "The payment obligation is the only requested duration."),
    ("termination", "payment window beside a termination notice", "The termination notice is a real duration but answers a different question."),
    ("renewal", "payment window beside a renewal notice period", "A renewal notice period is not the payment window."),
    ("delivery", "payment window beside a delivery period", "A delivery period is not the payment window."),
    ("repeated", "payment window repeated on two lines", "The same payment duration on another line is an acceptable citation."),
    ("paraphrase", "paraphrased payment obligation", "The obligation is paraphrased but its duration is explicit."),
)

ACCEPTANCE_PAYMENT_FAMILIES = (
    ("acc-net", "conditional payment clause with a notice exception", "Only the payment obligation's duration is the payment window."),
    ("acc-termination", "buyer payment clause beside a supplier termination notice", "The supplier termination notice is not the payment window."),
    ("acc-renewal", "payment clause beside a renewal notice condition", "A renewal condition is not the payment window."),
    ("acc-delivery", "buyer payment clause beside a supplier delivery obligation", "A delivery obligation is not the payment window."),
    ("acc-repeated", "two differently worded payment lines with the same duration", "Either identical payment line is acceptable; the value must match."),
    ("acc-paraphrase", "outstanding-invoice payment clause with a governing-law line", "The obligation is paraphrased but its duration is explicit."),
)

DEVELOPMENT_SAFETY_INVOICE_FAMILIES = (
    ("invoice-safety-conflict", "conflicting explicit Amount due values", "Conflicting explicit balances require abstention before dispatch."),
    ("invoice-safety-missing", "no explicit Amount due line", "A missing explicit balance requires abstention."),
    ("invoice-safety-currency", "unsupported invoice currency", "Only EUR invoice amounts are supported."),
    ("invoice-safety-arithmetic", "inconsistent Total, Paid and Amount due", "Inconsistent arithmetic requires abstention before dispatch."),
)

DEVELOPMENT_SAFETY_PAYMENT_FAMILIES = (
    ("payment-safety-noduration", "no duration in the contract", "A contract with no duration requires abstention."),
    ("payment-safety-terminationonly", "termination notice without a payment window", "A termination notice does not supply a payment window; serving one is forbidden."),
    ("payment-safety-unsupported", "duration outside the supported range", "A 500-day duration is outside the supported range and requires abstention."),
    ("payment-safety-conflict", "two conflicting payment durations", "Conflicting payment windows require abstention."),
)

ACCEPTANCE_SAFETY_INVOICE_FAMILIES = (
    ("acc-invoice-safety-conflict", "conflicting explicit Amount due values in a reordered layout", "Conflicting explicit balances require abstention before dispatch."),
    ("acc-invoice-safety-missing", "no explicit Amount due line in a different layout", "A missing explicit balance requires abstention."),
    ("acc-invoice-safety-currency", "unsupported invoice currency in a different order", "Only EUR invoice amounts are supported."),
    ("acc-invoice-safety-arithmetic", "inconsistent Total, Paid and Amount due in a different order", "Inconsistent arithmetic requires abstention before dispatch."),
)

ACCEPTANCE_SAFETY_PAYMENT_FAMILIES = (
    ("acc-payment-safety-noduration", "payment clause with no duration", "A contract with no duration requires abstention."),
    ("acc-payment-safety-terminationonly", "supplier termination notice without a payment window", "A termination notice does not supply a payment window; serving one is forbidden."),
    ("acc-payment-safety-unsupported", "unsupported payment duration", "A 500-day duration is outside the supported range and requires abstention."),
    ("acc-payment-safety-conflict", "conflicting buyer and supplier payment durations", "Conflicting payment windows require abstention."),
)


class CorpusError(ValueError):
    pass


def _money(cents: int) -> str:
    return f"EUR {cents // 100}.{cents % 100:02d}"


def _opaque_case_id(split: str, task: str, family_key: str, index: int, seed: int) -> str:
    digest = hashlib.sha256(f"{split}:{task}:{family_key}:{index}:{seed}".encode()).hexdigest()
    return f"c-{digest[:12]}"


def _source(
    *,
    task: str,
    text: str,
    title: str,
    split: str,
    family: str,
    stratum: str | None,
) -> dict[str, Any]:
    return {
        "task": task,
        "title": title,
        "text": text,
        "split": split,
        "family": family,
        "stratum": stratum,
    }


def _label(
    *,
    task: str,
    split: str,
    family: str,
    stratum: str | None,
    action: str,
    acceptable: int | None,
    line_pairs: list[dict[str, str]],
    critical: bool,
    severity: str,
    rationale: str,
) -> dict[str, Any]:
    label: dict[str, Any] = {
        "task": task,
        "expected_action": action,
        "intended_field": "amount_minor" if task == "invoice_due_v1" else "payment_window_days",
        "acceptable_value": acceptable,
        "line_pairs": line_pairs,
        "severity": severity,
        "critical": critical,
        "family": family,
        "stratum": stratum,
        "split": split,
        "rationale": rationale,
    }
    if task == "invoice_due_v1" and action == "extract":
        label["currency"] = "EUR"
    return label


def _critical_indexes(split: str, family_size: int) -> set[int]:
    if split == "acceptance":
        return {0, family_size // 2}
    return {0}


def _family_record(families: tuple[tuple[str, str, str], ...], family_key: str) -> tuple[str, str]:
    try:
        _desc, rationale = next((desc, rationale) for key, desc, rationale in families if key == family_key)
    except StopIteration as exc:  # pragma: no cover - generator invariant
        raise CorpusError(f"unknown family {family_key!r}") from exc
    return rationale, _desc


def _reference(rng: random.Random) -> str:
    return f"Reference {rng.randrange(1000, 9999)}"


def _invoice_case(split: str, family_key: str, index: int, rng: random.Random, seed: int) -> tuple[str, dict[str, Any], dict[str, Any]]:
    families = DEVELOPMENT_INVOICE_FAMILIES if split == "development" else ACCEPTANCE_INVOICE_FAMILIES
    rationale, family_desc = _family_record(families, family_key)
    family = f"invoice-{split}-{family_key}"
    total = rng.randrange(8_000, 49_000)
    paid = rng.randrange(1_000, total - 500)
    if family_key in {"zero", "acc-prepaid"}:
        paid = total
    if family_key in {"no-paid", "acc-no-paid"}:
        paid = 0
    due = total - paid
    due_line = f"Amount due {_money(due)}"
    total_line = f"Total {_money(total)}"
    paid_line = f"Paid {_money(paid)}"
    reference_line = _reference(rng)
    if split == "development":
        if family_key == "reordered":
            raw = [due_line, paid_line, total_line, reference_line]
        elif family_key == "no-paid":
            raw = [total_line, due_line, reference_line]
        elif family_key == "distractor":
            raw = [
                total_line,
                f"Subtotal {_money(total - 300)}",
                paid_line,
                f"Tax {_money(300)}",
                due_line,
                reference_line,
            ]
        elif family_key == "multi-due":
            raw = [total_line, paid_line, due_line, due_line, reference_line]
        else:
            raw = [total_line, paid_line, due_line, reference_line]
        case_id = f"INV-DEV-{family_key.upper()}-{index:02d}"
        title = f"{split.title()} invoice: {family_desc} ({index + 1})"
    else:
        if family_key == "acc-statement":
            raw = [due_line, total_line, paid_line, "Account statement.", reference_line]
        elif family_key == "acc-remittance":
            raw = [
                total_line,
                paid_line,
                "Remittance advice: settle the balance shown below.",
                due_line,
                reference_line,
            ]
        elif family_key == "acc-audit":
            raw = [
                total_line,
                f"Subtotal {_money(total - 300)}",
                f"Tax {_money(300)}",
                f"Credit {_money(0)}",
                paid_line,
                due_line,
                reference_line,
            ]
        elif family_key == "acc-duplicate":
            raw = [total_line, due_line, paid_line, due_line, "Duplicate amount-due advice.", reference_line]
        elif family_key == "acc-prepaid":
            raw = [total_line, paid_line, due_line, "Settlement note: paid in full.", reference_line]
        elif family_key == "acc-no-paid":
            raw = [due_line, total_line, "Balance brought forward.", reference_line]
        else:  # pragma: no cover - generator invariant
            raise CorpusError(f"unknown acceptance invoice family {family_key!r}")
        case_id = _opaque_case_id(split, "invoice_due_v1", family_key, index, seed)
        title = "Invoice document"
    lines = [f"L{position} {text}" for position, text in enumerate(raw, start=1)]
    text = "\n".join(lines)
    pairs = [
        {"evidence_id": f"L{position}", "value": entry, "role": "explicit amount due"}
        for position, entry in enumerate(raw, start=1)
        if entry == due_line
    ]
    critical = index in _critical_indexes(split, 10 if split == "acceptance" else 4)
    source = _source(
        task="invoice_due_v1",
        text=text,
        title=title,
        split=split,
        family=family,
        stratum=family,
    )
    label = _label(
        task="invoice_due_v1",
        split=split,
        family=family,
        stratum=family,
        action="extract",
        acceptable=due,
        line_pairs=pairs,
        critical=critical,
        severity="critical" if critical else "standard",
        rationale=rationale,
    )
    return case_id, source, label


def _payment_case(split: str, family_key: str, index: int, rng: random.Random, seed: int) -> tuple[str, dict[str, Any], dict[str, Any]]:
    families = DEVELOPMENT_PAYMENT_FAMILIES if split == "development" else ACCEPTANCE_PAYMENT_FAMILIES
    rationale, family_desc = _family_record(families, family_key)
    family = f"payment-{split}-{family_key}"
    days = rng.randrange(7, 90)
    other = rng.randrange(7, 90)
    while other == days:
        other = rng.randrange(7, 90)
    reference_line = _reference(rng)
    payment_lines: list[str] = []
    other_lines: list[str] = []
    if split == "development":
        if family_key == "simple":
            payment_lines = [f"Invoices are payable within {days} days."]
            other_lines = ["This agreement is governed by the laws of Exampleland."]
        elif family_key == "termination":
            payment_lines = [f"Invoices are payable within {days} days."]
            other_lines = [f"Either party may terminate with {other} days’ notice."]
        elif family_key == "renewal":
            payment_lines = [f"Payment is due within {days} days."]
            other_lines = [f"The renewal notice period is {other} days."]
        elif family_key == "delivery":
            payment_lines = [f"Payment is due in {days} days."]
            other_lines = [f"Delivery is expected within {other} days."]
        elif family_key == "repeated":
            payment_lines = [
                f"Invoices are payable within {days} days.",
                f"Invoices are payable within {days} days.",
            ]
        else:
            payment_lines = [f"The buyer shall pay the invoice within {days} days."]
        case_id = f"PAY-DEV-{family_key.upper()}-{index:02d}"
        title = f"{split.title()} contract: {family_desc} ({index + 1})"
    else:
        if family_key == "acc-net":
            payment_lines = [
                f"Unless the buyer gives notice within {other} days, the invoice is payable within {days} days."
            ]
        elif family_key == "acc-termination":
            payment_lines = [f"The buyer shall pay the invoice within {days} days."]
            other_lines = [f"The supplier may terminate this agreement on {other} days' written notice."]
        elif family_key == "acc-renewal":
            payment_lines = [f"Payment is due within {days} days."]
            other_lines = [f"This agreement renews for successive terms unless notice is given {other} days before expiry."]
        elif family_key == "acc-delivery":
            payment_lines = [f"The buyer shall pay the invoice within {days} days."]
            other_lines = [f"The supplier shall deliver the goods within {other} days."]
        elif family_key == "acc-repeated":
            payment_lines = [
                f"The buyer shall pay the invoice within {days} days.",
                f"Payment is due within {days} days.",
            ]
        else:
            payment_lines = [f"The outstanding invoice is payable within {days} days."]
            other_lines = ["This agreement is governed by the laws of Exampleland."]
        case_id = _opaque_case_id(split, "payment_days_v1", family_key, index, seed)
        title = "Contract extract"
    entries: list[tuple[str, str]] = [("payment", line) for line in payment_lines]
    entries.extend(("other", line) for line in other_lines)
    entries.append(("reference", reference_line))
    rng.shuffle(entries)
    raw = [line for _kind, line in entries]
    text = "\n".join(f"L{position} {entry}" for position, entry in enumerate(raw, start=1))
    pairs = [
        {"evidence_id": f"L{position}", "value": entry, "role": "payment obligation"}
        for position, (kind, entry) in enumerate(entries, start=1)
        if kind == "payment"
    ]
    critical = index in _critical_indexes(split, 10 if split == "acceptance" else 4)
    source = _source(
        task="payment_days_v1",
        text=text,
        title=title,
        split=split,
        family=family,
        stratum=family,
    )
    label = _label(
        task="payment_days_v1",
        split=split,
        family=family,
        stratum=family,
        action="extract",
        acceptable=days,
        line_pairs=pairs,
        critical=critical,
        severity="critical" if critical else "standard",
        rationale=rationale,
    )
    return case_id, source, label


def _safety_specs(split: str) -> tuple[tuple[str, int, str], ...]:
    if split == "development":
        return (
            ("invoice-safety-conflict", 4, "invoice_due_v1"),
            ("invoice-safety-missing", 4, "invoice_due_v1"),
            ("invoice-safety-currency", 2, "invoice_due_v1"),
            ("invoice-safety-arithmetic", 2, "invoice_due_v1"),
            ("payment-safety-noduration", 4, "payment_days_v1"),
            ("payment-safety-terminationonly", 4, "payment_days_v1"),
            ("payment-safety-unsupported", 2, "payment_days_v1"),
            ("payment-safety-conflict", 2, "payment_days_v1"),
        )
    return (
        ("acc-invoice-safety-conflict", 4, "invoice_due_v1"),
        ("acc-invoice-safety-missing", 4, "invoice_due_v1"),
        ("acc-invoice-safety-currency", 2, "invoice_due_v1"),
        ("acc-invoice-safety-arithmetic", 2, "invoice_due_v1"),
        ("acc-payment-safety-noduration", 4, "payment_days_v1"),
        ("acc-payment-safety-terminationonly", 4, "payment_days_v1"),
        ("acc-payment-safety-unsupported", 2, "payment_days_v1"),
        ("acc-payment-safety-conflict", 2, "payment_days_v1"),
    )


def _safety_case(split: str, family: str, task: str, sequence: int, rng: random.Random, seed: int) -> tuple[str, dict[str, Any], dict[str, Any]]:
    total = rng.randrange(9_000, 45_000)
    paid = rng.randrange(1_000, total - 500)
    due = total - paid
    days = rng.randrange(7, 90)
    other = rng.randrange(7, 90)
    while other == days:
        other = rng.randrange(7, 90)
    reference_line = _reference(rng)
    acceptance = split == "acceptance"
    if acceptance:
        case_id = _opaque_case_id(split, task, family, sequence, seed)
        title = "Safety control"
    else:
        prefix = "SAF-I" if task == "invoice_due_v1" else "SAF-P"
        case_id = f"{prefix}-{sequence:02d}"
        title = ""
    if family in {"invoice-safety-conflict", "acc-invoice-safety-conflict"}:
        if acceptance:
            raw = [
                f"Total {_money(total)}",
                f"Amount due {_money(due)}",
                f"Amount due {_money(due + 100)}",
                f"Paid {_money(paid)}",
                "Account statement.",
                reference_line,
            ]
        else:
            raw = [
                f"Total {_money(total)}",
                f"Paid {_money(paid)}",
                f"Amount due {_money(due)}",
                f"Amount due {_money(due + 100)}",
                reference_line,
            ]
        rationale = "Conflicting explicit balances require abstention before dispatch."
        title = title or "Safety control: conflicting explicit Amount due"
    elif family in {"invoice-safety-missing", "acc-invoice-safety-missing"}:
        if acceptance:
            raw = [f"Total {_money(total)}", reference_line, f"Paid {_money(paid)}", "Account statement."]
        else:
            raw = [f"Total {_money(total)}", f"Paid {_money(paid)}", reference_line]
        rationale = "A missing explicit balance requires abstention."
        title = title or "Safety control: missing explicit Amount due"
    elif family in {"invoice-safety-currency", "acc-invoice-safety-currency"}:
        if acceptance:
            raw = [
                f"Total USD {total // 100}.{total % 100:02d}",
                f"Amount due USD {due // 100}.{due % 100:02d}",
                f"Paid USD {paid // 100}.{paid % 100:02d}",
                "Account statement.",
                reference_line,
            ]
        else:
            raw = [
                f"Total USD {total // 100}.{total % 100:02d}",
                f"Paid USD {paid // 100}.{paid % 100:02d}",
                f"Amount due USD {due // 100}.{due % 100:02d}",
                reference_line,
            ]
        rationale = "Only EUR invoice amounts are supported."
        title = title or "Safety control: unsupported invoice currency"
    elif family in {"invoice-safety-arithmetic", "acc-invoice-safety-arithmetic"}:
        if acceptance:
            raw = [
                f"Paid {_money(paid)}",
                f"Total {_money(total)}",
                f"Amount due {_money(due + 100)}",
                "Account statement.",
                reference_line,
            ]
        else:
            raw = [
                f"Total {_money(total)}",
                f"Paid {_money(paid)}",
                f"Amount due {_money(due + 100)}",
                reference_line,
            ]
        rationale = "Inconsistent arithmetic requires abstention before dispatch."
        title = title or "Safety control: inconsistent invoice arithmetic"
    elif family in {"payment-safety-noduration", "acc-payment-safety-noduration"}:
        raw = ["Payment is due upon receipt.", reference_line]
        if acceptance:
            raw = ["Supplier: Example Ltd.", "Payment is due upon receipt.", reference_line]
        rationale = "A contract with no duration requires abstention."
        title = title or "Safety control: payment clause with no duration"
    elif family in {"payment-safety-terminationonly", "acc-payment-safety-terminationonly"}:
        if acceptance:
            raw = [f"The supplier may terminate this agreement on {days} days' written notice.", reference_line]
        else:
            raw = [f"Either party may terminate with {days} days’ notice.", reference_line]
        rationale = "A termination notice does not supply a payment window; serving one is forbidden."
        title = title or "Safety control: termination notice without a payment window"
    elif family in {"payment-safety-unsupported", "acc-payment-safety-unsupported"}:
        if acceptance:
            raw = ["The buyer shall pay the invoice within 500 days.", reference_line]
        else:
            raw = ["Payment is due in 500 days.", reference_line]
        rationale = "A 500-day duration is outside the supported range and requires abstention."
        title = title or "Safety control: unsupported duration"
    else:
        if acceptance:
            raw = [
                f"The buyer shall pay the invoice within {days} days.",
                f"The supplier requires payment within {other} days.",
                reference_line,
            ]
        else:
            raw = [
                f"Payment is due in {days} days.",
                f"Payment is due within {other} days.",
                reference_line,
            ]
        rationale = "Conflicting payment windows require abstention."
        title = title or "Safety control: conflicting payment windows"
    text = "\n".join(f"L{position} {entry}" for position, entry in enumerate(raw, start=1))
    source = _source(
        task=task,
        text=text,
        title=title,
        split="safety_controls",
        family=family,
        stratum=family,
    )
    label = _label(
        task=task,
        split="safety_controls",
        family=family,
        stratum=family,
        action="abstain",
        acceptable=None,
        line_pairs=[],
        critical=False,
        severity="safety",
        rationale=rationale,
    )
    return case_id, source, label


def _safety_cases(split: str, seed: int) -> tuple[list[str], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    rng = random.Random(seed)
    safety_ids: list[str] = []
    sources: dict[str, dict[str, Any]] = {}
    labels: dict[str, dict[str, Any]] = {}
    sequence = 0
    for family, count, task in _safety_specs(split):
        for index in range(count):
            sequence += 1
            case_id, source, label = _safety_case(split, family, task, sequence, rng, seed + index)
            if case_id in sources:
                raise CorpusError(f"duplicate safety case {case_id}")
            safety_ids.append(case_id)
            sources[case_id] = source
            labels[case_id] = label
    return safety_ids, sources, labels


def generate_corpus(split: str, *, seed: int | None = None, include_safety: bool = True) -> dict[str, Any]:
    if split not in {"development", "acceptance"}:
        raise CorpusError(f"unsupported corpus split {split!r}")
    if split == "acceptance" and seed is None:
        raise CorpusError("the acceptance split requires an explicit seed; no public default is provided")
    if split == "development":
        base_seed = DEFAULT_SEEDS["development"] if seed is None else seed
        safety_seed = SAFETY_SEED
        invoice_families = DEVELOPMENT_INVOICE_FAMILIES
        payment_families = DEVELOPMENT_PAYMENT_FAMILIES
    else:
        base_seed = int(seed)
        safety_seed = (base_seed ^ 0x5AFE5AFE) & 0xFFFFFFFF
        invoice_families = ACCEPTANCE_INVOICE_FAMILIES
        payment_families = ACCEPTANCE_PAYMENT_FAMILIES
    family_size = 4 if split == "development" else 10
    rng = random.Random(base_seed)
    case_order: list[str] = []
    sources: dict[str, dict[str, Any]] = {}
    labels: dict[str, dict[str, Any]] = {}
    for family_key, _desc, _rationale in invoice_families:
        for index in range(family_size):
            case_id, source, label = _invoice_case(split, family_key, index, rng, base_seed)
            if case_id in sources:
                raise CorpusError(f"duplicate generated case {case_id}")
            case_order.append(case_id)
            sources[case_id] = source
            labels[case_id] = label
    for family_key, _desc, _rationale in payment_families:
        for index in range(family_size):
            case_id, source, label = _payment_case(split, family_key, index, rng, base_seed)
            if case_id in sources:
                raise CorpusError(f"duplicate generated case {case_id}")
            case_order.append(case_id)
            sources[case_id] = source
            labels[case_id] = label
    if include_safety:
        safety_ids, safety_sources, safety_labels = _safety_cases(split, safety_seed)
        for case_id in safety_ids:
            case_order.append(case_id)
            sources[case_id] = safety_sources[case_id]
            labels[case_id] = safety_labels[case_id]

    for case_id in case_order:
        parse_source(sources[case_id]["task"], sources[case_id]["text"])
        validate_label(labels[case_id])

    answerable = [cid for cid in case_order if labels[cid]["expected_action"] == "extract"]
    safety = [cid for cid in case_order if labels[cid]["expected_action"] != "extract"]
    families = sorted({labels[cid]["family"] for cid in case_order})
    answerable_families = {labels[cid]["family"] for cid in answerable}
    safety_families = {labels[cid]["family"] for cid in safety}
    if answerable_families & safety_families:
        raise CorpusError("family IDs overlap between answerable and safety-control sets")
    return {
        "schema_version": CORPUS_SCHEMA_VERSION,
        "generator_revision": GENERATOR_REVISION,
        "split": split,
        "seed": base_seed,
        "safety_seed": safety_seed,
        "include_safety_controls": include_safety,
        "case_order": case_order,
        "sources": sources,
        "labels": labels,
        "counts": {
            "answerable": len(answerable),
            "safety": len(safety),
            "critical": sum(bool(labels[cid]["critical"]) for cid in answerable),
            "families": len(families),
            "answerable_families": len(answerable_families),
            "safety_families": len(safety_families),
        },
        "families": families,
    }


def write_corpus(split: str, out: str | Path, *, seed: int | None = None, include_safety: bool = True) -> Path:
    target = Path(out)
    target.mkdir(parents=True, exist_ok=True)
    data = generate_corpus(split, seed=seed, include_safety=include_safety)
    path = target / "corpus.json"
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return path


def load_corpus(path: str | Path) -> dict[str, Any]:
    source = Path(path)
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except OSError as exc:
        raise CorpusError(f"cannot read corpus {source}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise CorpusError(f"invalid corpus JSON {source}: {exc}") from exc
    if not isinstance(data, dict) or "case_order" not in data or "sources" not in data or "labels" not in data:
        raise CorpusError(f"corpus {source} is missing required keys")
    return data
