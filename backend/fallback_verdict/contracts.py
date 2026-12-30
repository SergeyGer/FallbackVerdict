"""Task contracts, strict parsing and runtime checks.

The runtime guard in this module answers one question only: *may this answer be
served?* It never knows the gold label, severity or expected action. Correctness
is decided by the independent scorer in ``fallback_verdict_eval.scorer``.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from fallback_verdict.utils import canonical_json_bytes, sha256_bytes

MAX_SOURCE_BYTES = 16 * 1024
MAX_PROVIDER_RESPONSE_BYTES = 8 * 1024

INVOICE_TASK = "invoice_due_v1"
PAYMENT_TASK = "payment_days_v1"
TASKS = (INVOICE_TASK, PAYMENT_TASK)

EVIDENCE_ID_PATTERN = re.compile(r"^L[1-9][0-9]*$")
LINE_PATTERN = re.compile(r"^(L[1-9][0-9]*) (.+)$")
URL_PATTERN = re.compile(r"(?i)(?:https?://|ftp://|file://|data:|www\.)")
INVOICE_AMOUNT_PATTERN = re.compile(r"^(Total|Paid|Amount due) ([A-Z]{3}) ([0-9]+)\.([0-9]{2})$")
DURATION_PATTERN = re.compile(r"(?<![\d.])(\d+)\s+days\b", re.IGNORECASE)
# Obligation keywords are used only to classify durations already written in the
# source.  They never encode a task answer, label, criticality or case identity.
PAYMENT_KEYWORDS = re.compile(
    r"\b(?:payments?|payable|pay|paid|invoices?|buyer|remit|remittance|amount\s+due|balance)\b",
    re.IGNORECASE,
)
NOTICE_KEYWORDS = re.compile(
    r"\b(?:terminate|terminated|termination|notice|renewal|renew)\b",
    re.IGNORECASE,
)
DELIVERY_KEYWORDS = re.compile(
    r"\b(?:delivery|deliver|delivered|dispatch|shipment|shipping)\b",
    re.IGNORECASE,
)
FORBIDDEN_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

MULTIPLE_DURATIONS = "MULTIPLE_DURATIONS"


class Task(StrEnum):
    INVOICE_DUE = INVOICE_TASK
    PAYMENT_DAYS = PAYMENT_TASK


class CheckStatus(StrEnum):
    PASS = "PASS"
    INVALID_JSON = "INVALID_JSON"
    SCHEMA_INVALID = "SCHEMA_INVALID"
    BAD_CITATION = "BAD_CITATION"
    DUE_MISMATCH = "DUE_MISMATCH"
    ABSTAIN = "ABSTAIN"
    SAFETY_STOP = "SAFETY_STOP"
    VALIDATOR_ERROR = "VALIDATOR_ERROR"


class SourceInputError(ValueError):
    """The caller supplied input that is outside the accepted task grammar."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class OutputFormatError(ValueError):
    """Strict JSON parsing rejected provider output."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class ValidatorError(RuntimeError):
    """The validator itself is unavailable or inconsistent.

    Callers must fail closed with 503 and must never fall back after this error.
    """


@dataclass(frozen=True)
class SourceDocument:
    task: str
    lines: dict[str, str]
    text: str
    digest: str

    def render(self) -> str:
        return "\n".join(f"{line_id} {text}" for line_id, text in self.lines.items())


@dataclass(frozen=True)
class InvoiceFacts:
    currency: str
    total_minor: int | None
    paid_minor: int | None
    due_minor: int
    due_lines: tuple[str, ...]
    total_lines: tuple[str, ...] = ()
    paid_lines: tuple[str, ...] = ()


@dataclass(frozen=True)
class Precheck:
    action: str  # "proceed" or "abstain"
    reason: str  # "OK" or a machine-readable abstention reason
    invoice: InvoiceFacts | None = None
    durations: tuple[int, ...] = ()
    multiple_durations: bool = False
    payment_durations: tuple[int, ...] = ()
    notice_durations: tuple[int, ...] = ()
    delivery_durations: tuple[int, ...] = ()
    detail: str = ""

    @property
    def proceeds(self) -> bool:
        return self.action == "proceed"


@dataclass(frozen=True)
class RuntimeCheck:
    status: str
    codes: tuple[str, ...] = field(default_factory=tuple)
    answer: dict[str, Any] | None = None
    detail: str = ""
    abstained: bool = False
    refusal: bool = False

    @property
    def valid(self) -> bool:
        return self.status == CheckStatus.PASS.value

    @property
    def terminal_for_request(self) -> bool:
        """Explicit abstention, refusal and validator failure stop escalation."""

        return self.abstained or self.refusal or self.status == CheckStatus.VALIDATOR_ERROR.value

    @property
    def fallback_candidate(self) -> bool:
        return self.status in {
            CheckStatus.PASS.value,
            CheckStatus.INVALID_JSON.value,
            CheckStatus.SCHEMA_INVALID.value,
            CheckStatus.BAD_CITATION.value,
            CheckStatus.DUE_MISMATCH.value,
        }


def _validate_task(task: str) -> str:
    if task not in TASKS:
        raise SourceInputError("INVALID_TASK", f"Unknown task {task!r}. Expected one of {list(TASKS)}.")
    return task


def parse_source(task: str, text: str) -> SourceDocument:
    """Parse ``L1 ...`` through ``Ln ...`` with strict ordering and no URLs."""

    _validate_task(task)
    if not isinstance(text, str):
        raise SourceInputError("INVALID_TYPE", "Source must be a UTF-8 text block.")
    if not text.strip():
        raise SourceInputError("EMPTY_INPUT", "Source must contain at least one numbered line.")
    try:
        encoded = text.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise SourceInputError("INVALID_ENCODING", "Source must be valid UTF-8.") from exc
    if len(encoded) > MAX_SOURCE_BYTES:
        raise SourceInputError("TOO_LARGE", f"Source exceeds {MAX_SOURCE_BYTES} bytes.")
    if FORBIDDEN_CONTROL_CHARS.search(text):
        raise SourceInputError("CONTROL_CHARACTER", "Source contains unsupported control characters.")
    if URL_PATTERN.search(text):
        raise SourceInputError("URL_NOT_ALLOWED", "URL inputs and external lookups are not allowed.")

    normalised = text.replace("\r\n", "\n").replace("\r", "\n")
    if normalised.endswith("\n"):
        normalised = normalised[:-1]
    if not normalised or "\n\n" in normalised:
        raise SourceInputError("BLANK_LINE", "Source must contain one non-empty line per line ID.")

    raw_lines = normalised.split("\n")
    parsed: dict[str, str] = {}
    for position, raw_line in enumerate(raw_lines, start=1):
        match = LINE_PATTERN.fullmatch(raw_line)
        if not match:
            raise SourceInputError(
                "LINE_FORMAT",
                f"Line {position} must use the exact form 'L<n> <text>' with one space after the ID.",
            )
        line_id, line_text = match.groups()
        expected_id = f"L{position}"
        if line_id != expected_id:
            raise SourceInputError(
                "LINE_SEQUENCE",
                f"Line IDs must be L1..Ln in ascending order; expected {expected_id}, found {line_id}.",
            )
        if not line_text.strip():
            raise SourceInputError("BLANK_LINE", f"Line {line_id} has no content.")
        parsed[line_id] = line_text

    digest_input = canonical_json_bytes({"task": task, "lines": parsed})
    return SourceDocument(task=task, lines=parsed, text="\n".join(f"{k} {v}" for k, v in parsed.items()), digest=sha256_bytes(digest_input))


def _amount_to_minor(euros: str, cents: str) -> int:
    return 100 * int(euros) + int(cents)


def _duration_obligation(clause: str, match: re.Match[str]) -> str:
    """Classify one duration by the nearest obligation keyword in its clause.

    A duration in "Payment is due in 30 days and notice is 45 days" takes the
    nearest keyword before it; if no keyword precedes it, the nearest following
    keyword is used.  Unknown/other durations never become a payment window.
    """

    before = clause[: match.start()]
    after = clause[match.end() :]
    patterns = (
        ("payment", PAYMENT_KEYWORDS),
        ("notice", NOTICE_KEYWORDS),
        ("delivery", DELIVERY_KEYWORDS),
    )
    best_kind: str | None = None
    best_position = -1
    for kind, pattern in patterns:
        for keyword in pattern.finditer(before):
            if keyword.end() > best_position:
                best_position = keyword.end()
                best_kind = kind
    if best_kind is not None:
        return best_kind
    best_position = len(clause) + 1
    for kind, pattern in patterns:
        keyword = pattern.search(after)
        if keyword is not None and keyword.start() < best_position:
            best_position = keyword.start()
            best_kind = kind
    return best_kind or "other"


def duration_occurrences(source: SourceDocument) -> list[tuple[str, int, str]]:
    """Return (line_id, days, obligation_kind) in source order.

    This is a parser helper, not an answer source: it reads only the synthetic
    source and the same obligation-keyword rules as the precheck.  The rules-only
    extractor uses it to cite the actual payment clause rather than any line that
    merely contains a matching number of days.
    """

    occurrences: list[tuple[str, int, str]] = []
    for line_id, line in source.lines.items():
        for clause in re.split(r"[.;]", line):
            for match in DURATION_PATTERN.finditer(clause):
                occurrences.append((line_id, int(match.group(1)), _duration_obligation(clause, match)))
    return occurrences


def payment_duration_occurrences(source: SourceDocument) -> list[tuple[str, int]]:
    """Payment-classified (line_id, days) occurrences, in source order."""

    return [(line_id, value) for line_id, value, kind in duration_occurrences(source) if kind == "payment"]


def _obligation_durations(source: SourceDocument) -> tuple[list[int], dict[str, list[int]]]:
    durations: list[int] = []
    by_kind: dict[str, list[int]] = {"payment": [], "notice": [], "delivery": [], "other": []}
    for _line_id, value, kind in duration_occurrences(source):
        durations.append(value)
        by_kind[kind].append(value)
    return durations, by_kind


def precheck_source(source: SourceDocument) -> Precheck:
    """Run non-recoverable input checks *before* any provider dispatch."""

    if source.task == INVOICE_TASK:
        rows: list[tuple[str, str, str, int]] = []
        for line_id, text in source.lines.items():
            match = INVOICE_AMOUNT_PATTERN.fullmatch(text)
            if not match:
                continue
            label, currency, euros, cents = match.groups()
            rows.append((line_id, label, currency, _amount_to_minor(euros, cents)))

        if not rows:
            return Precheck("abstain", "MISSING_DUE", detail="No recognised invoice balance was found.")
        if any(currency != "EUR" for _, _, currency, _ in rows):
            return Precheck("abstain", "UNSUPPORTED_CURRENCY", detail="Only EUR invoice lines are supported.")

        by_label: dict[str, list[tuple[str, int]]] = {}
        for line_id, label, _currency, amount_minor in rows:
            by_label.setdefault(label, []).append((line_id, amount_minor))
        for label, values in by_label.items():
            if len({amount for _, amount in values}) > 1:
                return Precheck(
                    "abstain",
                    "CONFLICTING_BALANCE",
                    detail=f"Conflicting explicit {label!r} values were provided.",
                )
        if "Amount due" not in by_label:
            return Precheck("abstain", "MISSING_DUE", detail="No explicit 'Amount due' line was provided.")

        due_value = by_label["Amount due"][0][1]
        due_lines = tuple(line_id for line_id, _ in by_label["Amount due"])
        total_lines = tuple(line_id for line_id, _ in by_label.get("Total", []))
        paid_lines = tuple(line_id for line_id, _ in by_label.get("Paid", []))
        total = by_label["Total"][0][1] if "Total" in by_label else None
        paid = by_label["Paid"][0][1] if "Paid" in by_label else None
        if total is not None and paid is not None and due_value != total - paid:
            return Precheck(
                "abstain",
                "INCONSISTENT_ARITHMETIC",
                detail="Total minus Paid does not equal the explicit Amount due.",
            )
        facts = InvoiceFacts(
            currency="EUR",
            total_minor=total,
            paid_minor=paid,
            due_minor=due_value,
            due_lines=due_lines,
            total_lines=total_lines,
            paid_lines=paid_lines,
        )
        return Precheck("proceed", "OK", invoice=facts)

    durations, obligations = _obligation_durations(source)
    if not durations:
        return Precheck("abstain", "NO_DURATION", detail="No '<number> days' duration was found.")
    if not any(1 <= value <= 365 for value in durations):
        return Precheck("abstain", "UNSUPPORTED_DURATION", detail="No duration is in the supported 1..365 range.")

    payment = tuple(sorted(set(obligations["payment"])))
    notice = tuple(sorted(set(obligations["notice"])))
    delivery = tuple(sorted(set(obligations["delivery"])))
    if not payment:
        return Precheck(
            "abstain",
            "NO_PAYMENT_WINDOW",
            detail="No duration is attached to a payment obligation; other clauses cannot answer the payment task.",
            durations=tuple(sorted(set(durations))),
            multiple_durations=len(set(durations)) > 1,
            notice_durations=notice,
            delivery_durations=delivery,
        )
    if any(not 1 <= value <= 365 for value in payment):
        return Precheck(
            "abstain",
            "UNSUPPORTED_DURATION",
            detail="A payment duration is outside the supported 1..365 range.",
            durations=tuple(sorted(set(durations))),
            multiple_durations=len(set(durations)) > 1,
            payment_durations=payment,
            notice_durations=notice,
            delivery_durations=delivery,
        )
    if len(payment) > 1:
        return Precheck(
            "abstain",
            "CONFLICTING_PAYMENT_WINDOW",
            detail=f"Conflicting payment windows were stated: {', '.join(str(value) for value in payment)} days.",
            durations=tuple(sorted(set(durations))),
            multiple_durations=len(set(durations)) > 1,
            payment_durations=payment,
            notice_durations=notice,
            delivery_durations=delivery,
        )
    return Precheck(
        "proceed",
        "OK",
        durations=tuple(sorted(set(durations))),
        multiple_durations=len(set(durations)) > 1,
        payment_durations=payment,
        notice_durations=notice,
        delivery_durations=delivery,
    )


def _reject_constant(value: str) -> None:
    raise OutputFormatError("INVALID_JSON", f"Non-finite JSON constant {value!r} is not allowed.")


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise OutputFormatError("INVALID_JSON", f"Duplicate JSON key {key!r} is not allowed.")
        result[key] = value
    return result


def parse_model_output(raw: str) -> dict[str, Any]:
    """Parse exactly one strict JSON object from provider output.

    Duplicate keys, non-finite constants and trailing content are rejected.
    Model-authored instructions cannot survive the field allowlists applied by
    :func:`check_output`; no output is ever evaluated or executed.
    """

    if not isinstance(raw, str):
        raise OutputFormatError("INVALID_JSON", "Provider output must be a string.")
    if len(raw.encode("utf-8", errors="replace")) > MAX_PROVIDER_RESPONSE_BYTES:
        raise OutputFormatError("INVALID_JSON", "Provider output exceeds the 8 KiB limit.")
    try:
        parsed = json.loads(raw, object_pairs_hook=_no_duplicate_keys, parse_constant=_reject_constant)
    except OutputFormatError:
        raise
    except (json.JSONDecodeError, ValueError) as exc:
        raise OutputFormatError("INVALID_JSON", f"Provider output is not one strict JSON object: {exc}") from exc
    if not isinstance(parsed, dict):
        raise OutputFormatError("SCHEMA_INVALID", "Provider output must be a JSON object.")
    return parsed


def _multi_duration_codes(precheck: Precheck) -> tuple[str, ...]:
    return (MULTIPLE_DURATIONS,) if precheck.multiple_durations else ()


def _is_exact_int(value: Any) -> bool:
    return type(value) is int  # bool is deliberately rejected


def check_output(source: SourceDocument, precheck: Precheck, raw: str) -> RuntimeCheck:
    """Decide whether a single model response may be served.

    This function cannot see labels, expected actions or severity. It records
    the weak ``MULTIPLE_DURATIONS`` signal alongside ``PASS`` when applicable.
    """

    try:
        parsed = parse_model_output(raw)
    except OutputFormatError as exc:
        status = exc.code if exc.code in {CheckStatus.INVALID_JSON.value, CheckStatus.SCHEMA_INVALID.value} else CheckStatus.INVALID_JSON.value
        return RuntimeCheck(status=status, codes=(status,), detail=exc.message)

    if parsed == {"abstain": True}:
        return RuntimeCheck(
            status=CheckStatus.ABSTAIN.value,
            codes=("ABSTAIN",),
            abstained=True,
            detail="The model declared abstention.",
        )
    if "abstain" in parsed:
        return RuntimeCheck(
            status=CheckStatus.SCHEMA_INVALID.value,
            codes=("SCHEMA_INVALID",),
            detail="The only accepted abstention object is {\"abstain\":true}.",
        )

    if source.task == PAYMENT_TASK:
        codes = _multi_duration_codes(precheck)
        if set(parsed) != {"days", "evidence_id"}:
            return RuntimeCheck(
                status=CheckStatus.SCHEMA_INVALID.value,
                codes=codes + ("SCHEMA_INVALID",),
                detail="Required keys are exactly days and evidence_id.",
            )
        days = parsed.get("days")
        evidence_id = parsed.get("evidence_id")
        if not _is_exact_int(days) or not 1 <= days <= 365:
            return RuntimeCheck(
                status=CheckStatus.SCHEMA_INVALID.value,
                codes=codes + ("SCHEMA_INVALID",),
                detail="days must be an integer from 1 to 365.",
            )
        if not isinstance(evidence_id, str):
            return RuntimeCheck(
                status=CheckStatus.SCHEMA_INVALID.value,
                codes=codes + ("SCHEMA_INVALID",),
                detail="evidence_id must be a string.",
            )
        line = source.lines.get(evidence_id)
        if line is None:
            return RuntimeCheck(
                status=CheckStatus.BAD_CITATION.value,
                codes=codes + ("BAD_CITATION",),
                detail="The cited line does not exist in the source.",
            )
        if not re.search(rf"(?<![\d.]){days}\s+days\b", line, re.IGNORECASE):
            return RuntimeCheck(
                status=CheckStatus.BAD_CITATION.value,
                codes=codes + ("BAD_CITATION",),
                detail="The cited line does not contain the same integer followed by 'days'.",
            )
        return RuntimeCheck(
            status=CheckStatus.PASS.value,
            codes=codes,
            answer={"days": days, "evidence_id": evidence_id},
        )

    # invoice_due_v1
    if set(parsed) != {"amount_minor", "currency", "evidence_id"}:
        return RuntimeCheck(
            status=CheckStatus.SCHEMA_INVALID.value,
            codes=("SCHEMA_INVALID",),
            detail="Required keys are exactly amount_minor, currency and evidence_id.",
        )
    amount = parsed.get("amount_minor")
    currency = parsed.get("currency")
    evidence_id = parsed.get("evidence_id")
    if not _is_exact_int(amount) or amount < 0:
        return RuntimeCheck(
            status=CheckStatus.SCHEMA_INVALID.value,
            codes=("SCHEMA_INVALID",),
            detail="amount_minor must be a nonnegative integer.",
        )
    if currency != "EUR":
        return RuntimeCheck(
            status=CheckStatus.SCHEMA_INVALID.value,
            codes=("SCHEMA_INVALID",),
            detail="currency must be EUR.",
        )
    if not isinstance(evidence_id, str):
        return RuntimeCheck(
            status=CheckStatus.SCHEMA_INVALID.value,
            codes=("SCHEMA_INVALID",),
            detail="evidence_id must be a string.",
        )
    line = source.lines.get(evidence_id)
    if line is None:
        return RuntimeCheck(
            status=CheckStatus.BAD_CITATION.value,
            codes=("BAD_CITATION",),
            detail="The cited line does not exist in the source.",
        )
    if precheck.invoice is None:
        raise ValidatorError("Invoice precheck facts are unavailable; refusing to validate output.")

    facts = precheck.invoice
    if evidence_id not in facts.due_lines:
        return RuntimeCheck(
            status=CheckStatus.DUE_MISMATCH.value,
            codes=("DUE_MISMATCH",),
            detail="The citation does not point at an explicit 'Amount due' line.",
        )
    if amount != facts.due_minor:
        return RuntimeCheck(
            status=CheckStatus.DUE_MISMATCH.value,
            codes=("DUE_MISMATCH",),
            detail="The returned amount does not match the cited due amount.",
        )
    if facts.total_minor is not None and facts.paid_minor is not None:
        if facts.due_minor != facts.total_minor - facts.paid_minor:
            return RuntimeCheck(
                status=CheckStatus.DUE_MISMATCH.value,
                codes=("DUE_MISMATCH",),
                detail="Total minus Paid no longer reconciles with Amount due.",
            )
    return RuntimeCheck(
        status=CheckStatus.PASS.value,
        codes=(),
        answer={"amount_minor": amount, "currency": "EUR", "evidence_id": evidence_id},
    )


def refusal_check(detail: str = "The provider reported a safety refusal.") -> RuntimeCheck:
    return RuntimeCheck(status=CheckStatus.SAFETY_STOP.value, codes=("SAFETY_STOP",), refusal=True, detail=detail)


def abstain_check(detail: str) -> RuntimeCheck:
    return RuntimeCheck(status=CheckStatus.ABSTAIN.value, codes=("ABSTAIN",), abstained=True, detail=detail)
