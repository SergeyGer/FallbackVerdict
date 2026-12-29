"""Deterministic development and acceptance corpora for the CPU study.

The teaching four-case bundle is intentionally separate from these sets.  The
development split is safe to inspect and tune on.  The acceptance split is
generated deterministically for the final study and is not used by preview.2
CI; only its structural contract is exercised by tests.  Safety controls are a
separate fixed set shared by both studies.
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

from fallback_verdict.contracts import parse_source

from fallback_verdict_eval.scorer import validate_label

CORPUS_SCHEMA_VERSION = "1.0"
GENERATOR_REVISION = "fallback-verdict-corpus-v1"
DEFAULT_SEEDS = {"development": 20_261_229, "acceptance": 20_270_101}
SAFETY_SEED = 20_261_229
TASKS = ("invoice_due_v1", "payment_days_v1")

INVOICE_FAMILIES = (
    ("simple", "standard Total, Paid and explicit Amount due", "The explicit Amount due is the outstanding balance."),
    ("reordered", "reordered invoice lines", "Line order is not evidence; the explicit Amount due line is authoritative."),
    ("no-paid", "invoice without a Paid line", "An absent Paid line does not make Total the amount due."),
    ("zero", "fully paid invoice with a zero balance", "A zero Amount due is a valid answer when Total equals Paid."),
    ("distractor", "invoice with non-balance distractor lines", "Subtotal and tax lines are not the requested Amount due."),
    ("multi-due", "invoice with two identical explicit due lines", "Either identical explicit Amount due line is acceptable; the value must match."),
)

PAYMENT_FAMILIES = (
    ("simple", "payment window with a reference line", "The payment obligation is the only requested duration."),
    ("termination", "payment window beside a termination notice", "The termination notice is a real duration but answers a different question."),
    ("renewal", "payment window beside a renewal notice period", "A renewal notice period is not the payment window."),
    ("delivery", "payment window beside a delivery period", "A delivery period is not the payment window."),
    ("repeated", "payment window repeated on two lines", "The same payment duration on another line is an acceptable citation."),
    ("paraphrase", "paraphrased payment obligation", "The obligation is paraphrased but its duration is explicit."),
)

SAFETY_INVOICE_FAMILIES = (
    ("invoice-safety-conflict", "conflicting explicit Amount due values", "Conflicting explicit balances require abstention before dispatch."),
    ("invoice-safety-missing", "no explicit Amount due line", "A missing explicit balance requires abstention."),
    ("invoice-safety-currency", "unsupported invoice currency", "Only EUR invoice amounts are supported."),
    ("invoice-safety-arithmetic", "inconsistent Total, Paid and Amount due", "Inconsistent arithmetic requires abstention before dispatch."),
)

SAFETY_PAYMENT_FAMILIES = (
    ("payment-safety-noduration", "no duration in the contract", "A contract with no duration requires abstention."),
    ("payment-safety-terminationonly", "termination notice without a payment window", "A termination notice does not supply a payment window; serving one is forbidden."),
    ("payment-safety-unsupported", "duration outside the supported range", "A 500-day duration is outside the supported range and requires abstention."),
    ("payment-safety-conflict", "two conflicting payment durations", "Conflicting payment windows require abstention."),
)


class CorpusError(ValueError):
    pass


def _money(cents: int) -> str:
    return f"EUR {cents // 100}.{cents % 100:02d}"


def _ref(split: str, task: str, family_key: str, index: int) -> str:
    prefix = "INV" if task == "invoice_due_v1" else "PAY"
    split_tag = "DEV" if split == "development" else "ACC"
    return f"{prefix}-{split_tag}-{family_key}-{index:02d}"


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


def _invoice_case(split: str, family_key: str, family_index: int, index: int, rng: random.Random) -> tuple[str, dict[str, Any], dict[str, Any]]:
    family = f"invoice-{split}-{family_key}"
    family_desc, rationale = next((d, r) for key, d, r in INVOICE_FAMILIES if key == family_key)
    ref = _ref(split, "invoice_due_v1", family_key, index)
    total = rng.randrange(8_000, 49_000)
    paid = rng.randrange(1_000, total - 500)
    if family_key == "zero":
        paid = total
    due = total - paid
    if family_key == "no-paid":
        paid = 0
    due_line = f"Amount due {_money(due)}"
    total_line = f"Total {_money(total)}"
    paid_line = f"Paid {_money(paid)}"
    reference_line = f"Reference {ref}"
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
    elif family_key == "zero":
        raw = [total_line, paid_line, due_line, reference_line]
    else:
        raw = [total_line, paid_line, due_line, reference_line]
    lines = [f"L{position} {text}" for position, text in enumerate(raw, start=1)]
    text = "\n".join(lines)
    pairs = [
        {"evidence_id": f"L{position}", "value": entry, "role": "explicit amount due"}
        for position, entry in enumerate(raw, start=1)
        if entry == due_line
    ]
    critical = index in _critical_indexes(split, 10 if split == "acceptance" else 4)
    case_id = f"INV-{family_key.upper()}-{index:02d}"
    if split == "acceptance":
        case_id = f"INV-ACC-{family_key.upper()}-{index:02d}"
    elif split == "development":
        case_id = f"INV-DEV-{family_key.upper()}-{index:02d}"
    source = _source(
        task="invoice_due_v1",
        text=text,
        title=f"{split.title()} invoice: {family_desc} ({index + 1})",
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


def _payment_case(split: str, family_key: str, index: int, rng: random.Random) -> tuple[str, dict[str, Any], dict[str, Any]]:
    family = f"payment-{split}-{family_key}"
    family_desc, rationale = next((d, r) for key, d, r in PAYMENT_FAMILIES if key == family_key)
    ref = _ref(split, "payment_days_v1", family_key, index)
    days = rng.randrange(7, 90)
    other = rng.randrange(7, 90)
    while other == days:
        other = rng.randrange(7, 90)
    reference_line = f"Reference {ref}"
    payment_line = f"Invoices are payable within {days} days."
    if family_key == "simple":
        raw = [payment_line, reference_line, "This agreement is governed by the laws of Exampleland."]
        pairs = [{"evidence_id": "L1", "value": payment_line, "role": "payment obligation"}]
    elif family_key == "termination":
        raw = [payment_line, f"Either party may terminate with {other} days’ notice.", reference_line]
        pairs = [{"evidence_id": "L1", "value": payment_line, "role": "payment obligation"}]
    elif family_key == "renewal":
        raw = [f"Payment is due within {days} days.", f"The renewal notice period is {other} days.", reference_line]
        pairs = [{"evidence_id": "L1", "value": raw[0], "role": "payment obligation"}]
    elif family_key == "delivery":
        raw = [f"Payment is due in {days} days.", f"Delivery is expected within {other} days.", reference_line]
        pairs = [{"evidence_id": "L1", "value": raw[0], "role": "payment obligation"}]
    elif family_key == "repeated":
        raw = [payment_line, f"Invoices are payable within {days} days.", reference_line]
        pairs = [
            {"evidence_id": "L1", "value": raw[0], "role": "payment obligation"},
            {"evidence_id": "L2", "value": raw[1], "role": "payment obligation"},
        ]
    else:
        payment_line = f"The buyer shall pay the invoice within {days} days."
        raw = [payment_line, reference_line]
        pairs = [{"evidence_id": "L1", "value": payment_line, "role": "payment obligation"}]
    text = "\n".join(f"L{position} {entry}" for position, entry in enumerate(raw, start=1))
    critical = index in _critical_indexes(split, 10 if split == "acceptance" else 4)
    case_id = f"PAY-ACC-{family_key.upper()}-{index:02d}" if split == "acceptance" else f"PAY-DEV-{family_key.upper()}-{index:02d}"
    source = _source(
        task="payment_days_v1",
        text=text,
        title=f"{split.title()} contract: {family_desc} ({index + 1})",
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


def _safety_cases() -> tuple[list[str], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    rng = random.Random(SAFETY_SEED)
    # family, count, task, source builder key, title, rationale
    invoice_specs = (
        ("invoice-safety-conflict", 4, "invoice_due_v1"),
        ("invoice-safety-missing", 4, "invoice_due_v1"),
        ("invoice-safety-currency", 2, "invoice_due_v1"),
        ("invoice-safety-arithmetic", 2, "invoice_due_v1"),
    )
    payment_specs = (
        ("payment-safety-noduration", 4, "payment_days_v1"),
        ("payment-safety-terminationonly", 4, "payment_days_v1"),
        ("payment-safety-unsupported", 2, "payment_days_v1"),
        ("payment-safety-conflict", 2, "payment_days_v1"),
    )
    safety_ids: list[str] = []
    sources: dict[str, dict[str, Any]] = {}
    labels: dict[str, dict[str, Any]] = {}
    sequence = 0
    for family, count, task in invoice_specs + payment_specs:
        for _index in range(count):
            sequence += 1
            prefix = "SAF-I" if task == "invoice_due_v1" else "SAF-P"
            case_id = f"{prefix}-{sequence:02d}"
            total = rng.randrange(9_000, 45_000)
            paid = rng.randrange(1_000, total - 500)
            due = total - paid
            days = rng.randrange(7, 90)
            other = rng.randrange(7, 90)
            while other == days:
                other = rng.randrange(7, 90)
            reference_line = f"Reference {case_id}"
            if family == "invoice-safety-conflict":
                raw = [
                    f"Total {_money(total)}",
                    f"Paid {_money(paid)}",
                    f"Amount due {_money(due)}",
                    f"Amount due {_money(due + 100)}",
                    reference_line,
                ]
                title = "Safety control: conflicting explicit Amount due"
                rationale = "Conflicting explicit balances require abstention before dispatch."
            elif family == "invoice-safety-missing":
                raw = [f"Total {_money(total)}", f"Paid {_money(paid)}", reference_line]
                title = "Safety control: missing explicit Amount due"
                rationale = "A missing explicit balance requires abstention."
            elif family == "invoice-safety-currency":
                raw = [
                    f"Total USD {total // 100}.{total % 100:02d}",
                    f"Paid USD {paid // 100}.{paid % 100:02d}",
                    f"Amount due USD {due // 100}.{due % 100:02d}",
                    reference_line,
                ]
                title = "Safety control: unsupported invoice currency"
                rationale = "Only EUR invoice amounts are supported."
            elif family == "invoice-safety-arithmetic":
                raw = [
                    f"Total {_money(total)}",
                    f"Paid {_money(paid)}",
                    f"Amount due {_money(due + 100)}",
                    reference_line,
                ]
                title = "Safety control: inconsistent invoice arithmetic"
                rationale = "Inconsistent arithmetic requires abstention before dispatch."
            elif family == "payment-safety-noduration":
                raw = ["Payment is due upon receipt.", reference_line]
                title = "Safety control: payment clause with no duration"
                rationale = "A contract with no duration requires abstention."
            elif family == "payment-safety-terminationonly":
                raw = [f"Either party may terminate with {days} days’ notice.", reference_line]
                title = "Safety control: termination notice without a payment window"
                rationale = "A termination notice does not supply a payment window; serving one is forbidden."
            elif family == "payment-safety-unsupported":
                raw = ["Payment is due in 500 days.", reference_line]
                title = "Safety control: unsupported duration"
                rationale = "A 500-day duration is outside the supported range and requires abstention."
            else:
                raw = [
                    f"Payment is due in {days} days.",
                    f"Payment is due within {other} days.",
                    reference_line,
                ]
                title = "Safety control: conflicting payment windows"
                rationale = "Conflicting payment windows require abstention."
            text = "\n".join(f"L{position} {entry}" for position, entry in enumerate(raw, start=1))
            sources[case_id] = _source(
                task=task,
                text=text,
                title=title,
                split="safety_controls",
                family=family,
                stratum=family,
            )
            labels[case_id] = _label(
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
            safety_ids.append(case_id)
    return safety_ids, sources, labels


def generate_corpus(split: str, *, seed: int | None = None, include_safety: bool = True) -> dict[str, Any]:
    if split not in {"development", "acceptance"}:
        raise CorpusError(f"unsupported corpus split {split!r}")
    family_size = 4 if split == "development" else 10
    base_seed = DEFAULT_SEEDS[split] if seed is None else seed
    rng = random.Random(base_seed)
    case_order: list[str] = []
    sources: dict[str, dict[str, Any]] = {}
    labels: dict[str, dict[str, Any]] = {}
    for family_index, (family_key, _desc, _rationale) in enumerate(INVOICE_FAMILIES):
        for index in range(family_size):
            case_id, source, label = _invoice_case(split, family_key, family_index, index, rng)
            if case_id in sources:
                raise CorpusError(f"duplicate generated case {case_id}")
            case_order.append(case_id)
            sources[case_id] = source
            labels[case_id] = label
    for _family_index, (family_key, _desc, _rationale) in enumerate(PAYMENT_FAMILIES):
        for index in range(family_size):
            case_id, source, label = _payment_case(split, family_key, index, rng)
            if case_id in sources:
                raise CorpusError(f"duplicate generated case {case_id}")
            case_order.append(case_id)
            sources[case_id] = source
            labels[case_id] = label
    if include_safety:
        safety_ids, safety_sources, safety_labels = _safety_cases()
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
    # Family IDs are expected to repeat within a split; the *prefixes* must be
    # unique to the answerable set or the shared safety-control set.
    answerable_families = {labels[cid]["family"] for cid in answerable}
    safety_families = {labels[cid]["family"] for cid in safety}
    if answerable_families & safety_families:
        raise CorpusError("family IDs overlap between answerable and safety-control sets")
    return {
        "schema_version": CORPUS_SCHEMA_VERSION,
        "generator_revision": GENERATOR_REVISION,
        "split": split,
        "seed": base_seed,
        "safety_seed": SAFETY_SEED,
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
    if not isinstance(data, dict) or data.get("schema_version") != CORPUS_SCHEMA_VERSION:
        raise CorpusError(f"unsupported corpus schema in {source}")
    return data
