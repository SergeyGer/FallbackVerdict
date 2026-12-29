# Preview.3 acceptance-sampling plan and freeze procedure

Status: **plan only**. The final acceptance corpus has not been generated or sent
to any model, and the final seed/composition is not fixed in this change. The
development study in `examples/study/development-preview3` is tuning evidence,
not acceptance evidence. `v1.0.0` is not published.

## 1. Why the previous split was not independent

At preview.2 the development and acceptance generators used the same document
templates with different family IDs and seeds. The payment answer was always on
L1 in the payment templates. Reference lines exposed `INV`/`PAY`/`SAF` codes,
and the only safety controls were the same 24 regression cases in both splits.

Preview.3 changes the generator, not just the seed.

## 2. What is independent now

`eval/fallback_verdict_eval/corpus.py` now has separate family definitions:

- `DEVELOPMENT_INVOICE_FAMILIES` / `DEVELOPMENT_PAYMENT_FAMILIES` (tuning data);
- `ACCEPTANCE_INVOICE_FAMILIES` / `ACCEPTANCE_PAYMENT_FAMILIES` (future final);
- `DEVELOPMENT_SAFETY_INVOICE_FAMILIES` /
  `DEVELOPMENT_SAFETY_PAYMENT_FAMILIES` (the legacy 24 regression controls);
- `ACCEPTANCE_SAFETY_INVOICE_FAMILIES` /
  `ACCEPTANCE_SAFETY_PAYMENT_FAMILIES` (fresh 24 safety controls).

The acceptance templates are not permutations of the development templates:

- invoice layouts add distinct statement/remittance/audit/duplicate/prepaid
  layouts and extra non-balance context lines;
- payment layouts use a notice exception, buyer/supplier wording, renewal,
  delivery, repeated differently-worded payment lines and a governing-law
  paraphrase; the correct payment line is shuffled among L1/L2/L3;
- safety acceptance templates reorder clauses, add statement/supplier context
  and paraphrase the payment conflict; they are not the legacy 24 cases.

`GENERATOR_REVISION` is `fallback-verdict-corpus-v2`. `generate_corpus("acceptance")`
now **requires an explicit seed**; there is no default acceptance seed and no
acceptance seed in `DEFAULT_SEEDS`. The former public acceptance seed
`20270101` is retired and must not be used for the final split.

### Visible-marker and duplicate rules

- Source text contains no `DEV`/`ACC`/`SAF` marker, case ID, family name or
  criticality index. Reference lines use only an opaque numeric reference.
- Acceptance case IDs are opaque (`c-<12 hex>`), including safety controls;
  acceptance source titles are generic (`Invoice document`, `Contract extract`,
  `Safety control`). Criticality and family remain in labels only.
- `tests/test_corpus.py` checks template-level separation after dropping
  reference lines, line IDs and numeric values, and checks that all 12
  acceptance answerable families and 8 acceptance safety families have distinct
  signatures. It also checks the correct payment line is not always L1 and that
  both splits' safety controls are abstained by the precheck.
- Duplicate detection is at two levels: exact normalised input uniqueness for
  every corpus and template-signature disjointness between development and
  acceptance. The engine's own duplicate check remains exact-input based; the
  cross-split template test is the independence gate.

The legacy 24 safety controls remain in the development split as regression
fixtures (same IDs/classes, now without visible reference codes). The old
preview.2 pilot remains untouched in `examples/study/development-pilot` with its
original BLOCK report and checksums. New rules and reports are versioned
separately (study schema `1.1`, corpus generator v2, new preview.3 paths).

A test-only acceptance seed (`TEST_ACCEPTANCE_SEED = 90_270_101`) is used by
`tests/` and the synthetic gate control. It is a public fixture, **not** the
final seed, and its cases are not used for any measured study. CI never calls a
model on acceptance data.

## 3. Future final composition (to be frozen after the next-stage approval)

The committed generator produces 144 cases:

| Component | Count |
| --- | ---: |
| Invoice answerable (6 acceptance families x 10) | 60 |
| Payment answerable (6 acceptance families x 10) | 60 |
| Critical answerable (2 per stratum x 12) | 24 |
| Fresh safety controls (4 family classes per task) | 24 |
| **Total** | **144** |

The 120 answerable cases have 6 strata per task, 10 cases per stratum and 2
critical cases per stratum. The 24 safety controls cover the same risk classes as
the legacy controls with fresh templates: conflicting explicit balances, missing
balance, unsupported currency, inconsistent arithmetic, no duration,
termination-only duration, unsupported duration and conflicting payment windows.

This composition is a plan, not a frozen corpus. The final seed and the resulting
case set must be generated only after the user approves the next stage.

## 4. Freeze procedure

1. **Freeze code and prompts.** The final acceptance run uses a clean commit of
   the frozen preview.3 code, prompts, config and generator revision. No prompt,
   threshold, precheck or corpus change is allowed after the commitment.
2. **Generate the seed offline.** Use a Csprng/offline source for a 128-bit
   integer, store it in a private file with mode 0600 outside the repository, and
   never commit or print it. The seed must not be derived from public data.
3. **Create the private corpus and hash commitment.**
   `python scripts/freeze_acceptance.py commit --seed-file <private-seed> \
   --out <private-dir-outside-repo> --commitment docs/acceptance-commitment.json \
   --operator <name>` writes the full corpus only to the private directory and
   writes a commitment containing counts, corpus/case-order/source-template
   hashes and a seed commitment (not the seed, not the cases). The final
   commitment is committed **without** the private corpus and seed.
4. **Independent review before any model call.** A reviewer other than the
   author checks the commitment, the generator revision and the clean code
   commit. The reviewer signs/records the commitment. No acceptance case is
   sent to a model before this point. The operator confirms no model run has
   occurred.
5. **Run the frozen acceptance study.** Use only the frozen code/seed/corpus and
   the v2 study profile (`config/routes.ollama.yaml`). The default active
   `config/routes.yaml` remains on the protected v1 prompts; a PASS would promote
   v2 to the default as a separate reviewed policy change, updating the active
   prompt path and the four-case evidence together.
   The runner already requires `--split acceptance --seed <secret>
   --promotion-evidence` and refuses to start otherwise. Run the full 144-case
   capture matrix (288 direct P/F capture attempts) and the full 144-case live
   R0/R1 series (288 client requests), including all 24 safety controls and all
   24 critical cases in both series. Safety 24/24 is required for both policies
   and both series; any forbidden served control, late success or missing
   measurement stops the run and keeps BLOCK. There is no cache/key reuse across
   changed conditions; `--resume` only continues the same conditions digest in
   the same run directory.
6. **Verify and publish after the run.** Verify the private corpus against the
   commitment with
   `python scripts/freeze_acceptance.py verify --commitment docs/acceptance-commitment.json \
   --corpus <private-dir>/corpus.json --seed-file <private-seed>`.
   Only after the frozen run and verification may the seed, corpus and run
   evidence be published/archived. Record any deviation; do not replace a bad
   case or rerun a failed attempt.
7. **Decision.** The acceptance result is measured evidence with a single-author
   review caveat until an independent second review, video and remaining M3/M4
   items are done. The stable `v1.0.0` decision stays separate from preview.3.

The helper refuses to write a private corpus inside the repository and refuses
`--purpose final` on a dirty git worktree. It never calls a model. The current
change adds the helper and its tests but **does not** generate or commit the
final acceptance corpus, seed or commitment.

## 5. Explicit non-actions in preview.3

- No final acceptance corpus generated; no acceptance case sent to a model.
- No final seed selected or committed.
- No stable `v1.0.0` release; no R1 activation in the default config.
- No cloud/remote model, no paid API, no shadow traffic.
- No weakening/expansion of GitHub rules or acceptance thresholds.
