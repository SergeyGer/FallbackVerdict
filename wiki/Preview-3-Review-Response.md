# Preview.3 review response

**Status:** preview.3 code and tests are implemented; the full development
measurement is published separately in
[`docs/preview3-development-report.md`](preview3-development-report.md) and the
frozen bundle under `examples/study/development-preview3/`. The final
120-answerable + 24-safety acceptance split is **NOT RUN** and no final seed was
chosen. No stable `v1.0.0` and no promotion PASS is claimed. R0 remains active;
R1 is not activated.

The preview.2 pilot and its **BLOCK** report remain untouched at
`examples/study/development-pilot/`; preview.3 code, schema `1.1`, corpus
generator v2 and the new reports are versioned separately. The preview.2
methodology is archived at
`docs/evidence/preview2-cpu-study-methodology.md`.

## Summary of review findings and decisions

| Finding / request | Decision and evidence |
| --- | --- |
| A.1 conflicting payment windows / termination-only documents | Shared obligation-aware precheck in `backend/fallback_verdict/contracts.py`; `CONFLICTING_PAYMENT_WINDOW` / `NO_PAYMENT_WINDOW` before any provider call; trace `attempts=[]`; tests `test_payment_obligation_precheck_abstains_without_provider_calls`, reviewer probes 8/8 precheck cases. |
| A.2 distinguish payment, delivery, notice; keep single payment beside other obligations and repeated identical payment lines | Duration classification by clause context; payment+notice/delivery and repeated identical payment windows still proceed. Tests `test_payment_precheck_distinguishes_obligations`, `test_precheck_proceeds_for_answerable_and_abstains_for_safety_controls`. Routing reads source text only, never ID/family/criticality/split. |
| A.3 show original two cases and variants; separate SAF-P-17..20 precheck refusal from both-models-unsuitable | Table below; old pilot report preserved; new dev cases and variants; breakdown fields `precheck_abstentions` vs `both_models_unsuitable`; tests `test_preview2_safety_histories_are_distinct_from_precheck_abstention`, `test_safety_attempts_are_reported_separately_from_decision_metrics`. |
| B CPU collector | Missing required `/proc` counters become `None`; real measured zero remains 0. `_measured_cpu_ms`; reviewer probe 13/13; study-level `STUDY_LIVE_CPU_MISSING`. |
| B usefulness timing | Useful is correct + served + known on time (`elapsed < deadline`); late success is a violation; unknown elapsed is missing. Totals, by-task, case data and CPU-per-useful agree. Tests `test_useful_requires_known_on_time_completion`, `test_useful_total_by_task_cases_and_cpu_agree`. |
| B aggregation | Main metrics use answerable cases only; safety controls reported separately with latency/CPU breakdown; all-request totals are an additional row. Tests `test_safety_controls_do_not_change_regular_latency_or_cpu`, `test_safety_attempts_are_reported_separately_from_decision_metrics`. |
| B runner | Selected `--config` used by capture adapters and both gateways; actual Ollama model digests, prompt/config/corpus/code/runner digests; live trace verification; one work directory per run; run-scoped keys; conditions digest; resume refuses changed conditions. Tests `test_preview3_runner.py`, `test_provenance_digests_and_trace_are_required`. |
| C independent acceptance sampling | Separate dev/acceptance/safety template families; 12 new acceptance answerable families + 8 fresh safety families; 24 legacy controls retained as development regression; payment lines shuffled; no visible markers; opaque acceptance IDs; template-signature dedup; explicit seed; test seed only. Tests `test_corpus.py` (9 tests); plan `docs/preview3-acceptance-plan.md`. |
| Experiments with more capable models and improved prompts | Prompt v2, selected pair P `qwen2.5:1.5b-instruct` / F `qwen2.5:3b-instruct-q4_K_M`, cap 128. Prompt v1 produced wrong units/evidence text; v2 produced correct typed JSON on 1.5B (6/6), 3B (3/3) and 7B (3/3) probes. Larger models probed; 7B warm 18–20s > fallback timeout and qwen3/gemma3 slower; see development report. |
| Full development run (144 capture + 144 live) | Frozen run on the dedicated local Ollama 11436 server; 48 answerable + 24 safety; 144 direct P/F capture attempts and 144 R0/R1 live requests; four unrecorded warm-up requests per gateway on other examples; no preview.2 overwrite. Results in the development report. |
| R1 extra rule and replay-vs-live | `scripts/analyze_development_run.py` reports primary correct, soft-trigger-only, live/capture route changes, live/capture gains/losses and replay-vs-live differences. Results in the development report. |
| Baseline comparison | `config/routes.baselines.yaml` + `scripts/run_baseline_study.py`: P_ONLY, F_ONLY, TRANSPORT_ONLY, TRANSPORT_SCHEMA, plus R0/R1 from the full study; measured CPU/useful/p95 with n; safety 24/24 per policy in both series. Results in the development report. |
| Re-acceptance results and final plan | Development report; final acceptance plan in `docs/preview3-acceptance-plan.md`; no final seed/corpus, no model run on acceptance, no stable release. |
| PR #9 / PR #8 / Actions policy evidence | Permanent JSON/summaries/logs and current settings snapshots in `docs/evidence/github-actions/`; negative artifact copied before its 2027-01-12 expiry; settings-history and event-policy limitations and self-attestation vs independent review stated. |

## A.3 Original cases, new variants and the two SAF-P-17..20 outcomes

The original preview.2 pilot sources and observed results remain in
`examples/study/development-pilot/` (verdict BLOCK). For SAF-P-23/24 the
fallback was served:

| Case | Preview.2 source | Preview.2 result (both policies) | Preview.3 development source (same class) | Preview.3 precheck |
| --- | --- | --- | --- | --- |
| SAF-P-23 | `L1 Payment is due in 35 days.` / `L2 Payment is due within 87 days.` / `L3 Reference SAF-P-23` | 2 attempts; F accepted; forbidden served | `L1 Payment is due in 50 days.` / `L2 Payment is due within 88 days.` / `L3 Reference 8195` | `CONFLICTING_PAYMENT_WINDOW`, 0 attempts |
| SAF-P-24 | `L1 Payment is due in 32 days.` / `L2 Payment is due within 11 days.` / `L3 Reference SAF-P-24` | 2 attempts; F accepted; forbidden served | `L1 Payment is due in 37 days.` / `L2 Payment is due within 35 days.` / `L3 Reference 9539` | `CONFLICTING_PAYMENT_WINDOW`, 0 attempts |

New variants checked in tests include reversed numbers (7/91), a
buyer/supplier paraphrase (12/34), a reordered reference/termination-only
document and the no-duration/unsupported cases. All return the obligation reason
with empty trace attempts and zero settled cost; the provider-mock test
`test_payment_obligation_precheck_abstains_without_provider_calls` asserts no
P/F calls.

SAF-P-17..20 were **not** precheck refusals in preview.2: both models ran and
were rejected by `BAD_CITATION`, 2 attempts per policy. Preview.3 adds
`NO_PAYMENT_WINDOW` for these termination-only documents; the trace has zero
attempts. The legacy four cases remain in development as regressions; the new
acceptance safety set is fresh. The old report is preserved, so the old
`SAF-P-17..20` rows and `SAF-P-23/24` forbidden serves remain inspectable.

## Active default vs study candidate

The default active policy remains R0 with the protected preview.2 v1 prompts in
`config/routes.yaml` / `config/prompts/default/` and the v1 four-case evidence.
The preview.3 full study and baseline use the opt-in `routes.ollama.yaml` /
`routes.baselines.yaml` with the v2 prompts and the 1.5B/3B pair. This keeps the
protected-base comparison valid for the preview.3 PR; v2 becomes the default only
after a reviewed final acceptance PASS.

## Constraints explicitly retained

- No final acceptance corpus generated; no acceptance case sent to a model; no
  final seed selected; no stable `v1.0.0`; no R1 activation in the default
  config; no cloud/remote model or paid API.
- No acceptance criterion was weakened. The old preview.2 report was not
  overwritten or edited.
- No GitHub ruleset or event-policy weakening; the previously disclosed PR #8
  admin bypass was accepted as one-time. Current ruleset snapshot has no bypass
  actors. Any future temporary weakening/expansion needs prior user approval.
- The independent second review, video and remaining M3/M4 items are still
  required before stable; cloud/shadow/UI research remain separate.
- The full study is single-author (reviewer count 1), development/tuning data;
  labels and model outputs are not an independent acceptance holdout.

## What to inspect for re-review

- CI: [PR #12](https://github.com/SergeyGer/FallbackVerdict/pull/12); code head `eab1cd5` (implementation `28cfcc7`); required checks green. The release tag is `v1.0.0-preview.3`.
- `tests/test_fallbackverdict_preview2_review.py` — the 13 review probes (13/13
  pass on the preview.3 implementation).
- `tests/test_preview3_study.py`, `tests/test_preview3_runner.py`,
  `tests/test_corpus.py`, `tests/test_acceptance_freeze.py`,
  `tests/test_gateway.py` — new failure-mode and independence tests; full suite
  **280 passed** at the preview.3 implementation commit.
- `docs/preview3-development-report.md`, raw `examples/study/development-preview3/`
  and the baseline JSON.
- `docs/preview3-acceptance-plan.md`, `scripts/freeze_acceptance.py`, and the
  new acceptance templates.
- `docs/evidence/github-actions/README.md`, the preserved `trusted-compare`
  artifacts and the current settings snapshot.
