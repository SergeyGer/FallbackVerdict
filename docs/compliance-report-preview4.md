# FallbackVerdict preview.4 compliance and readiness report

**Date:** 2026-12-30 · **Stage:** v1.0.0-preview.4 — Acceptance Readiness ·
**Code:** `a703459`; harness `1.0.0b4`; Studio `1.0.0-preview.4`; Docker
`1.0.0b4`; corpus generator v2; study schema `1.1`.
**Status:** preparation complete; **final acceptance not run**; **no stable
v1.0.0**; **R0 active**; **R1 not promoted**; **v2 study profile**.
No cloud/remote model, paid API or shadow traffic was used; no GitHub ruleset,
event policy or acceptance threshold was weakened; PR #9 remains open/unmerged.
**PR:** [PR #13](https://github.com/SergeyGer/FallbackVerdict/pull/13).

## 1. Stage tasks and evidence

| Task | Result | Evidence |
| --- | --- | --- |
| Review all 48 secret-scanning alerts individually | **48/48 false positive**, closed with reason false positive; 0 open secret-scanning, 0 code-scanning, 0 Dependabot; scanning/push protection enabled; future request IDs use `req-`; historical study/computing checksums unchanged. | [`docs/evidence/security-alerts/`](evidence/security-alerts/README.md); audit JSON |
| Full rules-only baseline (no LLM) and comparison with all existing policies | **RULES_ONLY 48/48 useful, 0 wrong, 24/24 safety, 0 LLM calls, p95 20 ms, 350 ms CPU total** on 72 development cases; R0 45, R1 43, P_ONLY 43, F_ONLY 39, transport-only 43, transport+schema 43. No model call justified by correctness on this development set; rules-only recommended there; R0 stays active by owner decision. | [`examples/study/development-preview4-rules-only/`](../examples/study/development-preview4-rules-only/baselines.json); [`docs/preview4-acceptance-readiness.md`](preview4-acceptance-readiness.md) §2 |
| §13 gateway overhead with worker on and off | 100 warm-ups + 1000 timed requests/mode, concurrency 8, 2 KiB; 4 vCPU/8 GiB scope; validation p95 0.029 ms; gateway p95 75.052 ms online / 80.937 ms offline; 0 errors; 1100 delivered online / 1100 pending offline. | [`docs/evidence/gateway-overhead/preview4-20261230/`](evidence/gateway-overhead/preview4-20261230/) |
| Final seed, closed corpus, commitment | Private 128-bit seed; 144 cases (120+24, 24 critical, 20 families); semantic corpus `ba5e4352...`; labels `54cfb7ed...`; commitment `c521264b...`; no seed/cases/labels/IDs in the commitment. | [`docs/preview4-acceptance-readiness.md`](preview4-acceptance-readiness.md) §4; [`docs/acceptance-commitment.json`](acceptance-commitment.json) |
| Automatic commitment verification before first model call | Acceptance runner requires commitment/corpus/seed-file/review; rejects `--seed/--limit/--no-safety/--live-case-ids/--resume`; preflight verifies review, hashes/regeneration, config/prompts/policies, host, code tree, thresholds, bootstrap and actual model digests before capture/live; uses frozen corpus; metadata-only dry run pass; final run not started. | `scripts/run_cpu_study.py`; [`docs/preview4-acceptance-plan.md`](preview4-acceptance-plan.md); tests |
| Independent review of all 120+24 labels | Two separate independent automated reviewers; **144/144 agreed, 0 disagreed, both approved**; 0 unresolved; review record bound to commitment/corpus/labels/artifacts; **no human reviewer; human_reviewer_count 0**; not claimed as human review. | [`docs/acceptance-review.json`](acceptance-review.json); [`docs/preview4-acceptance-review-protocol.md`](preview4-acceptance-review-protocol.md) |
| R0/R1/v2 decisions | R0 active; R1 not activated (negative result allowed); v2 stays in the study profile; default active v1 prompts unchanged; v2-default decision requires a separate v1-vs-v2 comparison at the same models/conditions and is not made here. | [`docs/acceptance-review.json`](acceptance-review.json); readiness §6; final plan §4 |
| M3 / M4 | M3: full study, rules, overhead, provenance, final acceptance readiness; final acceptance not run, no promotion PASS → partial. M4: 60-second demo video with C014/CPU/policy comparison/PR block/rollback; rollback confirmed; PR #9 open; no stable. Cloud/shadow/usability remains separate. | Video/storyboard; [`docs/evidence/github-actions/README.md`](evidence/github-actions/README.md) |

## 2. Security and trust

- Secret scanning: 48 open → 0 open, 48 resolved `false_positive`; the alerts
  were synthetic safety-row request_ids from historical preview.3 evidence; all
  48 were audited individually and 96 locations checked. Historical files and
  checksums were not modified. The full audit is in the security evidence.
- The future live prefix is `req-`; baseline prefix `req-base-`. Test fixtures
  use `req-`. The legacy `live-...` values remain only in preserved history.
- Secret scanning/push protection, CodeQL and Dependabot remain configured;
  current open CodeQL 0 and Dependabot 0. No GitHub rule, bypass or event policy
  was changed in preview.4. PR #8's temporary admin bypass remains one-time and
  documented; current ruleset has no bypass actors.
- `Sensitive` remains owner self-attestation, not independent review.
- The independent label review is automated (`type: model`); no human independent
  review is claimed. Stable v1.0.0 requires the owner's decision on a human
  independent review.
- The final acceptance corpus/seed are private; the commitment contains no case
  text/labels/seed; the review record contains digests only; raw reviewer
  artifacts and the corpus remain private and bound by hashes.

## 3. Explicit non-actions

No final acceptance model call; no final acceptance run; no final seed/corpus
publication; no stable v1.0.0; no R1 activation; no v2 default promotion; no
human independent review claim; no cloud/paid API/shadow traffic; no GitHub
weakening; no merge of PR #9; no change to acceptance thresholds; no rewrite of
historical preview.1/2/3 evidence or checksums.

## 4. Residual risks and next decisions

1. Owner approval of the final run after reviewing the commitment and this report.
2. Human independent review decision (automated review is not a substitute unless
   the owner explicitly accepts it).
3. The final acceptance R0/R1 run is v2-only; v2 default requires a separate
   v1-vs-v2 comparison at the same models/conditions.
4. The final-set rules-only comparison is a separate no-model extension/new
   commitment; the development rules-only result favors rules-only strongly and
   must be considered before model-routing promotion.
5. R1 remains un-promoted; a negative R1 result does not block future stable work.
6. M3/M4 remaining: final acceptance, human review, stable-release decision;
   cloud/shadow/usability remain optional/separate.
7. Host/limits: final acceptance committed on `vmd217536`; a different host
   invalidates the commitment. The final run must be on the committed host.
