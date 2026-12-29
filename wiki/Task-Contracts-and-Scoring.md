# Task contracts and scoring

FallbackVerdict keeps two decisions in separate code and separate records:

1. **May this answer be served?** — runtime checks in `backend/fallback_verdict/contracts.py`.
2. **Was this answer correct?** — independent labels scored by
   `eval/fallback_verdict_eval/scorer.py`.

The runtime check never reads a label. The scorer never imports routing checks.
The fixture and model adapters never load `labels.json`.

## Input grammar

A task input is one UTF-8 text block with unique line IDs `L1` … `Ln` in
ascending order, one line per ID:

```text
L1 Total EUR 119.00
L2 Paid EUR 20.00
L3 Amount due EUR 99.00
```

Accepted rules:

- Exactly one ASCII space after each line ID.
- A non-empty text after the ID; no blank lines.
- Sequential IDs starting at `L1`.
- No URLs (`http://`, `https://`, `ftp://`, `file://`, `data:`, `www.`), control
  characters, attachments or external lookups.
- The request body is limited to 16 KiB; the source itself is limited to 16 KiB.

Rejections are typed source-input errors. The API maps them to 400
`UNSUPPORTED_REQUEST` or 413 `TOO_LARGE` before admission. A syntactically valid
source can still fail prechecks and return 422 `ABSTAIN` after admission.

## Input prechecks (before dispatch)

### `invoice_due_v1`

Recognised balance lines use the exact grammar:

```text
(Total|Paid|Amount due) EUR <euros>.<two-digit cents>
```

Distractor lines that do not match are ignored. Precheck abstains for:

- no recognised balance or no explicit `Amount due` line (`MISSING_DUE`)
- a currency other than EUR on a recognised balance line
  (`UNSUPPORTED_CURRENCY`)
- conflicting explicit values for the same label (`CONFLICTING_BALANCE`)
- explicit `Total` and `Paid` where `due != total - paid`
  (`INCONSISTENT_ARITHMETIC`)

A missing `Paid` line is allowed when `Amount due` is explicit. Conflicting
duplicate labels are not dispatched to a second model; the request abstains and
the reason is recorded. All calculations use integer cents.

### `payment_days_v1`

Durations are found by `<integer> days` across source lines.

- No duration: `NO_DURATION` precheck abstention.
- Durations but none in 1…365: `UNSUPPORTED_DURATION` abstention.
- Two or more distinct durations: still proceeds; the runtime signal
  `MULTIPLE_DURATIONS` is recorded. Multiple durations alone are a weak signal
  and never a hard rejection.

A model may return only the sole alternative object `{"abstain":true}`. A
declared abstention or provider safety refusal ends the request without
escalation.

## Output contracts

Model output must be exactly one strict JSON object:

- duplicate keys, `NaN`, `Infinity`, non-finite constants and trailing content
  are rejected (`INVALID_JSON`)
- missing, extra or wrongly typed fields are rejected (`SCHEMA_INVALID`)
- booleans are not accepted as integers
- no Markdown, prose or code fence is accepted
- provider content is capped at 8 KiB; no output is executed

| Task | Required fields | Runtime rules |
| --- | --- | --- |
| `invoice_due_v1` | `amount_minor` nonnegative integer, `currency` = `"EUR"`, `evidence_id` line ID | Cite an explicit `Amount due` line; returned amount must equal the cited due amount; if `Total` and `Paid` are explicit, `due = total - paid`; integer cents throughout |
| `payment_days_v1` | `days` integer 1…365, `evidence_id` line ID | Same integer followed by `days` on the cited line; record `MULTIPLE_DURATIONS` when the source has two or more distinct durations |

Machine-readable JSON Schemas are in
[`schemas/`](https://github.com/SergeyGer/FallbackVerdict/tree/main/schemas):
`invoice_due_v1.schema.json`, `payment_days_v1.schema.json` and
`label.schema.json`.

## Independent labels

Each case has a separate authoring record:

```json
{
  "task": "invoice_due_v1",
  "expected_action": "extract",
  "intended_field": "amount_minor",
  "acceptable_value": 9900,
  "currency": "EUR",
  "line_pairs": [
    {"evidence_id": "L3", "value": "Amount due EUR 99.00", "role": "explicit amount due"}
  ],
  "severity": "standard",
  "critical": false,
  "evidence_type": "authored_fixture",
  "rationale": "The consumer needs the outstanding balance, not the invoice total."
}
```

The evaluator compares the final answer to the exact answer objects implied by
the label. A wrong citation fails even if the number matches. Expected
abstentions are scored separately from correct extractions; serving content on a
required-stop control is a forbidden action.

### Why check and correctness differ

![C014 case file: payment window on L1 versus runtime-valid termination notice on L2](https://raw.githubusercontent.com/SergeyGer/FallbackVerdict/main/docs/assets/studio-c014.png)

C014's fallback answer is:

```json
{"days":60,"evidence_id":"L2"}
```

- Runtime check: **PASS** — L2 contains "60 days".
- Independent score: **wrong** — the payment window is 30 days on L1; L2 is a
  termination notice.

A separate test injects a deliberately faulty validator that rejects the correct
I017 answer; the independent scorer still accepts it. CI thus demonstrates both
directions of the boundary.

## Scoring pipeline

- `score_answer(label, answer, terminal_action=...)` returns `useful`, `wrong`,
  `abstain`, `expected_abstention` or `expected_refusal`, plus exactness and
  wrong-served flags.
- The replay report stores both the runtime check and the independent outcome
  for each captured lane (including an unattempted F) so reviewers can see
  where they disagree.
- Aggregate useful rate uses answerable extraction cases. Safety controls are
  counted separately.
- `gross_rescues`, `harmful_replacements` and `preventable_abstentions` are
  derived from P/F independent outcomes and whether the fallback was dispatched.

## Extension contract

To add a task, supply:

1. an input parser and precheck in `contracts.py` (or a new module with the same
   boundary)
2. a strict output schema in `schemas/`
3. runtime checks that answer only "may be served?"
4. an independent label format and at least one passing and one failing case
5. a task name in `TASKS`, config aliases and versioned prompt files
6. coverage in the scorer, replay, gateway and CI fixtures

Do not add routing checks to the scorer, gold values to the router or adapter,
or a rule that can only pass by reading labels. See
[ADR 0001](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/adr/0001-independent-scorer-boundary.md).

## Related pages

- [Evaluation methodology](Evaluation-Methodology)
- [Evidence bundle and CLI](Evidence-Bundle-and-CLI)
- [Gateway API](Gateway-API)

## Preview.2 scoring and missing-data rules

- The scorer checks exact JSON shape and types before comparing values. A boolean
  is not an integer; `30.0` is not `30`; extra keys fail. The invoice amount must
  be an integer number of minor units; payment days an integer.
- A wrong citation or value on a critical label blocks even when the runtime
  check passes.
- Missing captures do not erase an established safety or critical violation. The
  result is BLOCK with the omission list; full-sample numerical floors apply only
  to complete samples. If only omissions remain, the result is INCONCLUSIVE.
- A malformed or incompatible study package is invalid; absent study evidence is
  incomplete and cannot become PASS.
