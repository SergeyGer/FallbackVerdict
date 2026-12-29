# Preview.3 model/prompt experiment (`pair-study`)

All experiments used `generate_corpus("development")` only. No acceptance split was
generated, inspected, persisted or sent to a model. No tracked file was modified by
this work; raw artifacts are under `var/preview3-experiments/`.

## Recommendation

* **Primary P:** `qwen2.5:1.5b-instruct`
* **Fallback F:** `qwen2.5:3b-instruct-q4_K_M`
* **Prompts:** keep the current `config/prompts/invoice_due_v1.txt` and
  `config/prompts/payment_days_v1.txt` (the v2 content, sha256 `bc194a42...` /
  `b973cbdc...`). This is the only improved prompt set with useful measured
  coverage (1.5b 6/6 useful; 3b 3/3 invoice useful; 7b 3/3 invoice useful).
* **Alternate improved prompts:** `prompts/v3` (compact, fewer tokens) and
  `prompts/v4` (explicit examples). Both add explicit conflict-abstention wording.
  Only one v3 case was measured before the host's running study took the Ollama
  service; treat v3/v4 as candidates to benchmark before adopting.

The pair is the quality-oriented choice. **1.5b fits the 12 s primary window in the
warm observations (3.0–11.7 s for 22-token outputs), while 3b is borderline for the
16 s fallback window (5.3–34.5 s depending on the case/load).** If a hard 16 s
fallback guarantee is required, `gemma3:4b` (one warm probe 10.3 s, but only one
simple invoice measured) needs a proper accuracy validation before use. Do not use
7b or qwen3:4b for this CPU budget.

## Provenance (important)

The repository changed under this experiment while preview.3 was being implemented:

* Session start was `4e0745b` with the original v1 prompts and the old precheck/
  corpus. Early direct probes (v1) used that state and the old development corpus.
* During the session the lead committed `28cfcc7` and then `4efed04`. The current
  working tree (`4efed04`) contains the new obligation-aware precheck and **the v2
  prompts in `config/prompts/`**. Therefore a run that reads `config/prompts/` after
  ~17:29 measures v2, not v1.
* `runs/manifest-v1-...json` and the directory name `runs/` are historical labels:
  its recorded prompt hashes `bc194a42...`/`b973cbdc...` equal the current v2
  prompts. The two successful calls in `runs/attempts.jsonl` are v2 calls.
* `v1-capture-analysis-partial.json` is also v2 prompt output, not v1. It is a
  partial snapshot of the concurrently running development study
  (`preview3-full-20261229b/c`), not a deliberate baseline.
* The true original v1 prompts are preserved from git at
  `prompts/v1_original/` for reproducibility.

Current code used for scoring/precheck: commit `4efed04` (file hashes in
`runs/manifest-v1-qwen2.5_1.5b-instruct.json`; `backend/fallback_verdict/contracts.py`
sha256 `a2916cef...`).

## Fixed development subsets

* `subset.json`: 18 cases — one case from each of the 12 answerable families
  (index 01) plus six safety controls across both tasks.
* `variant-subset.json`: 12 cases — one case from each answerable family; six
  overlap the lead's v2 probe (index 00) so v2/v3/v4 can be compared on identical
  inputs; the other six are index 01.

Precheck/R1 metadata is stored per case in both subset files. Under current code,
all selected safety controls would abstain before dispatch.

## Observed accuracy

### v2 prompts (lead's 6-case probe, same inputs for each model)

| model | invoice | payment | total | notes |
|---|---:|---:|---:|---|
| qwen2.5:1.5b-instruct | 3/3 | 3/3 | 6/6 | all schema/value/citation correct |
| qwen2.5:3b-instruct-q4_K_M | 3/3 | n/a | 3/3 | invoice cases only |
| qwen2.5:7b-instruct-q4_K_M | 3/3 | n/a | 3/3 | invoice cases only |
| qwen2.5:0.5b-instruct | 2/3 | 1/1 | 3/4 | failed REORDERED-00: returned Total 48067/L3 instead of Amount due 22844/L1 |

The concurrent development study's partial v2 capture (invoice simple/reordered,
1.5b/3b) had 11/11 useful records. It was stopped after 11 lanes.

### v3/v4 prompts

* v3 on 1.5b: one measured case (`INV-DEV-SIMPLE-00`) was useful (3.65 s wall,
  prompt-eval 0.93 s, eval 2.69 s). The remaining 11 attempts were transport
  failures while the Ollama service was down; they are preserved in
  `runs-variant/attempts.jsonl` and are **not** model failures.
* v4: not measured (the shared host was occupied by the main development study,
  and concurrent experiment processes were terminated).
* The old v1 baseline was only a single-case probe, but it exposes the failures the
  improved prompts address: 0.5b returned a float `amount_minor` (schema invalid),
  1.5b returned amount `100` instead of `10033`, and 3b put line text in
  `evidence_id` (`"L3 Amount due EUR 100.33"`). gemma3/qwen3/7b got that one case
  right but are too slow or unvalidated for the subset.

## Observed latency (direct `/api/chat`, `format:"json"`, temperature 0, max 512)

Warm means `wall - load_duration`. Cold loads are large; the gateway/study warms
models and the service keeps them loaded for 30 minutes.

| model | cold observed | warm observed | verdict |
|---|---:|---:|---|
| qwen2.5:1.5b-instruct | 16.6–38.2 s | 3.0–11.7 s (six v2 calls) | best primary fit |
| qwen2.5:3b-instruct-q4_K_M | 45.9–62.3 s | 5.3–34.5 s (v2; most 13–22 s) | borderline/over 16 s fallback |
| qwen2.5:0.5b-instruct | 15.6–20.4 s | 4.7–16.6 s | sometimes fast, unreliable (0.5b 3/4 v2) |
| gemma3:4b | 31.5 s | 10.3 s (one simple invoice, v1) | borderline; accuracy unvalidated |
| qwen2.5:7b-instruct-q4_K_M | 54.3–61.7 s | 18.4–34.5 s (v2) | too slow for 16 s |
| qwen3:4b-instruct-2507 | 75.6 s | not obtained; one JSON-mode call hung >300 s | too slow/unreliable |

## R1's extra rule

With the current precheck (`4efed04`), `multiple_durations` is true for every
payment case that also contains a termination/renewal/delivery duration. On the
full development split, `soft_trigger(R1)` differs from R0 on 14 cases: 12
answerable (termination, renewal, delivery; 4 cases each) plus 2 payment-safety
conflicts (those precheck-abstain, so no dispatch). Thus R1 can replace a
runtime-valid primary answer on **unambiguous payment+notice/delivery cases**,
not only conflicts. Under P=1.5b/F=3b that routes those cases to the less
time-budget-safe 3b. If the intent is to escalate only ambiguous payment windows,
the trigger should use the payment-duration field (for example
`len(precheck.payment_durations) > 1`), not all durations.

## Files

* `subset.json`, `variant-subset.json` — fixed inputs, labels, precheck and R1 flags.
* `runs/attempts.jsonl`, `runs/warmups.jsonl` — raw measured calls (historical `v1`
  label; prompt hashes show v2), including two 22 s timeouts.
* `runs/manifest-*.json` — call parameters, prompt/code hashes, git state.
* `runs-variant/attempts.jsonl` — v3 one-case success plus 11 service-outage
  transport failures (do not count as model outcomes).
* `lead-snapshots/*.json` — raw v2 probe records from the lead.
* `lead-v2-analysis.json` — independent rescoring of the v2 probe with the current
  scorer.
* `v1-capture-analysis-partial.json` — partial v2 captures from the concurrent
  development study.
* `prompts/v1_original`, `prompts/v2`, `prompts/v3`, `prompts/v4`.
* `run_direct.py`, `make_subset.py`, `make_variant_subset.py`, `score_*.py` — harness.
