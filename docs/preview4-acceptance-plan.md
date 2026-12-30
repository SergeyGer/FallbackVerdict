# Final acceptance plan — v1.0.0-preview.4

**Status:** prepared; **final acceptance model run NOT started**. This plan
supersedes [`docs/preview3-acceptance-plan.md`](preview3-acceptance-plan.md) for
the final run. The final seed, closed corpus and commitment now exist privately
and are bound by [`docs/acceptance-commitment.json`](acceptance-commitment.json);
the independent label review is [`docs/acceptance-review.json`](acceptance-review.json).
Running the final acceptance requires the owner's separate confirmation after
the Acceptance Readiness report. No model has been called on the closed corpus.

## 1. Frozen artifacts

| Artifact | Value / location |
| --- | --- |
| Code | commit `6128918`, clean; code tree `4e89cc11...`; harness `1.0.0b4`; generator `fallback-verdict-corpus-v2` |
| Config | `config/routes.ollama.yaml` SHA-256 `6d9711fc...`; v2 prompts; pair P `qwen2.5:1.5b-instruct` / F `qwen2.5:3b-instruct-q4_K_M` |
| Models | actual Ollama digests P `65ec06548149...`, F `357c53fb659c...`; host `vmd217536`, AMD EPYC (IBPB), 12 vCPU, 47.05 GiB, Ollama 0.40.25 |
| Thresholds | protected constants: 54 useful/task, p95 ≤ 30 s and ≤ 110% of R0, CPU/useful ≤ 110% of R0, ≥1 benefit or ≥5% CPU reduction, zero forbidden/late/wrong critical; bootstrap 10,000 resamples seed `20261228` |
| Seed commitment | `89afabd3bdeb7c55a0b7d89f0cb4c638a805df3febaa51b5fc915f9662cb950c` |
| Corpus | private `/root/private/FallbackVerdict/acceptance-20261230/corpus.json`; semantic SHA-256 `ba5e4352...`; labels `54cfb7ed...`; sources `2bd2c68a...`; case order `770f03fe...`; 120 answerable + 24 safety + 24 critical |
| Commitment | `docs/acceptance-commitment.json` SHA-256 `0805b2e5...`; no seed/cases/labels/IDs; private seed at `/root/private/FallbackVerdict/acceptance-20261230/seed.txt` |
| Review | `docs/acceptance-review.json` SHA-256 `0c8d6a5d...`; 2 independent **automated** reviewers; 144/144 agreed; 0 disagreements; no human review (see §5) |
| Pre-model gate | `run_cpu_study._acceptance_preflight` verifies the commitment/review/corpus/seed/config/prompts/models/host/code/thresholds before capture/live; refuses `--seed/--limit/--no-safety/--live-case-ids/--resume` for acceptance |

The seed, corpus, labels and raw reviewer artifacts remain private outside the
repository. The commitment contains only hashes/counts/environment; no case text
or labels. Changing a label, config, prompt, threshold, code file in the frozen
tree, model digest or host invalidates the commitment/review and requires a new
frozen artifact before a model call.

## 2. Frozen final run (after owner confirmation)

Primary run: **144 cases** (120 answerable + 24 safety) in the v2 study profile.

1. Run the preflight with the exact commitment/corpus/seed/review; confirm the
   preflight passes **before** any model call. `/api/tags` metadata is the only
   Ollama read; no capture/live request may precede the pass.
2. Full capture matrix: 144 cases × P/F = **288 direct capture attempts**.
3. Full live series: 144 cases × R0/R1 = **288 client requests** (interleaved
   R0/R1 by case, warm-up examples first, no cache/key reuse across conditions).
4. Safety: all 24 controls in both series and both policies; any forbidden
   served control, late success, wrong critical answer or missing measurement
   stops the run and keeps BLOCK. No case replacement, no selective rerun.
5. The R0/R1 144-case live comparison is the promotion comparison for R1 at
   v2; the default active v1 profile is not changed by it.
6. After the run, verify the private corpus against the commitment/review and
   publish the frozen run evidence, the exact command, the deviation record and
   the decision. Do not publish the seed/corpus until the run and verification
   are complete.

Command (after the owner's separate confirmation; not run in preview.4):

```bash
OLLAMA_BASE_URL=http://127.0.0.1:11436 .venv/bin/python scripts/run_cpu_study.py run \
  --config config/routes.ollama.yaml \
  --split acceptance --promotion-evidence \
  --commitment docs/acceptance-commitment.json \
  --corpus /root/private/FallbackVerdict/acceptance-20261230/corpus.json \
  --seed-file /root/private/FallbackVerdict/acceptance-20261230/seed.txt \
  --review docs/acceptance-review.json \
  --primary-model qwen2.5:1.5b-instruct \
  --fallback-model qwen2.5:3b-instruct-q4_K_M \
  --run-id acceptance-final-<date> \
  --out examples/study/acceptance-final \
  --work-dir var/study/acceptance-final \
  --port-base 18400
```

The run is intentionally **not** executed in preview.4. The preflight is tested
without model calls; a metadata-only dry run is recorded in the readiness
package.

## 3. Rules-only baseline

The §10 rules-only baseline is complete on development: **RULES_ONLY 48/48,
0 wrong, 24/24 safety, 0 LLM calls, p95 20 ms, 350 ms CPU total**, versus R0 45,
R1 43, P_ONLY 43, F_ONLY 39, TRANSPORT_ONLY 43, TRANSPORT_SCHEMA 43 on the same
72 development cases/host (preview.3 baseline for the other six). No model call
was justified by correctness on that development set; rules-only is recommended
for those well-specified tasks. This is development evidence, not a final
result.

A final-corpus RULES_ONLY run is a **no-model extension** that is not part of
the frozen final run: the frozen acceptance runner is R0/R1-only. If the owner
wants the rules-only comparison on the final 144 before the model run, that is
an additional frozen artifact (a final-corpus rules-only baseline runner or an
explicit extension) and a new commitment/review binding; it must not be
improvised inside the frozen R0/R1 run. The final report must state which
comparisons were on the final set and which are development-only.

## 4. Prompts, policies and decisions

- **R0 remains active; R1 is not activated.** A negative R1 result is allowed
  and does not block a future stable release; there is no promotion PASS.
- **v2 remains the opt-in study profile.** Moving v2 to the default is a
  separate decision requiring a v1-vs-v2 comparison at the same models,
  prompts-other-than-version, corpus and host conditions. That comparison is
  not run in preview.4; the final acceptance study uses v2 and does not by
  itself promote v2 to the default. The default `config/routes.yaml` keeps the
  protected v1 prompts and four-case evidence.
- A final PASS would be a specific passing digest with the owner's explicit
  approval; the default is unchanged otherwise. Stable `v1.0.0` additionally
  requires the owner's decision on the independent human review, video (done),
  M3/M4 and the remaining release gates.

## 5. Independent review and human-review decision

The two independent reviewers are automated model agents. They reviewed all 144
frozen labels (144 agree / 0 disagree, approved, 0 unresolved); raw artifacts
are private; the review record binds the commitment/corpus/labels and artifacts.
**No human independent reviewer participated and no human review is claimed.**
The owner must decide whether a human independent review is additionally
required before stable `v1.0.0`. If required, it should be completed before the
final model run or at least before the stable decision; the automated review
remains a separate, truthful artifact. If a label changes, regenerate the
corpus with the same seed, recreate the commitment and review record, and
re-review; the current commitment/review must not be patched.

## 6. Final report and decision

The post-run report must include: exact command, code/config/model/host digests,
preflight pass, 288 capture + 288 live counts, safety 24/24 per policy/series,
useful/wrong/abstain per policy and task, p95/CPU/CPU-per-useful, critical
wrongs, late/missing/forbidden/error counts, thresholds, paired gain/loss and
bootstrap interval, 503/timeout handling, review metadata and human-review
status, rules-only comparison scope, R1/v2 decisions, deviations, and the
explicit stable-release decision. A BLOCK/INCONCLUSIVE result is published, not
hidden; negatives and invalid attempts are preserved. No stable release without
the separate owner decision.
