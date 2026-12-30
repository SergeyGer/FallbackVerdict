# FallbackVerdict release evidence — preview.4

> **Update (2026-12-30):** the final acceptance run and the separate RULES_ONLY
> extension are complete. R0/R1 frozen verdict **BLOCK** (`EFFICIENCY_GATE`,
> `NO_BENEFIT`); R1 not promoted; R0 active; RULES_ONLY **120/120 useful, 0
> wrong, 24/24 safety, 0 LLM calls**; no stable `v1.0.0`; human review pending.
> See the [final acceptance report](final-acceptance-report.md). The preview.4
> release evidence below is the historical record at the tag.


**Version:** `v1.0.0-preview.4` (prerelease; **not** stable `v1.0.0`) ·
**Date:** 2026-12-30
**Stage:** Acceptance Readiness · **Harness / `fv --version`:** `1.0.0b4` ·
**Studio:** `1.0.0-preview.4` · **Docker:** `1.0.0b4` · **Study schema:** `1.1` ·
**Generator:** `fallback-verdict-corpus-v2`
**PR / tag / release:** [PR #13](https://github.com/SergeyGer/FallbackVerdict/pull/13)
(squash merge on `main`); [tag `v1.0.0-preview.4`](https://github.com/SergeyGer/FallbackVerdict/releases/tag/v1.0.0-preview.4);
prerelease (`make_latest` not set). The final acceptance **model run is not
started**; no final corpus is public; R0 active; R1 not promoted; v2 stays the
study profile.
**Active default:** `config/routes.yaml` R0 with protected v1 prompts and v1
four-case evidence. v2 (`routes.ollama`/`routes.baselines`) is the opt-in study
profile.

## Release gates

| Gate | Result |
| --- | --- |
| Four-case control | **BLOCK as designed** (`CRITICAL_WRONG/C014`, `COST_INCREASE_OVER_10_PERCENT`), harness `1.0.0b4` |
| Preview.2 pilot (historical) | **BLOCK** `SAFETY_CONTROL_VIOLATION`; preserved, not recomputed |
| Preview.3 full development study | **INCONCLUSIVE** (`PROMOTION_EVIDENCE_REQUIRED`); 144 capture + 144 live; preserved |
| Rules-only baseline (preview.4) | **RUN** — 48/48 useful, 0 wrong, 24/24 safety, 0 LLM calls, p95 20 ms, 350 ms CPU total |
| Gateway overhead (§13) | **PASS** — validation p95 0.029 ms; gateway p95 75.052 ms online / 80.937 ms offline; 0 errors |
| Final acceptance | **PREPARED, NOT RUN** — private seed/corpus, commitment, two-reviewer automated label review, pre-model preflight; final model calls require owner confirmation |
| Safety (24 controls) | **24/24** R0/R1 capture and live in preview.3; 24/24 RULES_ONLY and all baselines in preview.4; 0 forbidden/late/wrong/missing |
| R1 promotion | **Not promoted**; negative result allowed and not a stable blocker |
| Stable `v1.0.0` | **Not published**; human independent review decision and final acceptance still open |

## Security

All **48** open secret-scanning alerts (GoCardless Live Access Token) were
individually verified as synthetic safety-row `request_id` values from the
historical preview.3 development run and closed as **false positive**. Audit:
[`docs/evidence/security-alerts/`](evidence/security-alerts/README.md), 48 alert
entries, 96 locations checked; no GoCardless account/credential/service involved;
historical files/checksums unchanged. Current: **0 open secret-scanning, 0
CodeQL, 0 Dependabot**; secret scanning and push protection enabled. Future
live request IDs are `req-...` (baseline `req-base-...`); the legacy `live-...`
prefix is not used by new runs. No GitHub ruleset, event policy or acceptance
threshold was weakened; PR #9 remains open/unmerged; PR #8's one-time bootstrap
bypass remains documented; the current ruleset has no bypass actors.

## Preview.4 results

- **Rules-only:** 72 development rows, 48/48 useful, 0 wrong, 24/24 safety, 0
  model calls, p95 20 ms, CPU/useful 7.29 ms, 350 ms CPU total. Comparison:
  R0 45, R1 43, P_ONLY 43, F_ONLY 39, TRANSPORT_ONLY 43, TRANSPORT_SCHEMA 43.
  No model call was justified by correctness on this development set;
  rules-only is recommended for those well-specified tasks. R0 remains active
  by owner decision. Raw:
  [`examples/study/development-preview4-rules-only/`](../examples/study/development-preview4-rules-only/baselines.json).
- **Gateway overhead:** 100 warm-ups + 1000 timed fixture requests/mode at
  concurrency 8, 2048-byte input, 100% local CPU under
  `CPUQuota=400%`/`MemoryMax=8G`/`MemorySwapMax=0`. Validation p95 0.029 ms
  both modes; gateway p50/p95/p99 39.172/75.052/114.203 ms online and
  35.599/80.937/115.520 ms offline; 0 errors; outbox 1100 delivered online /
  1100 pending offline. Raw/environment:
  [`docs/evidence/gateway-overhead/preview4-20261230/`](evidence/gateway-overhead/preview4-20261230/).
- **Final acceptance preparation:** private 128-bit seed (commitment only
  published); closed 144-case corpus (120 answerable + 24 safety, 24 critical);
  commitment `c521264b...` binding code `a703459`/code tree, P/F model digests,
  config/prompts/policies, host, thresholds, bootstrap and labels; pre-model
  preflight verifies everything before the first model call; final run not
  started. See [readiness](preview4-acceptance-readiness.md) and
  [final plan](preview4-acceptance-plan.md).
- **Independent label review:** two separate independent **automated**
  reviewers; **144 agree / 0 disagree**, both approved, 0 unresolved; review
  record `635ed6b4...`; raw artifacts private. **No human independent reviewer
  participated** (`human_reviewer_count: 0`); not a human review claim. Owner
  must decide whether human review is additionally required before stable.
- **Demo video:** 60 s, 1920x1080, captions + local ambient bed, no voiceover;
  C014, real preview.3 CPU results, policy comparison including RULES_ONLY, PR
  #9 block and confirmed revert to R0. [`docs/assets/demo/`](assets/demo/README.md).
- **Tests:** **301 passed**; ruff clean. New tests for rules-only
  extractor/policy, acceptance review/commitment/preflight, gateway overhead
  fixture/percentiles/error classification and request-ID fixtures. CI covers
  Linux/Windows 3.11/3.12, CodeQL, Frontend, Refresh, Compare and Sensitive.
  The 13 preview.2/3 review probes still pass.
- **M3/M4:** M3 partial (final acceptance not run, no promotion PASS); M4 video
  and rollback evidence complete, PR #9 open, no stable. Cloud/shadow/usability
  remain a separate optional track; no cloud/paid API.

## Preserved historical evidence

- Preview.3 release evidence: [`docs/evidence/preview3-release-evidence.md`](evidence/preview3-release-evidence.md);
  full development report [`docs/preview3-development-report.md`](preview3-development-report.md);
  raw [`examples/study/development-preview3/`](../examples/study/development-preview3/);
  baseline [`examples/study/development-preview3-baselines/`](../examples/study/development-preview3-baselines/).
- Preview.2 pilot/block, preview.2 evidence and methodology, PR #9
  trusted-compare artifacts/logs and PR #8/Actions snapshots are preserved under
  `docs/evidence/`; settings-history unavailability and owner self-attestation
  are stated, not invented.
- The 48 historical secret-scanning alert values remain in the unchanged
  historical evidence; the alert audit contains hashes/case/policy/locations,
  not the raw values.

## Residual gaps

Final acceptance model run; human independent review decision; final-set
rules-only comparison (separate no-model extension/new commitment); v1-vs-v2
same-condition comparison before a v2-default decision; M3/M4 stable-release
decision; cloud/shadow/usability optional research. The 3B fallback is
borderline; preview.3 live had 503/fallback-abstain outcomes; invalid attempts
and negatives are preserved. No stable `v1.0.0` or R1/v2 promotion is claimed.
