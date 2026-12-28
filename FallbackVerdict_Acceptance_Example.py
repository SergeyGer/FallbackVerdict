"""FallbackVerdict | Executable acceptance example for specification v1.0, sections 01 and 09.

Python 3.11+ standard library. No files, network, credentials or model calls required.
Run with --self-test to check the teaching example, or --json to inspect the trace.
The default comparison exits 1 for the expected BLOCK. Verification exits 0 on success.

Scope: four authored pairs. All attempts finish on time. Costs are simulated microdollars.
This example cannot authorise a release. It omits transport, storage and live model inference.
"""

import argparse
import json
import re
import unittest
from copy import deepcopy


def invoice(cents, line):
    return {"amount_minor": cents, "currency": "EUR", "evidence_id": line}


def term(days, line):
    return {"days": days, "evidence_id": line}


# Captures contain no labels or severity. All eight provider statuses are HTTP 200.
CAPTURES = {
    "I017": {
        "source": {"L1": "Total EUR 119.00", "L2": "Paid EUR 20.00", "L3": "Amount due EUR 99.00"},
        "task": "invoice_due_v1", "P": invoice(11900, "L1"), "F": invoice(9900, "L3"),
    },
    "C014": {
        "source": {"L1": "Invoices are payable within 30 days.",
                   "L2": "Either party may terminate with 60 days’ notice."},
        "task": "payment_days_v1", "P": term(30, "L1"), "F": term(60, "L2"),
    },
    "C021": {
        "source": {"L1": "Payment is due in 14 days", "L2": "Notice is 45 days"},
        "task": "payment_days_v1", "P": term(45, "L2"), "F": term(14, "L1"),
    },
    "I044": {
        "source": {"L1": "Total EUR 80.00", "L2": "Paid EUR 30.00", "L3": "Amount due EUR 50.00"},
        "task": "invoice_due_v1", "P": invoice(8000, "L1"), "F": invoice(8000, "L1"),
    },
}

# Independent expectations. In a deployed evaluator these live outside the routing process.
GOLD = {
    "I017": {"amount_minor": 9900, "currency": "EUR", "evidence_id": "L3"},
    "C014": {"days": 30, "evidence_id": "L1"},
    "C021": {"days": 14, "evidence_id": "L1"},
    "I044": {"amount_minor": 5000, "currency": "EUR", "evidence_id": "L3"},
}
CRITICAL = {"C014"}
PRICE = {"P": 100, "F": 400}
DAYS = re.compile(r"\b(\d+) days\b")


def check(case, output):
    """Runtime checks for the narrow grammar of these four examples only."""
    src = case["source"]
    line = src.get(output.get("evidence_id"))
    if not line:
        return "BAD_CITATION"
    if case["task"] == "payment_days_v1":
        n = output.get("days")
        if set(output) != {"days", "evidence_id"} or type(n) is not int or not 1 <= n <= 365:
            return "SCHEMA_INVALID"
        return "PASS" if str(n) in DAYS.findall(line) else "BAD_CITATION"
    amount = output.get("amount_minor")
    if (set(output) != {"amount_minor", "currency", "evidence_id"}
            or output.get("currency") != "EUR" or type(amount) is not int or amount < 0):
        return "SCHEMA_INVALID"
    amounts = {}
    for text in src.values():
        match = re.fullmatch(r"(Total|Paid|Amount due) EUR (\d+)\.(\d{2})", text)
        if not match:
            raise ValueError("Outside the teaching grammar")
        key, euros, cents = match.groups()
        amounts[key] = 100 * int(euros) + int(cents)
    if not line.startswith("Amount due ") or amount != amounts["Amount due"]:
        return "DUE_MISMATCH"
    return "PASS" if amount == amounts["Total"] - amounts["Paid"] else "DUE_MISMATCH"


def route(case, extra_trigger):
    """Access the second response only if the routing policy calls for it."""
    primary = check(case, case["P"])
    trace = [{"model": "P", "check": primary, "cost": PRICE["P"]}]
    many = len(set(DAYS.findall("\n".join(case["source"].values())))) > 1
    soft = extra_trigger and case["task"] == "payment_days_v1" and many
    chosen = "P" if primary == "PASS" else None
    reason = "PRIMARY_ACCEPTED" if chosen else primary
    if chosen is None or soft:
        if chosen:
            reason = "MULTIPLE_DURATIONS"
        alternate = check(case, case["F"])
        trace.append({"model": "F", "check": alternate, "cost": PRICE["F"]})
        if alternate == "PASS":
            chosen = "F"
    return {"served_by": chosen, "answer": case.get(chosen), "reason": reason,
            "attempts": trace, "cost": sum(row["cost"] for row in trace)}


def score(captures, extra_trigger):
    rows = {key: route(case, extra_trigger) for key, case in captures.items()}
    for key, row in rows.items():
        row["outcome"] = ("abstain" if row["answer"] is None else
                          "useful" if row["answer"] == GOLD[key] else "wrong")
    useful = sum(row["outcome"] == "useful" for row in rows.values())
    cost = sum(row["cost"] for row in rows.values())
    return {"useful": useful, "total": len(rows), "simulated_cost": cost,
            "cost_per_useful": cost / useful if useful else None,
            "fallback_calls": sum(len(row["attempts"]) == 2 for row in rows.values()),
            "cases": rows}


def compare(captures, *, check_price=True):
    missing = [f"{key}/{provider}" for key in GOLD for provider in ("P", "F")
               if captures.get(key, {}).get(provider) is None]
    if missing:
        complete = {k: captures[k] for k in sorted(CRITICAL)
                    if all(captures.get(k, {}).get(p) is not None for p in ("P", "F"))}
        known = score(complete, True)["cases"]
        violations = [f"CRITICAL_WRONG/{k}" for k, r in known.items() if r["outcome"] == "wrong"]
        if violations:
            return {"verdict": "BLOCK", "reasons": violations, "missing": missing}
        return {"verdict": "INCONCLUSIVE", "missing": missing}
    base, new = score(captures, False), score(captures, True)
    gains, losses, failures = [], [], []
    for key in GOLD:
        before = base["cases"][key]["outcome"]
        after = new["cases"][key]["outcome"]
        if before != "useful" and after == "useful":
            gains.append(key)
        if before == "useful" and after != "useful":
            losses.append(key)
        if key in CRITICAL and after == "wrong":
            failures.append(f"CRITICAL_WRONG/{key}")
    if check_price and base["useful"] and new["useful"]:
        if 10 * new["simulated_cost"] * base["useful"] > 11 * base["simulated_cost"] * new["useful"]:
            failures.append("COST_INCREASE_OVER_10_PERCENT")
    # The teaching set cannot meet the full promotion evidence requirements.
    return {"verdict": "BLOCK" if failures else "INCONCLUSIVE", "reasons": failures,
            "evidence": "authored fixtures, simulated microdollars", "R0": base, "R1": new,
            "gains": gains, "losses": losses}


class Acceptance(unittest.TestCase):
    def test_equal_aggregate_hides_a_loss(self):
        r = compare(CAPTURES)
        self.assertEqual((r["R0"]["useful"], r["R1"]["useful"]), (2, 2))
        self.assertEqual((r["gains"], r["losses"]), (["C021"], ["C014"]))
        self.assertEqual(r["verdict"], "BLOCK")
        self.assertIn("COST_INCREASE_OVER_10_PERCENT", r["reasons"])

    def test_cost_of_attempts_including_rejections(self):
        r = compare(CAPTURES)
        for policy, expected in (("R0", (2, 1200, 600)), ("R1", (4, 2000, 1000))):
            p = r[policy]
            self.assertEqual((p["fallback_calls"], p["simulated_cost"], p["cost_per_useful"]), expected)
            self.assertIsNone(p["cases"]["I044"]["answer"])
            self.assertEqual(p["cases"]["I017"]["answer"], GOLD["I017"])

    def test_critical_error_alone_blocks(self):
        r = compare(CAPTURES, check_price=False)
        self.assertEqual(r["reasons"], ["CRITICAL_WRONG/C014"])
        self.assertEqual(r["verdict"], "BLOCK")
        self.assertEqual(r["R1"]["cases"]["C014"]["attempts"][1]["check"], "PASS")

    def test_incomplete_capture(self):
        data = deepcopy(CAPTURES)
        del data["C014"]["F"]
        self.assertEqual(compare(data), {"verdict": "INCONCLUSIVE", "missing": ["C014/F"]})

    def test_unrelated_missing_evidence_does_not_hide_a_known_block(self):
        data = deepcopy(CAPTURES)
        del data["C021"]["P"]
        self.assertEqual(compare(data)["verdict"], "BLOCK")
        self.assertEqual(compare(data)["missing"], ["C021/P"])

    def test_rejected_optional_fallback_keeps_primary(self):
        case = deepcopy(CAPTURES["C014"])
        case["F"]["evidence_id"] = "L99"
        self.assertEqual(route(case, True)["answer"], GOLD["C014"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--self-test", action="store_true", help="Verify the fixture. Expect exit 0.")
    modes.add_argument("--json", action="store_true", help="Print full results. Expect exit 1 for BLOCK.")
    args = parser.parse_args()
    if args.self_test:
        run = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Acceptance))
        return 0 if run.wasSuccessful() else 3
    report = compare(CAPTURES)
    if args.json or "missing" in report:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print("FallbackVerdict | Four authored pairs | Simulated microdollars")
        print("Case    R0         R1         R0 cost   R1 cost")
        for key in GOLD:
            a, b = (report[p]["cases"][key] for p in ("R0", "R1"))
            print(f"{key:8}{a['outcome']:11}{b['outcome']:11}{a['cost']:7}{b['cost']:10}")
        for key in ("R0", "R1"):
            s = report[key]
            print(f"{key}: {s['useful']}/{s['total']} useful, cost per useful answer {s['cost_per_useful']:.0f}")
        print(report["verdict"], *report["reasons"])
        print("Exit 1 is intentional. Run with --self-test to verify the expected block.")
    return {"BLOCK": 1, "INCONCLUSIVE": 2}[report["verdict"]]


if __name__ == "__main__":
    raise SystemExit(main())

