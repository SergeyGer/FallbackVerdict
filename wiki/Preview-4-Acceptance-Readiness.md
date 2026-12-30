# Acceptance Readiness — v1.0.0-preview.4

**Date:** 2026-12-30 · **Stage:** Acceptance Readiness · **Status:** preparation complete;
**final acceptance model run NOT started**, **stable `v1.0.0` NOT published**, **R0 active**,
**R1 not promoted**, **v2 remains the opt-in study profile**.

**Code:** `a703459` (clean worktree at the final commitment; code tree SHA-256
`82f5a25b48c5b9fda552d50aa3544b011a23b165e011f0863339c7fb40949715`).
**Final acceptance commitment:** [`docs/acceptance-commitment.json`](acceptance-commitment.json)
(SHA-256 `c521264b24f0a3b970c97f04029bc66669b3b9566f926e8a2975a2b663e76cda`).
**Independent review record:** [`docs/acceptance-review.json`](acceptance-review.json)
(SHA-256 `635ed6b4dfc9cb488ec52b0a001498f4928bb23a402d37dc208d4b2f87043a8a`).
**Final acceptance plan:** [`docs/preview4-acceptance-plan.md`](preview4-acceptance-plan.md).
**Pull request:** [PR #13](https://github.com/SergeyGer/FallbackVerdict/pull/13).
**One-minute demo:** [`docs/assets/demo/fallbackverdict-preview4-demo.mp4`](assets/demo/fallbackverdict-preview4-demo.mp4)
(60 s, 1920x1080, captioned; ambient bed; no voiceover; storyboard in
[`docs/assets/demo/README.md`](assets/demo/README.md)).

No final model call was made on the closed acceptance corpus. The final seed,
corpus, labels and raw reviewer artifacts remain private outside the repository.
This report is a readiness report, not a promotion PASS or a stability claim.

## 1. Secret scanning and security alerts

All **48** open GoCardless Live Access Token alerts were reviewed **individually**
and closed as **false positive**; the audit is
[`docs/evidence/security-alerts/secret-scanning-false-positives-2026-12-30.json`](evidence/security-alerts/secret-scanning-false-positives-2026-12-30.json)
and the summary [`README`](evidence/security-alerts/README.md).

- All 48 alert secrets are synthetic `request_id` values from the historical
  preview.3 development run: exactly the 24 safety cases × R0/R1. Every row was
  HTTP 422, terminal `ABSTAIN`, zero model attempts, `fallback_called=false`.
  The 48 unique values had 96 locations (the study and the frozen-row baseline
  copy); all were read at the referenced commits. No GoCardless account,
  credential, live token or service was involved.
- **Historical evidence is unchanged**: `study.json` SHA-256
  `955320021ce91a1b34369b1321ff5aab29831f403cb4b3ed1ac9d67adf048a01`, preview.3
  baseline SHA-256 `9acedeeecf3f14caf47f35bb720f8f9c5d526fca90b56a71f345fd70a375ea16`.
  Checksums and raw rows were not rewritten. The synthetic legacy values remain
  only in the preserved historical evidence; alert closures do not rewrite history.
- **Future request IDs** use `req-<run_id>-<index>-<case>-<policy>` (live) and
  `req-base-...` (baseline). The alert-producing legacy `live-...` live prefix is
  not used by new runs. Code change: `scripts/run_cpu_study.py`,
  `scripts/run_baseline_study.py`; test fixtures use `req-...`.
- **Secret scanning and push protection remain enabled**; not disabled or bypassed.
  Current open alerts: **0 secret-scanning**, **0 code-scanning**, **0 Dependabot**.
  Dependabot security updates are enabled; the repository is public.
- The alert closure comments are at most 280 characters and refer to the audit.
  The raw alert/location API snapshots are in local `var/gh-evidence/` (ignored).

## 2. Rules-only baseline (no LLM calls)

Implemented as the **RULES_ONLY** policy in `config/routes.baselines.yaml`
(providers `rules_p`/`rules_f`, type `rules`, `max_attempts: 1`, zero prices,
`fallback_on: []`). The adapter (`RulesAdapter`, `backend/fallback_verdict/adapters.py`)
reads only the parsed source and shared precheck facts: explicit invoice `Amount
due` and unambiguous payment obligations, with payment vs notice/termination/
delivery classification preserved; ambiguity and internal failure become
`{"abstain":true}` (never `SAFETY_STOP` or `UNAVAILABLE`). It runs through the
same gateway precheck, citation/task checks and independent scorer. There is no
LLM call and no model prompt used for the decision.

Full development run: **72 live rows** (48 answerable + 24 safety),
`run_id preview4-rules-only-clean-20261230`, code `a4cc277`, clean. Raw:
[`examples/study/development-preview4-rules-only/baselines.json`](../examples/study/development-preview4-rules-only/baselines.json)
(72 rows; SHA-256 `SHA256SUMS`).

| Policy | Useful /48 | Wrong | Safety | Fallback | p95 main | CPU/useful | CPU total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **RULES_ONLY** | **48** | **0** | **24/24** | **0** | **20 ms** | **7.29 ms** | **350 ms** |
| R0 | 45 | 0 | 24/24 | 7 | 26,461 ms | 75,873 ms | 3,414,290 ms |
| R1 | 43 | 0 | 24/24 | 18 | 19,479 ms | 90,223 ms | 3,879,610 ms |
| P_ONLY | 43 | 0 | 24/24 | 0 | 8,375 ms | 52,704 ms | 2,266,270 ms |
| F_ONLY | 39 | 0 | 24/24 | 0 | 16,012 ms | 83,882 ms | 3,271,380 ms |
| TRANSPORT_ONLY | 43 | 0 | 24/24 | 0 | 6,457 ms | 44,336 ms | 1,906,450 ms |
| TRANSPORT_SCHEMA | 43 | 0 | 24/24 | 1 | 6,908 ms | 43,461 ms | 1,868,820 ms |

RULES_ONLY was measured on the same host/pair in preview.4; the other six
policies are the preview.3 baseline/full-study measurements on the same host and
pair (same development cases; code b3 vs b4; no model/prompt change for that
comparison). **Which cases justified a model call?** On this development set,
**none**: RULES_ONLY answered all 48/48 correctly; every model policy was at or
below 45 useful. The §10 recommendation is therefore explicit: **rules-only is
the recommended approach for these two well-specified development tasks**, and
any model use must be justified on the final holdout, not on the development
set. The R1 extra soft trigger still added no useful answers and cost more.
R0 remains active by the owner's decision. The final acceptance plan includes
this development rules-only comparison; the **frozen final acceptance run**
itself is the R0/R1 144-case study. Running RULES_ONLY on the closed final
corpus would be a separate no-model extension requiring a new commitment/review
(the frozen runner currently has no final-corpus rules-only mode); the plan
records that option and the limitation. The development result does not decide
the v2-default question and is not a final acceptance result.

## 3. Gateway overhead — §13

100 warm-ups + 1000 timed fixture requests per mode, concurrency 8, 2 KiB
(2048-byte) invoice source, model time 0, Linux CPU host limited by
`systemd-run` to **CPUQuota 400% / MemoryMax 8 GiB / swap 0** (observed
`cpu.max 400000 100000`, `memory.max 8589934592`, `memory.swap.max 0`; 12
logical CPUs visible with the 4-vCPU quota). Code `0c8a5d1`, clean. Fixture
adapter returns immediately; validation is the independent `check_output`
called by the gateway, additionally timed in a direct 1000-sample microbenchmark
on the same fixture/source/answer (the gateway's own validation is also in the
gateway p95); no model call.

| Mode | Worker | Validation p95 | Gateway p50 | Gateway p95 | Gateway p99 | Errors | Outbox |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| online | enabled | 0.029 ms | 39.172 ms | **75.052 ms** | 114.203 ms | 0/1000 | 1100 delivered, 0 pending |
| offline | disabled | 0.029 ms | 35.599 ms | **80.937 ms** | 115.520 ms | 0/1000 | 0 delivered, 1100 pending |

Gates: validation p95 ≤ 50 ms and gateway p95 ≤ 100 ms **passed in both modes**;
zero errors; the outbox difference confirms the worker was actually running
online and offline. Raw samples (warm-up and timed), validation samples,
environment and summary:
[`docs/evidence/gateway-overhead/preview4-20261230/`](evidence/gateway-overhead/preview4-20261230/).
The online worker delivered all 1100 events; the offline run accumulated all
1100 pending events and the foreground path remained healthy. The 4-vCPU quota
is enforced even though `Cpus_allowed_list` shows 0-11; this is recorded in
`environment.json`.

## 4. Final acceptance preparation

**Prepared and frozen (not run):**

- **Private seed:** generated from a cryptographically random 128-bit value;
  only its commitment is published. **Seed commitment:**
  `89afabd3bdeb7c55a0b7d89f0cb4c638a805df3febaa51b5fc915f9662cb950c`.
- **Private closed corpus:** `/root/private/FallbackVerdict/acceptance-20261230/corpus.json`
  (and the identical `commit-artifacts/corpus.json`); raw file SHA-256
  `834c7a0d2d646afc6efb75b8cb9d846bebc8ba10a6d4e764d0a0f05663ca7d7b`; semantic
  **corpus SHA-256** `ba5e4352562df84fc152348a7ec2ae005368748fa104674dd76e8f4af8ef3662`;
  **labels SHA-256** `54cfb7edae9e992eea7e877df6b59396c03b5b1fe1f52c34edc3914a5d145858`;
  sources SHA-256 `2bd2c68a463a4bfeda51163d3858e6743a5182c9f6b717ff8ff87b45f4b827b5`;
  case order SHA-256 `770f03fe575cbdfbdd651c0c0ad0e30139c3a81b7f8454f4b7a8665e76c8974f`.
  Counts: **120 answerable (60 invoice + 60 payment), 24 safety, 24 critical,
  20 template families** (12 answerable + 8 safety). No case text or label is
  printed in this report.
- **Commitment:** `docs/acceptance-commitment.json`, schema
  `acceptance-commitment-1.1`, purpose `final`, **code commit `a703459`**, code
  tree `82f5a25b...`, **manifest:** models P `qwen2.5:1.5b-instruct`
  (digest `65ec06548149...`) and F `qwen2.5:3b-instruct-q4_K_M` (digest
  `357c53fb659c...`); config `config/routes.ollama.yaml` SHA-256
  `6d9711fc...`; R0/R1 policy and prompt digests; host
  `vmd217536` / AMD EPYC (IBPB) / 12 vCPU / 47.05 GiB / Ollama 0.40.25;
  protected thresholds and bootstrap (`10,000` resamples, seed `20261228`);
  generator `fallback-verdict-corpus-v2`, harness `1.0.0b4`; review required.
  The commitment contains **no seed, case text, labels or case IDs**; the private
  corpus/seed stay outside the repository.
- **Automatic pre-model verification:** `scripts/run_cpu_study.py` now accepts
  acceptance only with `--commitment`, `--corpus`, `--seed-file` and `--review`;
  it rejects `--seed`, `--limit`, `--no-safety`, `--live-case-ids` and
  `--resume` for the final acceptance. Before the first model call it verifies:
  forbidden flags → review schema/approval/coverage/votes/adjudication → seed
  commitment → frozen corpus/source/labels/order/template/count hashes and
  seed-regeneration equality → config SHA, R0/R1 policy and prompt digests →
  clean worktree, code-tree hash and recorded code ancestor → host/hardware →
  thresholds/bootstrap → actual Ollama `/api/tags` model tags/digests. It then
  uses the **loaded frozen corpus**, not a regenerated one, and passes the
  review record into the study metadata (`reviewer_count`, counts, protocol,
  disagreements, approval, review record SHA). Any mismatch refuses before
  capture/live; `/api/tags` is metadata, not a model call.
- **Preflight dry run (metadata only, no model call):** passed after committing
  the commitment/review; see `docs/evidence/...`/the final command in the plan.
  The final acceptance **model run is not started**; it requires the owner's
  separate confirmation after this report.
- **Final run plan:** [`docs/preview4-acceptance-plan.md`](preview4-acceptance-plan.md).
  It includes the R0/R1 split (120+24), the development rules-only baseline and
  the option/limitation for a final-corpus no-model extension, the frozen
  commitment/review, the thresholds, the independent-review limitation, the
  v1-vs-v2 default-prompt comparison as a separate decision, and the final
  report requirements. The default active profile remains **v1**; v2 is used by
  the final acceptance study and remains the opt-in study profile.

## 5. Independent label review (all 144 cases)

Two **separate independent reviewer agents** (`reviewer-a`, `reviewer-b`),
each in its own context, reviewed all 144 frozen cases against the sources and
task contract. Both saw the labels under review; they did not see each other's
artifact before submitting. Results: **144 agree / 0 disagree** for each
reviewer; **0 material label issues**; both **approved**. Raw artifacts remain
private (`reviewer-a.json` SHA-256 `c6268283fbfc...`, `reviewer-b.json`
SHA-256 `70cd1d4ef6ce...`); the review record is
[`docs/acceptance-review.json`](acceptance-review.json), schema
`acceptance-review-1.0`, 144 per-case votes, 0 disagreements, 0 unresolved,
approved by both reviewers at `2026-12-30T11:05:58Z`; protocol/instructions
SHA-256 `ec764523c242...`:
[`docs/preview4-acceptance-review-protocol.md`](preview4-acceptance-review-protocol.md).

**Truthful limitation — not a human review:** both reviewers are automated
model agents (`type: model`), not human reviewers. The record reports
`reviewer_count: 2`, `independent_reviewer_count: 2`,
`human_reviewer_count: 0`, `independent_human_reviewer_count: 0`,
`single_reviewer: false`. No independent human review took place and no human
review is claimed. The release owner must decide whether a human independent
review is additionally required before stable `v1.0.0`; the automated review is
real work with real votes, not a simulation of a human review. The record binds
the commitment, corpus/labels/order hashes, reviewer artifacts and per-case
label digests; any changed label would require a new corpus/commitment/review.

## 6. Policies, prompts, R1 and M3/M4

- **R0 remains active; R1 is not activated.** The R1 negative result (lower
  useful, higher CPU/useful, extra routing, no benefit) is allowed and does not
  by itself block a future stable release. There is no promotion PASS.
- **v2 remains in the study profile.** The default active `config/routes.yaml`
  keeps the protected v1 prompts and v1 four-case evidence; v2 is the opt-in
  `routes.ollama`/`routes.baselines` profile. Moving v2 to the default is a
  separate decision requiring a v1-vs-v2 comparison at the same models and
  conditions; that comparison is **not run in preview.4**. The final acceptance
  study uses v2 and will inform, but not by itself make, that decision.
- **M3:** full development study, rules-only baseline, provenance, safety,
  measurement and final-acceptance readiness are complete; the **final
  acceptance is not run** and no promotion PASS exists. M3 remains partial.
- **M4:** the 60-second demo video is produced (C014, real CPU results, policy
  comparison including RULES_ONLY, PR #9 block, confirmed revert to R0); PR #9
  remains open, deliberately unmerged, as the block-then-green demonstration.
  The rollback is confirmed: active policy R0, no bypass. Cloud/shadow/usability
  research remains a separate optional track; no cloud or paid API was used.
  Stable `v1.0.0` is not published.

## 7. Evidence map

| Evidence | Location |
| --- | --- |
| Security false-positive audit | [`docs/evidence/security-alerts/`](evidence/security-alerts/README.md) |
| Rules-only raw baseline | [`examples/study/development-preview4-rules-only/baselines.json`](../examples/study/development-preview4-rules-only/baselines.json) |
| Preview.3 baseline for the other six policies | [`examples/study/development-preview3-baselines/baselines.json`](../examples/study/development-preview3-baselines/baselines.json) |
| Gateway overhead raw + summary + environment | [`docs/evidence/gateway-overhead/preview4-20261230/`](evidence/gateway-overhead/preview4-20261230/) |
| Final commitment | [`docs/acceptance-commitment.json`](acceptance-commitment.json) |
| Review record + protocol | [`docs/acceptance-review.json`](acceptance-review.json), [`docs/preview4-acceptance-review-protocol.md`](preview4-acceptance-review-protocol.md) |
| Final acceptance plan | [`docs/preview4-acceptance-plan.md`](preview4-acceptance-plan.md) |
| Demo video + storyboard | [`docs/assets/demo/`](assets/demo/README.md) |
| Preview.3 full study and report | [`docs/preview3-development-report.md`](preview3-development-report.md), [`examples/study/development-preview3/`](../examples/study/development-preview3/) |
| GitHub/PR #8/#9 evidence | [`docs/evidence/github-actions/README.md`](evidence/github-actions/README.md) |
| Preview.3 release evidence (preserved) | [`docs/evidence/preview3-release-evidence.md`](evidence/preview3-release-evidence.md) |

## 8. What is deliberately not done

No final model call on the closed acceptance corpus; no final acceptance run;
no final stable `v1.0.0`; no R1 activation; no v2 default promotion; no human
independent review claim; no cloud, remote or paid API use; no GitHub ruleset
or event-policy weakening; no merge of PR #9; no rewrite of historical study
files or their checksums. The next step is the owner's review of this report and
the final commitment, an explicit decision on human independent review, and a
separate confirmation to start the frozen final acceptance run.
