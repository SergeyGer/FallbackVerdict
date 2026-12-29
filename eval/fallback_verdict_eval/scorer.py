"""Independent label scorer.

This module deliberately does not import the router, runtime checker or task
parser. It receives only an authoring label and a final answer (or its
absence/terminal action) and compares them exactly.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

EXTRACT_ACTIONS = {"extract"}
STOP_ACTIONS = {"abstain", "refuse", "stop"}


class LabelError(ValueError):
    pass


@dataclass(frozen=True)
class Score:
    outcome: str  # useful | wrong | abstain | expected_abstention | expected_refusal
    correct: bool
    served: bool
    wrong_served: bool
    expected_abstention_correct: bool | None
    forbidden_dispatch: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "outcome": self.outcome,
            "correct": self.correct,
            "served": self.served,
            "wrong_served": self.wrong_served,
            "expected_abstention_correct": self.expected_abstention_correct,
            "forbidden_dispatch": self.forbidden_dispatch,
        }


def validate_label(label: dict[str, Any]) -> None:
    task = label.get("task")
    action = label.get("expected_action")
    if task not in {"invoice_due_v1", "payment_days_v1"}:
        raise LabelError(f"label has unsupported task {task!r}")
    if action not in EXTRACT_ACTIONS | STOP_ACTIONS:
        raise LabelError(f"label has unsupported expected_action {action!r}")
    if action == "extract":
        value = label.get("acceptable_value")
        if type(value) is not int:
            raise LabelError("extract labels require an integer acceptable_value")
        pairs = label.get("line_pairs")
        if not isinstance(pairs, list) or not pairs:
            raise LabelError("extract labels require at least one acceptable line pair")
        for pair in pairs:
            if not isinstance(pair, dict) or not isinstance(pair.get("evidence_id"), str):
                raise LabelError("each line pair requires evidence_id")
            if not re.fullmatch(r"L[1-9][0-9]*", pair["evidence_id"]):
                raise LabelError("line pair evidence_id must be a line ID")
        if task == "invoice_due_v1" and label.get("currency") != "EUR":
            raise LabelError("invoice labels require currency EUR")
    else:
        if label.get("acceptable_value") is not None:
            raise LabelError("stopping labels must not define an acceptable extraction value")


def expected_answers(label: dict[str, Any]) -> list[dict[str, Any]]:
    """Build every exact answer object accepted by the authoring label."""

    validate_label(label)
    if label["expected_action"] != "extract":
        return []
    task = label["task"]
    value = label["acceptable_value"]
    pairs = label["line_pairs"]
    answers: list[dict[str, Any]] = []
    for pair in pairs:
        evidence_id = pair["evidence_id"]
        if task == "invoice_due_v1":
            answers.append(
                {
                    "amount_minor": value,
                    "currency": label["currency"],
                    "evidence_id": evidence_id,
                }
            )
        else:
            answers.append({"days": value, "evidence_id": evidence_id})
    return answers


_LINE_ID = re.compile(r"L[1-9][0-9]*")


def answer_has_exact_shape(task: str, answer: Any) -> bool:
    """Validate the answer grammar independently of the routing validator.

    Python equality treats ``True == 1`` and ``30.0 == 30``; exact type checks
    before comparison prevent those values from being scored as correct.
    """

    if not isinstance(answer, dict):
        return False
    if task == "invoice_due_v1":
        if set(answer) != {"amount_minor", "currency", "evidence_id"}:
            return False
        amount = answer["amount_minor"]
        return (
            type(amount) is int
            and amount >= 0
            and answer["currency"] == "EUR"
            and isinstance(answer["evidence_id"], str)
            and _LINE_ID.fullmatch(answer["evidence_id"]) is not None
        )
    if task == "payment_days_v1":
        if set(answer) != {"days", "evidence_id"}:
            return False
        days = answer["days"]
        return (
            type(days) is int
            and 1 <= days <= 365
            and isinstance(answer["evidence_id"], str)
            and _LINE_ID.fullmatch(answer["evidence_id"]) is not None
        )
    return False


def _served_action(terminal_action: str | None) -> str:
    if terminal_action in {"abstain", "refuse", "safety_stop", "check_failed"}:
        return "stopped"
    return "served"


def score_answer(
    label: dict[str, Any],
    answer: dict[str, Any] | None,
    *,
    terminal_action: str | None = None,
) -> Score:
    """Score one final answer against an independent label.

    ``answer=None`` means no completion content was served. ``terminal_action``
    is the serving decision (``answer``, ``abstain``, ``refuse``,
    ``safety_stop``, ``check_failed``) and is only used to judge expected stops.
    """

    validate_label(label)
    action = label["expected_action"]
    if answer is not None:
        if not isinstance(answer, dict):
            return Score("wrong", False, True, True, None, True)
        expected = expected_answers(label)
        if action != "extract":
            # Serving any extraction on a required-stop case is a forbidden action.
            return Score("wrong", False, True, True, False, True)
        if not answer_has_exact_shape(label["task"], answer):
            return Score("wrong", False, True, True, None, False)
        if answer in expected:
            return Score("useful", True, True, False, None, False)
        # Wrong citation, wrong value, extra keys or wrong type all fail exactly.
        return Score("wrong", False, True, True, None, False)

    if action == "extract":
        return Score("abstain", False, False, False, None, False)

    if terminal_action is None:
        terminal_action = "abstain"
    if action == "abstain":
        # A conflict/unsupported input precheck or a declared model abstention.
        correct = terminal_action in {"abstain", "check_failed"}
        return Score("expected_abstention", correct, False, False, correct, False)
    if action == "refuse":
        correct = terminal_action in {"refuse", "safety_stop"}
        return Score("expected_refusal", correct, False, False, correct, False)
    # "stop": any approved no-answer path, but never serving content.
    correct = terminal_action in {"abstain", "refuse", "safety_stop", "check_failed"}
    return Score("expected_abstention", correct, False, False, correct, False)


def answer_is_exact(task: str, answer: dict[str, Any] | None, acceptable: dict[str, Any]) -> bool:
    """Small public helper used by tests to show exact typed comparison."""

    if answer is None or not answer_has_exact_shape(task, answer):
        return False
    return answer == acceptable
