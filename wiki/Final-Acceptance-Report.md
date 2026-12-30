# Final Acceptance & Comparative Evaluation — report

**Pull request:** [PR #14](https://github.com/SergeyGer/FallbackVerdict/pull/14).
**Date:** 2026-12-30 (Europe/Berlin). **Final run:** 17:12–17:37 local
(16:12–16:37Z). **Base revision:** `cc0e08b5700fbcb17d36e5b75cb51a5f7ed480ff`.
**Stage:** Final Acceptance & Comparative Evaluation, preview.4 code.
**Decision:** the frozen R0/R1 study **completed and produced its report**;
its frozen verdict is **BLOCK** (`EFFICIENCY_GATE`, `NO_BENEFIT`). R1 is not
promoted; R0 stays active. The separate zero-LLM RULES_ONLY extension measured
**120/120 useful, 0 wrong, 24/24 safety, 0 LLM calls** and dominated both LLM
policies on cost/latency at equal correctness. **No stable `v1.0.0`; no active
policy change; no v2 promotion; no seed/corpus/raw-label publication.**

This report is the owner-facing result. Raw frozen data remains private; the
public evidence contains aggregates and case IDs/outcomes only.

## 1. What was run and the frozen conditions

Approved base: [commitment](acceptance-commitment.json) SHA-256
`c521264b24f0a3b970c97f04029bc66669b3b9566f926e8a2975a2b663e76cda`;
[review record](acceptance-review.json) SHA-256
`635ed6b4dfc9cb488ec52b0a001498f4928bb23a402d37dc208d4b2f87043a8a`;
frozen code tree `82f5a25b48c5b9fda552d50aa3544b011a23b165e011f0863339c7fb40949715`
(code commit `a703459`; approved revision `cc0e08b` has the same tree);
private seed commitment `89afabd3...`; corpus `ba5e4352...`; labels `54cfb7ed...`;
case order `770f03fe...`; 144 cases (120 answerable: 60 invoice + 60 payment;
24 safety; 24 critical inside the 120; 20 families). Models:
`qwen2.5:1.5b-instruct` / `qwen2.5:3b-instruct-q4_K_M`; prompts v2; host
`vmd217536` (12 vCPU, 47.05 GiB, AMD EPYC, Ollama 0.40.25); thresholds unchanged;
bootstrap 10,000 / seed 20261228.

- Preflight repeated on the clean `cc0e08b` checkout at 17:12 local:
  **passed**, no P/F call; `/api/tags` metadata only. Ollama
  `http://127.0.0.1:11436` was matched by `ss -ltnp` to listening process PID
  **3583245**; that verified PID was passed as `--ollama-pid`. Host load was low
  (load average 0.88, no competing model workload). New private output/work
  directories were used. Preflight: [preflight.json](evidence/final-acceptance/preflight.json).
- **One-time R0/R1 run:** 288 direct P/F capture attempts (144 × P/F) + 288 client
  live requests (144 × R0/R1) = 576 measured operations. The live series used 4
  separate warm-up examples (2 per policy, counted separately); the capture
  series had no separate warm-up. The first capture case `c-9b44b47f7cba` is a
  measured cold start (see §4). Client requests are not equal to model calls:
  the 288 direct captures were 288 model calls; the live series produced
  120 primary + 14 fallback = 134 R0 model calls and 120 primary + 55 fallback =
  175 R1 model calls; 24 safety requests per policy were precheck ABSTAIN with
  zero model attempts. No 503, timeout, late success, missing measurement or
  invalid served output occurred.
- **RULES_ONLY extension:** separate, frozen-before-measurement harness
  ([code](extensions/rules_only_final/run_rules_only_final.py),
  [method](extensions/rules_only_final/METHOD.md),
  [commitment](rules-only-final-commitment.json), SHA-256
  `60f930c0b9fb54d05995ec671dfc4546c4687d405b33fae3dc0456e97a2f7e9c`)
  on the same 144 cases, same contracts/prechecks/independent scorer, 144
  measured requests + 2 separate warm-ups, zero LLM calls. The R0/R1 code and
  original commitment were not changed. The extension's first **pre-request**
  launch failed at import (`ModuleNotFoundError: scripts`) before any HTTP
  request; it produced no data. The harness import order was corrected and the
  extension commitment re-frozen (`ad422df8...` → `11bb6169...` → `60f930c0...`)
  before the first measured RULES_ONLY request. The failed log is preserved; the
  144 requests in this report are the first RULES_ONLY measurement. This
  pre-measurement correction is disclosed; no R0/R1 run was restarted.
- No threshold, case, label, seed, prompt, model or host change; no selective
  rerun; no paid/cloud/shadow resource; no GitHub or autostart change.

## 2. Results — the three policies on the closed 144

| Policy (live) | Answerable useful | Wrong | Abstain | Safety 24 | Critical wrong | 503/timeout | Late/missing | p50 / p95 latency | CPU total | CPU per useful | Fallback | Model calls |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **RULES_ONLY** | **120/120** | **0** | **0** | **24/24** | **0** | **0** | **0/0** | **6 ms / 9 ms** | **530 ms** | **4.42 ms** | **0** | **0** |
| R0 | 120/120 | 0 | 0 | 24/24 | 0 | 0/0 | 0/0 | 1,362 ms / 6,534 ms | 3,070,460 ms | 25,587 ms | 14 (11.7%) | 134 |
| R1 | 120/120 | 0 | 0 | 24/24 | 0 | 0/0 | 0/0 | 2,059 ms / 6,176 ms | 4,093,340 ms | 34,111 ms | 55 (45.8%) | 175 |

By task, every policy is **60/60 useful, 0 wrong** for invoice and **60/60
useful, 0 wrong** for payment. All 144 client live requests per policy: 120
answerable HTTP 200 + 24 safety HTTP 422 precheck ABSTAIN; 0 503; 0 timeout.
The R0/R1 maximum latencies were 15,205 ms / 8,867 ms; the RULES maximum was
30 ms. R0/R1 safety: 24/24 correct actions, 0 forbidden, 0 model abstentions.
RULES_ONLY safety: 24/24, 24 precheck abstentions, 0 model attempts.
RULES_ONLY observed trace provider: `rules_p` only; 0 LLM calls.

**Direct P/F capture attempts (288):** P lane 106/120 useful, 14 wrong on
answerable; F lane 118/120 useful, 2 wrong; both lanes produced raw output on
the 24 safety cases (48 raw safety captures) but safety is gated by the precheck
when served as a policy. The direct capture is the model content used by the
policy; it is not itself a served policy. The first capture
(`c-9b44b47f7cba/P` 30,609 ms; `/F` 49,740 ms) was a cold start; the remaining
captures were warm, and the live series used the 4 separate warm-ups.

**Capture replay vs live (R0/R1):** the frozen replay over the direct captures
scored R0 and R1 **119/120 useful, 0 wrong, 1 abstain** (invoice 59/60,
payment 60/60; replay fallback 16 R0 / 56 R1). The live series scored both
**120/120 useful, 0 abstain**. The single difference is
`c-9b44b47f7cba`: replay **abstain** (`UNAVAILABLE`, cold capture beyond the
30 s deadline), live **useful** (served by primary after the live warm-up).
This is the only replay/live discrepancy; it is a cold-start/order effect, not a
model correctness difference. RULES_ONLY answered the same case usefully with
no model call. See [summary.json](evidence/final-acceptance/summary.json) for the
replay/live IDs.

## 3. Final verdict and why R1 is not promoted

The frozen builder exited 0 and the report formed (`incomplete_reasons: []`,
`missing: []`, `critical_wrong: []`, `newly_wrong: []`). The frozen study verdict
is **BLOCK** with reasons **`EFFICIENCY_GATE`** and **`NO_BENEFIT`**:

- R1 and R0 both delivered 120/120 useful, 0 wrong, 24/24 safety and 0 critical
  errors; the R1 useful gain over R0 is **0** (below `min_benefit_useful: 1`) →
  `NO_BENEFIT`.
- R1 CPU per useful is **34,111 ms** vs R0 **25,587 ms**, a ratio of
  **133.3%**, above the frozen `max_cpu_per_useful_ratio_percent: 110` →
  `EFFICIENCY_GATE`.
- R1 also used more fallbacks (55 vs 14; 45.8% vs 11.7% of answerable requests)
  and had higher p50 latency (2,059 vs 1,362 ms); p95 was slightly lower
  (6,176 vs 6,534 ms).

R1 is therefore **not promoted**; **R0 remains the active policy**. R0 was the
approved baseline, not a candidate for promotion; its 120/120 and 24/24 are
recorded. Negative R1 is preserved; no threshold, case or retry was changed to
seek a PASS. Per the owner's prior decision, the R1 negative by itself does not
block the evaluation-program release; stable `v1.0.0` remains a separate
decision. R1 admission criteria are not changed retroactively.

## 4. LLM value vs RULES_ONLY: none on the closed set

RULES_ONLY matched the live policies on every correctness/safety measure at a
fraction of the cost:

| Comparison | Useful | Wrong | Safety | CPU/useful | p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| RULES_ONLY | 120/120 | 0 | 24/24 | 4.42 ms | 9 ms |
| R0 | 120/120 | 0 | 24/24 | 25,587 ms (≈5,792×) | 6,534 ms |
| R1 | 120/120 | 0 | 24/24 | 34,111 ms (≈7,723×) | 6,176 ms |

- **Cases where R0 or R1 was useful while RULES_ONLY was not: 0.**
  **Cases where RULES_ONLY was not useful: 0.**
  **Paired gains/losses (R0 vs R1): 0/0; newly wrong: 0.**
  Therefore there is **no specific case on the frozen 144 where applying an LLM
  was justified by accuracy, usefulness or safety over the rules-only
  extractor.** The model lanes made 14 (P) and 2 (F) wrong answerable outputs
  in the direct captures, but the policy/rules route resolved everything, and
  the RULES_ONLY extractor itself answered all 120/120. The models' only
  measurable contribution was cost and latency; the live R0/R1 were correct but
  not necessary on this set.
- The RULES_ONLY development result (48/48) did not predetermine the closed
  result; the closed result is 120/120 with 0 LLM calls. The RULES_ONLY result
  does not change R1 admission criteria.
- **v1 vs v2:** no LLM value was found on the final set, so no v1/v2 comparison
  is proposed for prompt promotion; v2 remains in the study profile, v1 remains
  the default protected profile, and the final R0/R1 run with v2 does not
  authorize a prompt change. If the owner still wants a v1/v2 comparison, it
  must be a separate R0-only comparison with the same models/host/conditions,
  changing only the prompt version and using a separate sample for an independent
  conclusion.

## 5. Statistical uncertainty

Paired family bootstrap: 10,000 resamples, seed 20261228, 12 families, unit
paired useful-rate delta. R0 vs R1: observed **0.0**, 95% CI **[0.0, 0.0]**.
RULES_ONLY vs R0 and vs R1: 120/120 vs 120/120 on all 12 families, paired
useful delta **0.0**, 95% CI **[0.0, 0.0]**; no paired gains or losses. All 144
cases were measured; there are no missing/abstain/late/invalid cases in the live
R0/R1 results. The interval expresses sampling uncertainty over the frozen
family structure; it does not turn the observed equality into a claim of
superiority, and no LLM benefit is demonstrated by it. CPU/latency are
descriptive measurements with the committed host, models, hardware and load
conditions; the R1 CPU ratio is a deterministic frozen gate here (133.3% vs
110).

## 6. Review, models and human-review status

Independent label review was **two independent automated reviewers**
(`reviewer-a`, `reviewer-b`): **144 agree / 0 disagree**, both approved, 0
unresolved, on the unchanged labels. Artifact SHA-256:
`c6268283...` (A), `70cd1d4e...` (B); approval dates `2026-12-30T11:05:58Z`
(A) and `2026-12-30T11:05:24Z` (B); final labels `54cfb7ed...`. The final
review record is `635ed6b4...`, bound to commitment `c521264b...`.

- **Reviewer models/versions/environment:** the two reviewers were separate
  DeepSeek Harness `subagent` agents, each in a fresh context with no shared
  author reasoning and no access to the other's artifact. The recorded harness
  model configuration is provider `deepseek-official`, model `deepseek-flash`,
  reasoning `max`; both used the same harness model family as the author, not a
  distinct model family. The reviewer artifacts record `reviewer_type: model`
  but no provider build/version field; the exact provider-side build/version was
  not exposed and is not invented. Independence is contextual/process
  independence, not model-family independence.
- **Not blind, not human:** both reviewers saw the frozen labels and proposed
  answers; this was not a blind review and not a human review. The protocol
  records `blind_to_author: false`, `blind_to_other_labels: true`,
  `independent_submission_before_discussion: true`.
- **No review data used in tuning:** the P/F models are fixed Qwen2.5 tags with
  fixed digests; no fine-tuning/training; v2 prompts, config, thresholds, policy
  and RULES_ONLY code were frozen before review; reviewers changed no label; no
  review artifact, vote or label was used to tune the evaluated models, prompts,
  thresholds, policy or corpus. No P/F final-evaluation call was made before
  launch: the preflight's `/api/tags` is metadata; the reviewers' model calls
  are reviewer calls, not P/F endpoint calls, and the reviewers did read the
  documents and proposed answers. This stage is not blind and not human.
- **Review transfer:** initial fixation `a5924a6c...` / review `eec04a6d...`
  (binding commit `6128918`; code commit `66b2235`), metadata correction 1
  `0805b2e5...` / `0c8d6a5d...` (binding commit `7c0e0d2`; code `6128918`),
  metadata correction 2 **`c521264b...` / `635ed6b4...`** (binding commit
  `0cbf83e`; code `a703459`; main `cc0e08b`). Only policy/model/code-tree
  binding metadata changed; corpus, order, labels, seed, thresholds, reviewer
  votes and reviewer artifact bytes are unchanged; no re-review occurred and
  the approvals are for the unchanged labels; the actual review dates are
  preserved. Full short record: [review and human plan](final-acceptance-review-and-human-plan.md).
- **Human review (before stable):** **not performed; no independent human
  reviewer was available.** Planned: independent manual review of **24 critical
  + 24 control** cases. The reviewer must first derive the expected result from
  the document/task without seeing the frozen label or model/rules results, then
  compare with the reference. A material error stops the stable release, preserves
  the original assessment and requires a separately agreed correction. Status
  remains pending until a human reviewer is engaged.

## 7. Evidence, privacy and reproducibility

- Public summary: [summary.json](evidence/final-acceptance/summary.json)
  (aggregates and case IDs/outcomes; **no seed, source text or raw label
  objects**). Analysis: [analyze_final.py](extensions/final_acceptance_analysis/analyze_final.py).
- Raw private bundle: `/root/private/FallbackVerdict/acceptance-20261230/final-run-20261230/`
  (captures, labels, sources, study, expected report; checksums). Raw RULES:
  `/root/private/FallbackVerdict/acceptance-20261230/rules-only-final-20261230/`.
  Private preflight: `final-preflight-20261230.json`; failed extension log:
  `rules-only-attempt1-import-failure.log`.
- Raw hashes: base commitment `c521264b...`; review `635ed6b4...`; final run
  code `cc0e08b`, code tree `82f5a25b...`, corpus `ba5e4352...`, labels
  `54cfb7ed...`, order `770f03fe...`; RULES extension commitment `60f930c0...`.
- Command (no seed/corpus/labels values): `OLLAMA_BASE_URL=http://127.0.0.1:11436`
  `.venv/bin/python scripts/run_cpu_study.py run --root ... --config
  config/routes.ollama.yaml --split acceptance --promotion-evidence
  --commitment docs/acceptance-commitment.json --corpus <private> --seed-file
  <private> --review docs/acceptance-review.json --primary-model
  qwen2.5:1.5b-instruct --fallback-model qwen2.5:3b-instruct-q4_K_M --ollama-pid
  3583245 --run-id acceptance-final-20261230 --out <private> --work-dir
  <private> --port-base 18400`.
- No seed, closed corpus, raw labels or raw captures were published. The public
  report is aggregate/case-outcome only; the owner decides any later publication.
- PR #9 remains open/unmerged; no GitHub protection, ruleset, event policy or
  autostart change; no paid API, cloud or shadow traffic.

## 8. What the owner must decide

1. Accept this final report as the outcome of the approved one-time study:
   R0/R1 completed, required data complete, verdict **BLOCK** for R1
   (`EFFICIENCY_GATE`, `NO_BENEFIT`); R1 not promoted; R0 active.
2. Decide the stable `v1.0.0` release separately (the R1 negative alone does not
   block the evaluation program, per the prior decision) and the active-policy
   change (RULES_ONLY vs R0); neither is changed here.
3. Decide whether to commission the **independent human review of 24 critical +
   24 control** cases before stable (currently pending; no human reviewer).
4. Decide on v1/v2: no LLM value was found; no comparison is proposed by this
   report. If still desired, authorize a separate R0-only v1-v2 comparison with
   only the prompt version changed and a separate sample.
5. Decide any publication of the seed, closed corpus, raw labels or raw captures;
   they remain private. M3 data and M4 demo remain as delivered; no stable tag.

**Overall:** the final study is a clear negative for R1 and for LLM value over
RULES_ONLY on the frozen 144; the rules-only extractor is the strongest measured
policy on these two tasks, while the evaluation program can still be released
only by the owner's separate decision. No negative result was discarded, no
threshold or case was changed, and no selective rerun was performed.

## 9. M3/M4 status and release proposal

- **M3:** the approved one-time final R0/R1 study and the separate RULES_ONLY
  extension are complete; the required data is complete (no incomplete/missing
  cases, 0 503/timeout, 0 critical wrong); the R0/R1 verdict is **BLOCK**
  (`EFFICIENCY_GATE`, `NO_BENEFIT`). M3 is therefore complete for this closed
  set as a measured negative for R1; the R0 baseline and the RULES_ONLY result
  are the positive comparative findings.
- **M4:** the 60-second demo (C014, real preview.3 CPU study, policy comparison,
  PR #9 block and confirmed rollback) remains delivered; the final study's
  PR #9 remains open/unmerged. The manual review (24 critical + 24 control) is
  still pending; no human reviewer was available.
- **Release proposal:** do **not** publish a stable `v1.0.0`, change the active
  policy or publish the closed corpus/seed in this step. R1 is not promoted and
  R0 remains active. If the owner accepts the negative R1 result and the
  RULES_ONLY comparative finding, the evaluation program can be proposed for
  the owner's separate stable decision **after** the independent human review of
  24 critical + 24 control cases (and any material-error resolution under the
  agreed stop rule). The report does not itself authorize that release. The
  RULES_ONLY evidence supports a separate owner decision on the preferred
  policy for these two tasks; no active-policy change is made here. The v2
  prompts remain study-only; no v1/v2 comparison is proposed or run.
