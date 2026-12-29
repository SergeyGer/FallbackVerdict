# FallbackVerdict preview.3 — review response and compliance report

**Date:** 29 December 2026
**Scope:** the preview.2 independent review's three defect groups, the model/prompt
experiments, the full development run, the baseline ladder, the R1 route analysis
and the independent acceptance-sampling plan.
**Release:** `v1.0.0-preview.3` (prerelease). **No stable `v1.0.0` is published.**
**Active policy:** R0. The default active `config/routes.yaml` keeps the
protected v1 prompts and v1 four-case evidence; the v2 prompts/1.5B-3B pair are
the opt-in study profile. R1 is not promoted; the baseline ladder is not active.
**Final acceptance study:** **NOT RUN**; no final seed/corpus; no acceptance case
sent to a model.

The report separates four things:

1. the **four-case teaching control** (unchanged, BLOCK);
2. the **preserved preview.2 development pilot** (BLOCK; old schema/rules);
3. the **preview.3 full development study** (real local models, tuning data, 144
   direct captures + 144 live R0/R1 requests, measured baseline ladder);
4. the **final 120-answerable + 24-safety acceptance study** (outstanding).

No acceptance criterion was weakened, no thresholds changed, and no R1
activation occurred.

## 1. Review findings

| Finding | Resolution | Primary evidence |
| --- | --- | --- |
| **A.1** conflicting payment windows / termination-only controls | Obligation-aware precheck: conflicting payment windows and no-payment/termination-only documents return `ABSTAIN` before dispatch; trace attempts empty; cost 0. Old SAF-P-23/24 fallback rescue removed for both policies. | `backend/fallback_verdict/contracts.py`; `tests/test_fallbackverdict_preview2_review.py` (13/13); `tests/test_gateway.py::test_payment_obligation_precheck_abstains_without_provider_calls`; old/new table in [preview.3 review response](preview3-review-response.md). |
| **A.2** distinguish obligations; keep single/repeated payment; no metadata routing | Duration classification by clause context. Payment beside notice/delivery and repeated identical payment lines proceed; routing never reads ID/family/criticality/split. | `contracts.py`; `tests/test_fallbackverdict_preview2_review.py::test_payment_precheck_distinguishes_obligations`; `tests/test_corpus.py::test_precheck_proceeds_for_answerable_and_abstains_for_safety_controls`. |
| **A.3** original/new cases; SAF-P-17..20 precheck vs both-model-unsuitable | Old pilot preserved with 2-attempt `BAD_CITATION`/forbidden records; new development cases and variants; breakdown separates precheck abstention, model abstention and both-models-unsuitable. | `examples/study/development-pilot/`; `tests/test_preview3_study.py::test_preview2_safety_histories_are_distinct_from_precheck_abstention`, `test_safety_attempts_are_reported_separately_from_decision_metrics`. |
| **B.1** CPU missing -> 1 ms | Missing required counters become `null`; real zero stays zero; study marks incomplete. | `scripts/run_cpu_study.py::_measured_cpu_ms`; reviewer probe; `tests/test_preview3_study.py::test_provenance_digests_and_trace_are_required`; `test_study_gates.py` missing-CPU tests. |
| **B.2** late/unknown timing counted useful | Useful = correct + served + known-on-time; late success violates; unknown elapsed is missing; totals/by-task/cases/CPU-per-useful agree. | `eval/fallback_verdict_eval/study.py::_metrics`; reviewer probes; `tests/test_preview3_study.py::test_useful_total_by_task_cases_and_cpu_agree`. |
| **B.3** safety in main CPU/p95 | Decision metrics use answerable cases only; safety and all-request latency/CPU/breakdowns reported separately. | `study.py`; reviewer probe; `tests/test_preview3_study.py::test_safety_attempts_are_reported_separately_from_decision_metrics`. |
| **B.4** config/digests/trace/cache reuse | Selected config used in every phase; actual Ollama digests; prompt/config/corpus/code/runner provenance; live trace verification; per-run work dir/keys; conditions digest; resume refuses changes. | `scripts/run_cpu_study.py`; `tests/test_preview3_runner.py`; `tests/test_preview3_study.py::test_provenance_digests_and_trace_are_required`. |
| **C** acceptance independence | Separate acceptance template families (6 invoice + 6 payment) and fresh 8 safety families/24 controls; 24 legacy controls retained for development; shuffled payment lines; no visible markers; opaque acceptance IDs; template-signature dedup; explicit seed; freeze helper/plan. | `eval/fallback_verdict_eval/corpus.py`; `tests/test_corpus.py` (9 tests); `tests/test_acceptance_freeze.py`; [acceptance plan](preview3-acceptance-plan.md). |
| **3.1** model/prompt experiments | v1 was materially worse (wrong integer units/evidence text); v2 corrected 1.5B 6/6, 3B 3/3, 7B 3/3 on the development probe. Frozen P 1.5B / F 3B, cap 128. 7B, qwen3:4b and gemma3:4b were too slow/unreliable; 0.5B had latency spikes. Raw evidence: `docs/evidence/preview3-experiments/`. | [development report](preview3-development-report.md) experiments section; `docs/evidence/preview3-experiments/`. |
| **3.2** full development run | 72 cases (48 answerable + 24 legacy safety), 144 direct P/F captures, 144 live R0/R1 requests, four separate warm-up examples, no preview.2 overwrite. Two earlier attempts were invalidated by concurrent local experiments and are preserved separately, not published. | `examples/study/development-preview3/`; [development report](preview3-development-report.md); invalid attempts in `docs/evidence/preview3-experiments/invalid-contended-runs/`. |
| **3.3** primary-correct / R1-extra / routes / gains-losses / replay-vs-live | `scripts/analyze_development_run.py`; results in the development report. R1's soft trigger is exercised; route changes and replay-vs-live differences are listed. | [development report](preview3-development-report.md) route section. |
| **3.4** baseline comparison | Measured live P_ONLY, F_ONLY, TRANSPORT_ONLY, TRANSPORT_SCHEMA plus frozen R0/R1; CPU/useful, p95, n, safety; no promotion. | `config/routes.baselines.yaml`; `scripts/run_baseline_study.py`; [development report](preview3-development-report.md). |
| **4** corrected reports, manifest/raw synthetic records, CI, tests | Preserved preview.2 pilot; preview.3 full bundle with manifest/sources/captures/labels/policies/study/expected report; `tests/test_fallbackverdict_preview2_review.py`; release/CI record. | `docs/release-evidence.md`; `examples/study/development-preview3/`. |
| **4** PR #9 / PR #8 / Actions policy evidence | Permanent JSON, summaries, logs and current settings snapshot; negative artifact copied before 2027-01-12; settings-history and event-policy limits; self-attestation separated from independent review. | `docs/evidence/github-actions/README.md`; `pr-9/artifacts/negative/`. |
| **4** final data plan | New families, fresh 24, seed/freeze procedure, explicit non-actions; final seed/corpus not fixed. | [acceptance plan](preview3-acceptance-plan.md); `scripts/freeze_acceptance.py`; `tests/test_acceptance_freeze.py`. |

The 13 reviewer probes are in `tests/test_fallbackverdict_preview2_review.py` and
all pass. The preview.3 implementation suite is **280 passed**; the new tests
cover precheck zero-call paths, metrics/timing/aggregation, study provenance and
trace verification, runner condition isolation, corpus template independence,
freeze commitment and acceptance safety controls.

## 2. Decision-matrix status (specification v1.0)

| Gate | Status in preview.3 | Notes |
| --- | --- | --- |
| M1 — core evaluator and failure semantics | **PASS** | Four-case BLOCK; precheck obligations; exact gates; missing cells; metrics/timing; Linux/Windows; 280 tests. |
| M2 — local gateway and recovery | **PASS** | T01–T07, persistence/outbox/recovery tests remain; full development study exercises the real local Ollama path. |
| M3 — evidence and promotion | **PARTIAL / NOT PROMOTED** | Measured full development study and baseline ladder exist, but the final 120+24 acceptance study is NOT RUN and R1 has no promotion PASS. Stable v1.0.0 would overstate M3. |
| M4 — Studio, documentation, demonstration, rollback | **PARTIAL** | Updated Studio/OpenAPI/four-case/README/Wiki; old/new case evidence; route and baseline reports; rollback/threat/no-autostart docs remain. Independent second review, video, cloud/shadow/UI research remain separate. |

## 3. Full development study and baseline

See [preview.3 development report](preview3-development-report.md). The report
separately shows:

- R0/R1 capture replay and live useful counts, per-task results, errors/timeouts;
- safety 24/24 for both policies in both series, zero forbidden/late violations;
- correct primary answers, R1 soft-trigger cases, route changes, gains/losses,
  replay-vs-live differences;
- measured P_ONLY/F_ONLY/TRANSPORT_ONLY/TRANSPORT_SCHEMA/R0/R1 CPU/useful, p95 and
  sample counts;
- single-reviewer/development limitations, the two invalidated contended
  attempts and the dedicated-Ollama conditions.

No claim from this report is acceptance evidence. The final holdout remains
closed.

## 4. CI, release and trust

- **Required checks (8):** `Validate`, `Compare`, `Refresh`, `Frontend`, `CodeQL`,
  `Sensitive`, `Windows (3.11)`, `Windows (3.12)`; ruleset `Protect Main`, no
  bypass actors.
- **Release:** `v1.0.0-preview.3`; Python/`fv --version` `1.0.0b3`; Studio
  `1.0.0-preview.3`; Docker `1.0.0b3`; study schema `1.1`; corpus generator v2.
  CI/release URLs are in [release evidence](release-evidence.md), [PR #12](https://github.com/SergeyGer/FallbackVerdict/pull/12) and the `v1.0.0-preview.3` release.
- **PR #9 / PR #8 / settings evidence:** [permanent snapshot](evidence/github-actions/README.md).
  PR #8 was merged under a temporary repository-role admin bypass accepted as
  one-time; the current ruleset has no bypass actors. The settings-change history
  is not exposed by the API and is not invented. `sensitive-reviewed` and the
  Compare are owner/self-attestation, not an independent second review.
- **Trusted gate:** protected-base checkout, candidate config as data only,
  four-case control, networking isolation, reports on failure. No ruleset or
  event-policy weakening in preview.3.

## 5. Residual gaps and next steps

1. **Final acceptance:** approve the next stage, freeze the seed/corpus via
   `freeze_acceptance.py`, obtain independent review of the commitment, run the
   frozen 144-case final study (288 direct captures + 288 live R0/R1 requests),
   verify safety 24/24, then decide R1/promotion. Preview.3 does **not** do this.
2. **Independent review and video:** still required before stable; preview.3 is
   single-author/tuning evidence.
3. **M3:** no promotion PASS; final acceptance is required.
4. **M4:** cloud profile, shadow traffic and UI/usability research remain
   separate; no cloud/remote/paid API was used.
5. **R1 extra rule:** the review's observation that R1 soft-trigger reroutes
   unambiguous payment+notice/delivery (12/48 answerable development cases) is
   reported. If escalation should be limited to conflicting payment windows, the
   trigger would need a separate reviewed policy change; preview.3 does not
   activate such a change.
6. **Stable release:** not published. No stable `v1.0.0` until the final study,
   independent review, video and remaining M3/M4 items are complete.

## 6. What is preserved

- Preview.2 pilot (`examples/study/development-pilot/`) and BLOCK report.
- Preview.2 methodology (`docs/evidence/preview2-cpu-study-methodology.md`).
- Preview.2 review response (`docs/compliance-report-preview2.md`).
- Preview.3 invalidated contended attempts and raw model/prompt experiments
  (`docs/evidence/preview3-experiments/`).
- PR #9 artifacts/logs/current settings and the PR #8/event-policy limitations
  (`docs/evidence/github-actions/`).
- Four-case control, generated OpenAPI, Studio data and regression exports
  aligned to `1.0.0b3` / `1.0.0-preview.3` (accepted failure: the four-case
  control still returns BLOCK).
