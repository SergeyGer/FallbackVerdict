# FallbackVerdict release evidence — preview.3

**Version:** `v1.0.0-preview.3` (prerelease; **not** stable `v1.0.0`) ·
**Date:** 2026-12-29
**Harness / `fv --version`:** `1.0.0b3` · **Studio package:** `1.0.0-preview.3` · **Docker image:** `1.0.0b3` · **Study schema:** `1.1` · **Corpus generator:** `fallback-verdict-corpus-v2`
**PR:** [#12](https://github.com/SergeyGer/FallbackVerdict/pull/12) · **Merge commit:** the squash merge of PR #12 on `main` · **Tag:** `v1.0.0-preview.3`
**Active policy:** R0. The default `config/routes.yaml` keeps the protected
preview.2 **v1** prompts; the v2 prompts and 1.5B/3B pair are the opt-in study
profile. R1 is not promoted. **Final 120+24 acceptance split: NOT RUN; no final
seed/corpus; no acceptance model run.**

## Release gates

| Gate | Result |
| --- | --- |
| Four-case control | **BLOCK as designed** (`CRITICAL_WRONG/C014`, `COST_INCREASE_OVER_10_PERCENT`) |
| Preview.2 development pilot | **BLOCK** (`SAFETY_CONTROL_VIOLATION`; preserved, not recomputed) |
| Preview.3 full development study | **INCONCLUSIVE** (`PROMOTION_EVIDENCE_REQUIRED`); development/tuning, not acceptance |
| Safety (24 controls) | **24/24** R0 and R1, capture and live; 0 forbidden, 0 late, 0 wrong, 0 missing; all 48 live safety requests precheck-abstained |
| R1 promotion | **Not promoted**; R1 would fail relative usefulness, benefit and efficiency on this live comparison |
| Final acceptance | **Not run**; M3 remains partial |
| Stable `v1.0.0` | **Not published**; independent second review, video and remaining M3/M4 items are still required |

## Preview.3 full development study

Run `preview3-full-20261229c`; code `4efed04`; P `qwen2.5:1.5b-instruct`
(digest `65ec0654…`), F `qwen2.5:3b-instruct-q4_K_M` (digest `357c53fb…`);
prompt v2; `max_output_tokens: 128`; 48 answerable + 24 legacy safety controls.
144/144 direct P/F captures returned HTTP 200; 144 R0/R1 live requests.
Safety 24/24 both policies in both series. Full report:
[`docs/preview3-development-report.md`](preview3-development-report.md).

| Measure | R0 | R1 |
| --- | ---: | ---: |
| Capture useful /48 | 44 | 42 |
| Live useful /48 | 45 | 43 |
| Live p95 main (ms), n=48 | 26,461 | 19,479 |
| Live CPU main (ms) | 3,414,290 | 3,879,610 |
| Live CPU per useful (ms) | 75,873.11 | 90,223.49 |
| Live fallback calls | 7 | 18 |
| Safety (capture/live) | 24/24, 24/24 | 24/24, 24/24 |
| Capture / live losses | — | 2 / 3 |
| Capture / live gains | — | 0 / 1 |

R1's soft trigger fires on 12/48 answerable development cases in capture replay
(3 payment families); live R1 fallback is 18 vs R0 7 (13 fallback delta), live
route changes 17 vs capture 12. Live gains/losses: 1/3; replay-vs-live differs on
5 cases per policy. Primary-correct capture count 43/48 (5 wrong), R0 both-model
calls 7, R0 served-correct 41. R1 is worse than R0 in useful answers and CPU,
despite lower p95; no promotion. The full development verdict is INCONCLUSIVE by
role; this is not acceptance evidence.

## Measured baseline ladder

`preview3-baselines-20261229b`: 288 new live rows + 144 frozen R0/R1 rows (432
total), same host and models, safety 24/24 each, zero forbidden/late, main n=48.
Raw JSON and hashes:
[`examples/study/development-preview3-baselines/`](../examples/study/development-preview3-baselines/).

| Policy | Useful /48 | Fallback | p95 main (ms) | CPU main (ms) | CPU/useful (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| R0 | 45 | 7 | 26,461 | 3,414,290 | 75,873.11 |
| R1 | 43 | 18 | 19,479 | 3,879,610 | 90,223.49 |
| P_ONLY (1.5B) | 43 | 0 | 8,375 | 2,266,270 | 52,703.95 |
| F_ONLY (3B) | 39 | 0 | 16,012 | 3,271,380 | 83,881.54 |
| TRANSPORT_ONLY | 43 | 0 | 6,457 | 1,906,450 | 44,336.05 |
| TRANSPORT_SCHEMA | 43 | 1 | 6,908 | 1,868,820 | 43,460.93 |

R0 has the best useful count on this development set; simple transport/schema
rules are cheapest at 43; F-only is weakest. R1 matches the simple rules' 43 but
at much higher CPU. No baseline policy is activated.

## Default active vs study candidate

- `config/routes.yaml` (default active R0): protected preview.2 v1 prompts in
  `config/prompts/default/`; v1 four-case evidence. This keeps the trusted
  Compare valid for PR #12 without changing the active policy.
- `config/routes.ollama.yaml` / `config/routes.baselines.yaml` (opt-in local
  study profiles): frozen v2 prompts and the 1.5B/3B pair, 128-token cap.
- A final acceptance PASS would promote v2 to the default as a separate reviewed
  policy change, updating the active prompt path and four-case evidence together.

## Model/prompt experiments

Raw evidence: [`docs/evidence/preview3-experiments/`](evidence/preview3-experiments/README.md).
Prompt v1 produced wrong integer units/evidence text; v2 produced correct typed
JSON on 1.5B (6/6), 3B (3/3), 7B (3/3) probes. Selected P 1.5B / F 3B. 7B warm
18–34 s, qwen3:4b slow/hung in JSON mode, gemma3:4b only one warm probe; 0.5B had
latency spikes. v3/v4 candidates remain partial/unmeasured; v2 is frozen. The
pair is quality-oriented; 3B is borderline for the 16 s fallback budget. The full
study's 3B fallback produced 503/FALLBACK_ABSTAINED losses; this is reported.

## Preview.2 pilot and history

`examples/study/development-pilot/` and its **BLOCK** report are preserved
untouched; the old metrics schema/precheck are not recomputed by preview.3. The
preview.2 methodology and release evidence are archived under
`docs/evidence/preview2-cpu-study-methodology.md`,
`docs/evidence/preview2-release-evidence.md`, and
`docs/compliance-report-preview2.md`.

## GitHub, trust and permanent evidence

- PR #12 required checks: Validate, Compare, Refresh, Frontend, CodeQL,
  Sensitive, Windows (3.11), Windows (3.12). Compare runs from the protected base
  with candidate config as data only; the active default is unchanged v1, so the
  comparison is green without a ruleset bypass.
- Ruleset `Protect Main`: active, no bypass actors. No ruleset/event-policy
  weakening in preview.3. PR #8's temporary admin bypass was accepted as
  one-time; current snapshot has no bypass actors.
- Permanent PR #9 trusted-compare negative/green artifacts and logs, PR #8/
  Actions settings snapshots and settings-history limitations:
  [`docs/evidence/github-actions/README.md`](evidence/github-actions/README.md).
  The negative artifact was copied before its 2027-01-12 expiry; settings history
  is not exposed by the API and is not invented.
- `sensitive-reviewed` and the Compare are owner self-attestation in this
  single-maintainer repository, not an independent second review.
- Invalidated contended attempts and the invalid baseline CPU-pid attempt are
  preserved in `docs/evidence/preview3-experiments/`; they are excluded from
  published metrics.

## Test and CI evidence

- **280 tests passed** at code commit `28cfcc7` (implementation) and on PR #12;
  the 13 reviewer probes pass. New coverage: precheck zero-call paths, timing/
  aggregation, provenance/trace, runner condition isolation, corpus template
  independence, freeze commitment, baseline per-request CPU process tree.
- Linux CI, Windows 3.11/3.12, CodeQL, Frontend, Refresh and Compare are the
  required PR checks; the run URLs are on [PR #12](https://github.com/SergeyGer/FallbackVerdict/pull/12)
  and the `v1.0.0-preview.3` release.
- The four-case control is expected BLOCK; Validate/Refresh verify the frozen
  evidence and Studio/OpenAPI alignment at `1.0.0b3`.

## Final acceptance plan

See [`docs/preview3-acceptance-plan.md`](preview3-acceptance-plan.md). The final
120 answerable + 24 fresh safety cases remain ungenerated; the former public
seed is retired; the freeze uses `scripts/freeze_acceptance.py` and a private
corpus/commitment; no final cases were sent to models. On approval: freeze,
independent review of the commitment, frozen 144-case final run, safety 24/24,
then R1/prompt promotion decision. No stable `v1.0.0` until then.

## Residual gaps

- Final acceptance study, final seed/corpus, independent second review, video.
- M3 partial (no promotion PASS); M4 partial (cloud/shadow/UI research separate).
- 3B fallback borderline for the 16 s budget; live R0/R1 losses/503s reported.
- Full study single-author development/tuning; not a holdout.
- Cloud/remote models, shadow traffic and paid APIs were not used.

## Release mechanics

The release tag `v1.0.0-preview.3` is a **prerelease** on the squash merge of PR
#12, not `latest` and not stable. The PR's trusted Compare is green with the
protected base active R0 v1; no bypass was used. The final acceptance and stable
`v1.0.0` remain open.
