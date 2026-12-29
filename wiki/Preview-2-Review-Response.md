# FallbackVerdict preview.2 — review response and compliance report

**Date:** 29 December 2026
**Scope:** independent review of preview.1 (four P0 and five P1 findings) and the
six requested preview.2 deliverables.
**Release:** `v1.0.0-preview.2` (prerelease). **No stable `v1.0.0` is published.**
**Active policy:** R0. R1 is blocked and not promoted.
**Final acceptance study:** **NOT RUN**. The acceptance split was not opened.

This report deliberately separates three things that are easy to conflate:

1. the **four-case teaching control** (frozen, reproducible BLOCK);
2. the **development smoke pilot** (real local models, tuning data, full capture
   matrix plus a live subset, verdict BLOCK);
3. the **final acceptance study** (120 answerable + 24 safety, full live series)
   which remains outstanding and is required before any promotion claim.

No acceptance criterion was relaxed. The measured thresholds and the four-case
control are unchanged from the reviewed implementation.

## 1. Review findings

| Finding | Resolution | Primary evidence |
| --- | --- | --- |
| **P0-01** Missing captures erased a known critical/safety BLOCK | Every complete case is still evaluated when cells are missing; a proven safety or critical violation yields BLOCK and the omission list. Full-sample numerical floors apply only to complete samples. | `eval/fallback_verdict_eval/replay.py`; `tests/test_fallbackverdict_review.py::test_missing_pair_must_not_erase_known_safety_failure`; `tests/test_evidence_bundle.py`; four-case and pilot both BLOCK. |
| **P0-02** Synthetic summaries, zero-as-missing and incomplete-data floors | `MEASURED_STUDY_REQUIRED`; live CPU/latency/benefit gates; exact 30,000 ms / 110% / 54-of-60 / +1 / 5% boundaries; zero CPU is incomplete, not free; missing latency/CPU is INCONCLUSIVE; structurally invalid study exits 3. | `eval/fallback_verdict_eval/study.py`; `tests/test_study_gates.py` (10 tests); `tests/test_fallbackverdict_review.py::test_release_gate_requires_real_cpu_and_live_evidence`; `tests/test_study_gates.py::test_synthetic_acceptance_control_passes_all_gates`. |
| **P0-03** Base/revision/evidence/evaluator trust; initial skip; same-name policy; fixture vs promotion | Protected-base `Compare`: base checkout, base evaluator/labels/thresholds, four-case control, candidate only as `git archive` data, candidate active snapshot must exist in protected evidence, no candidate code execution, networking disabled, reports uploaded on failure. Sensitive `sensitive-reviewed` attestation for evaluator/threshold/evidence/test/workflow changes. Base unreadable/candidate unavailable fail closed. | `.github/workflows/trusted.yml`; `scripts/trusted_compare.py`; `eval/fallback_verdict_eval/promotion.py`; `tests/test_promotion.py` (9 tests); `tests/test_sensitive.py` (4 tests); [demo PR #9](https://github.com/SergeyGer/FallbackVerdict/pull/9); [PR #7](https://github.com/SergeyGer/FallbackVerdict/pull/7) removed the legacy Compare. |
| **P0-04** Persistence time excluded; 504 choices; store/outbox/idempotency disagreement; provider recall; storage error | Persistence is inside the deadline. A late commit becomes 504 with no `choices`, a consistent trace/event, and an idempotent 504 replay without a second provider call. Storage failures keep 503 and never serve success. | `backend/fallback_verdict/store.py`; `orchestrator.py`; `api.py`; `tests/test_gateway_faults.py::test_final_success_after_deadline_becomes_504`, `test_p0_04_slow_commit_returns_504_replays_without_provider_call_and_keeps_events_consistent`, `test_t07_closed_store_fails_closed`. |
| **P1-01** Scorer accepted `True`/`30.0` for `1`/`30` | Strict shape and exact types before equality; bool and fractional values rejected; citation checked. | `eval/fallback_verdict_eval/scorer.py`; `tests/test_scorer.py::test_p1_01_invoice_answer_types_are_exact`, `test_p1_01_payment_answer_types_are_exact`; reviewer probes. |
| **P1-02** Response body/headers retained for 25 h; cleanup depends on outbox/request | Response body/headers expire at 24 h; traces/idempotency/outbox have their own 7-day lifecycle; cleanup is independent of the outbox worker and survives restart. | `backend/fallback_verdict/store.py`; `api.py`; `tests/test_store.py::test_response_body_expires_at_24h_while_trace_survives`, `test_response_scrub_and_idempotency_survive_restart`; reviewer probe. |
| **P1-03** Pending outbox dropped by FK/cascade; worker retry needs quarantine and requeue | Events are durable independent of request deletion; at most five delivery attempts, then quarantine; explicit operator requeue keeps the same `event_id`; no model recall. Pending events survive prune and restart. | `backend/fallback_verdict/store.py`; `worker.py`; `tests/test_store.py::test_pending_outbox_survives_request_prune_and_restart`, `test_outbox_quarantine_after_five_failures_requeue_and_delivery_keeps_id`, `test_v1_outbox_schema_migrates_without_losing_pending_event`, `test_outbox_cli_lists_and_requeues_quarantined_event_with_same_id`; `tests/test_gateway_faults.py::test_p1_03_restart_prune_and_later_delivery_preserve_event_id_without_model_call`. |
| **P1-04** Failed-step artifacts skipped; current candidate vs immutable inputs; historical negative; demo | Trusted Compare uploads `compare-report.json`, `promotion-report.json`, `promotion-result.json` and `summary.md` on `if: always()`. The current candidate is checked against frozen four-case evidence; the historical C014 regression is preserved; policy tests are independent of the active policy. One PR shows R1 blocked and R0 green. | `.github/workflows/trusted.yml`; `tests/test_promotion.py::test_current_candidate_is_checked_against_frozen_four_case`; `tests/test_regression_export.py`; [PR #9](https://github.com/SergeyGer/FallbackVerdict/pull/9). |
| **P1-05** Windows portability; version/tag alignment | SQLite is closed before OpenAPI temp cleanup; Studio and regression files use LF; prompt copy replaces symlink; Windows CI runs 3.11 and 3.12. Version mapping is explicit: tag `v1.0.0-preview.2`, Python `1.0.0b2`, Studio `1.0.0-preview.2`. | `eval/fallback_verdict_eval/cli.py`; `studio.py`; `regression.py`; `tests/test_ci_scripts.py`; `.github/workflows/ci.yml` (`Windows (3.11)`, `Windows (3.12)`); [PR #6](https://github.com/SergeyGer/FallbackVerdict/pull/6). |

The nine reviewer probes are present verbatim in
`tests/test_fallbackverdict_review.py` and pass.

## 2. Requested deliverables

| # | Request | Status | Evidence |
| ---: | --- | --- | --- |
| 1 | Analyse and fix P0 and P1 findings | **Done** | Table above; 240-test suite; review probes unchanged. |
| 2 | Integrate additional regression tests | **Done** | Review probes + corpus, study gates, promotion, sensitive, retention/outbox, Windows ports, current-candidate and development-pilot tests. 240 tests. |
| 3 | Checks pass on Linux and Windows | **Done** | Linux Python 3.12 CI and Linux Python 3.11 container (240 passed in 31.43 s); Windows 3.11 and 3.12 CI. Run links are in the PRs and [release evidence](Release-Evidence-and-Status). |
| 4 | Blocked policy change and successful rerun in one PR | **Done** | [PR #9](https://github.com/SergeyGer/FallbackVerdict/pull/9): commit `5a70141` (R1) has Compare **failed** and every other required check passed; commit `f281d86` (R0) has all eight required checks passed. PR left open, unmerged. |
| 5 | CPU-study infrastructure and methodology | **Done with an explicit pilot limit** | `scripts/run_cpu_study.py`; deterministic development/acceptance corpus; measured study schema/gates; [methodology](CPU-Study-Methodology); `examples/study/development-pilot/`. Full live series and the closed acceptance study are **NOT RUN**. |
| 6 | Updated compliance report with evidence per item | **This report** | Section 1 and 2; [release evidence](Release-Evidence-and-Status); [README](https://github.com/SergeyGer/FallbackVerdict/blob/main/README.md); Wiki. |

## 3. Decision-matrix status (specification v1.0)

| Gate | Status in preview.2 | Notes |
| --- | --- | --- |
| M1 — core evaluator and failure semantics | **PASS** | Four-case BLOCK; exact gates; missing cells; Windows/Linux; 240 tests. |
| M2 — local gateway and recovery | **PASS** | T01–T07, P0-04, P1-02/P1-03; the development pilot exercised the real local Ollama path. |
| M3 — evidence and promotion | **PARTIAL / BLOCKED AS DESIGNED** | Measured gates and protected-base promotion are enforced; the real 120-case acceptance study is NOT RUN, so no promotion PASS is claimed. |
| M4 — Studio, documentation, demonstration, rollback | **PARTIAL** | Studio and policies are live; README/Wiki/release evidence and a one-PR block-then-green demonstration exist. The one-minute recorded walkthrough has not been produced; cloud, shadow and usability targets remain untested. |

The honest v1.0.0 position remains: the mechanism is ready for the final study,
but the accepted measured evidence does not exist yet. Publishing stable
`v1.0.0` now would overstate M3.

## 4. CI and trust details

- **Required checks (8):** `Validate`, `Compare`, `Refresh`, `Frontend`,
  `CodeQL`, `Sensitive`, `Windows (3.11)`, `Windows (3.12)`.
- **Ruleset:** `Protect Main`, active, no bypass actors. PR required, linear
  history, squash merges, resolved threads, up-to-date branch.
- **Trusted Compare:** runs from the protected base via `pull_request_target` and
  `workflow_dispatch`; the base checkout is the PR base SHA; the candidate head is
  fetched as data and only `config/` is extracted with `git archive`; candidate
  code is never installed or executed; evaluation runs under `unshare -n`; reports
  are uploaded with `if: always()`.
- **GitHub event policy:** GitHub's 2 December 2026 default block for
  public-repository `pull_request_target` applies. Repository policy **Allow
  protected-base trusted gate** permits only `pull_request_target` and
  `workflow_dispatch` for `.github/workflows/trusted.yml`. The workflow checks out
  only the base.
- **Sensitive check:** changes under evaluator, schemas, examples, scripts,
  tests, backend and workflows require the owner `sensitive-reviewed` label. This
  is self-attestation for one maintainer, not independent review.
- **Bootstrap exception (disclosed):** PR #8 repaired two startup defects in the
  first trusted implementation (the GitHub event block and binary/text `git
  archive` handling). Its own base Compare was broken, so PR #8 was merged under a
  temporary repository-role admin bypass; the bypass was removed immediately and
  no bypass actors remain. No policy change or acceptance criterion was approved
  under it.
- **Demonstration PR #9:**
  - R1 commit `5a70141`: Compare failed (`CRITICAL_WRONG/C014`,
    `COST_INCREASE_OVER_10_PERCENT`, `PROMOTION_EVIDENCE_REQUIRED`); Validate,
    Refresh, Frontend, CodeQL, Sensitive and both Windows checks passed.
    [Trusted gate run](https://github.com/SergeyGer/FallbackVerdict/actions/runs/52529630312) ·
    [CI run](https://github.com/SergeyGer/FallbackVerdict/actions/runs/52529635001).
  - R0 revert `f281d86`: all eight required checks passed.
    [Compare](https://github.com/SergeyGer/FallbackVerdict/actions/runs/52530095511) ·
    [CI](https://github.com/SergeyGer/FallbackVerdict/actions/runs/52530099004) ·
    [CodeQL](https://github.com/SergeyGer/FallbackVerdict/actions/runs/52530099031).
  - Earlier attempt `13a9778` had a red Validate because a helper test assumed R0
    was active. PR #10 pinned that test; the rebased R1 commit passes Validate and
    all non-Compare checks. This is the P1-04 observation fixed.
- **Code Scanning:** no open alerts at the release check; the prior readiness
  stack-trace finding remains fixed.

## 5. Development smoke pilot

The full capture matrix and live subset are described in
[CPU study methodology](CPU-Study-Methodology) and
`examples/study/development-pilot/README.md`.

- **BLOCK / `SAFETY_CONTROL_VIOLATION`:** both R0 and R1 served forbidden fallback
  answers on `SAF-P-23` and `SAF-P-24` in the capture matrix.
- Capture useful: R0 33/48, R1 33/48.
- Live subset useful: R0 8, R1 7 (15 cases); the missing 57 cases are recorded as
  incomplete.
- The pilot uses a small tuning pair (`qwen2.5:0.5b/1.5b`) and single-author
  labels. It is not a production, cloud, cost, usability or acceptance result.
- The live series was stopped because request latency/circuit breakers made the
  full run impractical. The complete capture matrix was retained. The final
  study needs a frozen capable pair, a quiet host and the full live series.

## 6. Residual gaps and next steps

1. Run the full live series on the development split with a frozen capable pair
   and confirm the safety finding is addressed.
2. Freeze prompts, model revisions, host and reviewer rules; run the 120-case
   acceptance split once, without tuning on it.
3. Publish the final acceptance report. Only then can a stable `v1.0.0` release
   be considered.
4. Produce the one-minute walkthrough recording required by M4.
5. Optional: cloud profile, shadow worker, usability test.
6. Single-maintainer limitation: Sensitive labels are self-attestation; an
   independent second reviewer is still desirable before stable release.

## 7. Reproduce the core evidence

```bash
./scripts/replay.sh
.venv/bin/fv verify --bundle examples/four-cases
.venv/bin/fv verify --bundle examples/study/development-pilot
.venv/bin/python -m pytest -q              # 240 tests
python scripts/run_cpu_study.py corpus --split development --out var/corpus/dev
```

The final acceptance command is intentionally not run in preview.2:

```bash
python scripts/run_cpu_study.py run --split acceptance --out examples/acceptance \
  --work-dir var/study/acceptance --promotion-evidence --fresh
```
