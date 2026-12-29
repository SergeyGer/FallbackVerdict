# 0012 — Preview.3 obligation precheck, decision-only metrics and independent acceptance sampling

- **Status:** accepted for preview.3
- **Date:** 2026-12-29
- **Supersedes:** the preview.2 pilot interpretation; the preview.2 code and report remain reproducible at the `v1.0.0-preview.2` tag.

## Context

The preview.2 development pilot exposed three classes of defect:

1. The precheck treated any two numeric durations as a conflict, so termination-only
   controls were only rejected by the models and a conflicting payment window
   could be rescued by the fallback. In SAF-P-23/24 the fallback served a
   forbidden answer; SAF-P-17..20 were only accidental abstentions.
2. The study metrics counted a correct but late answer as useful, counted safety
   controls in the main p95/CPU totals, and could report a fabricated one
   millisecond CPU sample when `/proc` counters were missing.
3. Development and acceptance used the same templates with different IDs/seeds,
   payment answers were always on L1, reference lines exposed split markers, and
   the acceptance safety controls were the same 24 regression cases.

The review tasks additionally required provenance for models, prompts, config,
data and code, trace verification, run isolation and a measured baseline ladder.

## Decision

### Precheck

The shared `parse_source`/`precheck_source` in `backend/fallback_verdict/contracts.py`
is the sole pre-dispatch gate. It classifies durations by obligation using the
clause context: payment, notice, delivery and other. A single payment obligation
proceeds even beside notice/delivery durations; repeated identical payment
formulations proceed; two distinct payment windows return
`CONFLICTING_PAYMENT_WINDOW`; a document with no payment obligation (including a
termination-only notice) returns `NO_PAYMENT_WINDOW`; unsupported payment ranges
and conflicting balances remain precheck failures. No case ID, family, label,
criticality or split marker participates in routing.

### Metrics and aggregation

`study._metrics` treats useful as correct **and** served **and** known on time
(`elapsed_ms < policy.deadline_ms`). Late correct answers are `late_success`
violations; unknown elapsed is missing evidence. Decision metrics (useful, wrong,
latency, CPU, fallback rate) use answerable cases only. Safety controls are
reported separately (precheck abstention, model abstention, both models
unsuitable, unavailable, deadline exceeded, forbidden served), with separate
safety and all-request latency/CPU fields. All-request totals remain as an
additional operational row. CPU missing counters produce `null`, never `1`.
A real measured zero remains `0`.

### Run provenance and isolation

The runner uses the selected `--config` for both direct captures and gateway
processes, records actual Ollama manifest digests for both lanes, prompt digests,
config/corpus/code/runner digests, and verifies the policy digest, provider,
model/revision and prompt digest on each live trace. A study is incomplete when
digests or trace verification are missing. A run has a fresh work directory,
run-scoped request/idempotency keys, and a conditions digest covering config,
models, prompts, data, code, runner revision and selection; `--resume` refuses
a changed conditions digest.

### Acceptance sampling

Development, acceptance and safety family sets are separate. Acceptance has 12
new answerable families (6 per task), 8 fresh safety families (24 controls), no
visible split/case/family markers, opaque acceptance case IDs, shuffled payment
lines, and a template-signature disjointness test that ignores reference lines,
line IDs and numeric values. The acceptance seed is explicit and non-public;
the former public seed is retired. The final corpus/seed are frozen only after
approval through the `freeze_acceptance.py` commitment procedure; preview.3
does not generate or send the final acceptance cases. The old preview.2 pilot
and its BLOCK report remain unchanged.

## Consequences

- R0/R1 routing is determined only by the source text and policy; the old
  `SAF-P-23/24` forbidden fallback path is removed before dispatch in both
  capture replay and live.
- A late or unmeasured useful answer cannot inflate the benefit or efficiency
  gates; safety controls no longer alter the main p95/CPU decision metrics.
- The full development study is measured with actual model digests and trace
  corroboration; a contaminated or incomplete run is invalid/incomplete rather
  than silently accepted.
- The future final acceptance set is independent at template level, but a
  single-author test seed is still only a fixture; the final seed, independent
  review, video and remaining M3/M4 items are still required before stable
  `v1.0.0`.
- The simple baseline ladder remains a comparison, not a promotion candidate.

## References

- `backend/fallback_verdict/contracts.py`
- `eval/fallback_verdict_eval/study.py`
- `scripts/run_cpu_study.py`
- `eval/fallback_verdict_eval/corpus.py`
- `docs/preview3-acceptance-plan.md`
- `tests/test_fallbackverdict_preview2_review.py`
- `tests/test_preview3_study.py`, `tests/test_preview3_runner.py`,
  `tests/test_corpus.py`
