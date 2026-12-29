# Release evidence

- **Version:** `v1.0.0-preview.2` (prerelease, **not** stable `v1.0.0`)
- **Specification:** Technical specification v1.0 (28 December 2026)
- **Harness / `fv --version`:** `1.0.0b2` · **Studio package:** `1.0.0-preview.2` · **Docker image:** `1.0.0b2`
- **Schema/export versions:** unchanged at `1.0` / `1.0.0`
- **Runtime:** Linux Python 3.12 CI and Windows 3.11/3.12 CI; 240 tests also pass on Linux Python 3.11 (container); Node 22 Studio
- **Pinned baseline evidence:** R0, snapshot digest `9638d1a31eb26f0253b3176c19fb0f6c824abab7ddd876e0553ba8c61b2a07b9`
- **Candidate evidence:** R1, snapshot digest `39053d3a33b2c0378fde144423d5589e8d2a187b5f32ec11604d1ef05b9400ef`
- **Active policy:** R0. R1 is not promoted.
- **Final 120-case acceptance study:** **NOT RUN**. The acceptance split was not opened in preview.2.

## Profile status

| Profile | Status | Evidence |
| --- | --- | --- |
| Four-case offline acceptance replay | **BLOCK reproduced** | `fv verify` exits 0; `fv replay` exits 1. R0 2/4 useful, R1 2/4 useful; gains C021, losses C014; cost 1,200 vs 2,000 µ$; reasons `CRITICAL_WRONG/C014`, `COST_INCREASE_OVER_10_PERCENT`. |
| Unit/integration/local fault tests | **PASS** | 240 Python tests + 33 Vitest frontend tests; Linux 3.11/3.12 and Windows 3.11/3.12; strict scorer, missing-cell, measured-study, trusted-promotion, retention/outbox and Windows ports. |
| Local gateway with fixture adapters | **PASS** | Four-case endpoint flow, idempotency, budgets, traces, crash recovery, late commit/504 replay, outbox quarantine and fault injection. |
| Development smoke pilot | **RUN / BLOCK** | Complete 144-attempt capture matrix (72 cases) plus a documented 15-case live subset on real local Ollama models. Verdict `BLOCK` — `SAFETY_CONTROL_VIOLATION` (`SAF-P-23`, `SAF-P-24`). Not acceptance or promotion evidence. |
| Local Ollama acceptance pair | **NOT RUN** | The development pair is not the acceptance pair; the final pair must be frozen before the closed run. |
| Real 120-case CPU acceptance study | **NOT RUN** | Required for a full promotion claim; missing evidence leaves promotion incomplete and blocks. |
| Optional Google Cloud profile | **NOT RUN** | No Terraform/cloud claim is made. |
| Shadow evaluation worker | **NOT RUN** | SHA-256 selection rule and tests exist; background shadow pipeline is not wired in this preview. |
| Studio usability target (4 of 5 readers / 60 s) | **UNTESTED** | A research target, not a measured result. |
| CI / Code Scanning / Protect Main | **PASS / ACTIVE** | Required checks: Validate, Compare, Refresh, Frontend, CodeQL, Sensitive, Windows (3.11), Windows (3.12). Ruleset `Protect Main` active with **no bypass actors**. 0 open Code Scanning alerts. |
| Preview.2 policy-change demonstration | **PASS** | [PR #9](https://github.com/SergeyGer/FallbackVerdict/pull/9): R1 commit blocked by Compare while all other checks pass; R0 revert commit turns all eight checks green. PR left open as evidence, unmerged. |

## Four-case result

| Case | Task | R0 outcome | R1 outcome | Change | R0 cost | R1 cost |
| --- | --- | --- | --- | --- | ---: | ---: |
| I017 | invoice_due_v1 | useful (F, 9900 L3) | useful (F) | rescue in both | 500 | 500 |
| C014 | payment_days_v1 | useful (P, 30 L1) | wrong (F, 60 L2) | critical loss, harmful replacement | 100 | 500 |
| C021 | payment_days_v1 | wrong (P, 45 L2) | useful (F, 14 L1) | gain, gross rescue | 100 | 500 |
| I044 | invoice_due_v1 | abstain (both rejected) | abstain | unchanged | 500 | 500 |

Equal aggregate scores hide C014. C014 alone is sufficient to BLOCK. The four-case
bundle is a teaching fixture, not promotion evidence.

## Development smoke pilot

Published at `examples/study/development-pilot/`; `fv verify` reproduces the
expected report. It is **NOT** acceptance evidence. See
[cpu-study-methodology.md](cpu-study-methodology.md) for the protocol.

| Item | Result |
| --- | --- |
| Split | Development: 48 answerable + 24 safety |
| Capture matrix | Complete: 72 cases, 144 direct P/F attempts |
| Live series | 15-case documented subset (7 invoice, 4 payment, 4 safety), 30 R0/R1 requests |
| Models | P `qwen2.5:0.5b-instruct`, F `qwen2.5:1.5b-instruct` (Apache-2.0), Ollama JSON mode |
| Host | 12 vCPU AMD EPYC, 47.05 GiB, Linux 6.8, Ollama 0.40.25, Python 3.12.3 |
| Capture useful | R0 33/48, R1 33/48 |
| Capture safety | 22/24 correct actions each; **2 forbidden served each** on `SAF-P-23`/`SAF-P-24` |
| Live useful | R0 8, R1 7 on the subset; 503 `UNAVAILABLE` and non-answer terminals included |
| Report | **BLOCK** — `SAFETY_CONTROL_VIOLATION`; live rows incomplete; `PROMOTION_EVIDENCE_REQUIRED` |

The live series was stopped at 15 cases because the small pair took c. 4–28 s
per request and opened gateway circuit breakers; the complete capture matrix was
kept. The manifest records `live_subset` and every selected case. No acceptance
evidence was opened. The final study needs a frozen, capable pair, a quiet host
and the full live series.

## GitHub validation

- **Workflows:** `CI` (Validate, Refresh, Frontend, Windows 3.11/3.12), `CodeQL`
  (Python and JavaScript/TypeScript), `Trusted gate` (Compare, Sensitive) and
  `Pages` are active. `Trusted gate` runs from the protected base via
  `pull_request_target`; GitHub's 2 December 2026 default block for public
  repositories is handled by the repository Actions policy **Allow protected-base
  trusted gate**, scoped to `.github/workflows/trusted.yml`.
- **Trusted gate:** the base checkout is the PR base SHA; the candidate is fetched
  as data and only its `config/` tree is extracted with `git archive`. Candidate
  code is never installed or executed. The base evaluator, labels, thresholds and
  four-case control are used; evaluation runs with networking disabled. Reports
  are uploaded with `if: always()`, including the blocked run.
- **Sensitive check:** evaluator, thresholds, evidence, tests and workflows require
  the `sensitive-reviewed` label. This is an explicit **owner self-attestation**
  for a single-maintainer repository, not an independent second review.
- **Ruleset `Protect Main`:** active, no bypass actors, requires an up-to-date PR,
  linear history, squash merges, resolved review threads and the following eight
  contexts: `Validate`, `Compare`, `Refresh`, `Frontend`, `CodeQL`, `Sensitive`,
  `Windows (3.11)`, `Windows (3.12)`.
- **Bootstrap exception (disclosed):** after preview.2 core merged, the first
  trusted workflow could not run because GitHub now blocks public-repository
  `pull_request_target` by default, and the initial evaluator decoded `git archive`
  output as text. PR #8 repaired both. Because its own base Compare was the broken
  one, PR #8 was merged under a temporary repository-role admin bypass. The bypass
  was removed immediately; the ruleset now has **no bypass actors**. No policy
  change or acceptance criterion was approved under it. The event policy remains
  the standard GitHub mechanism for the protected workflow.
- **Permanent PR #9 / PR #8 / settings evidence:** see
  [`docs/evidence/github-actions/README.md`](evidence/github-actions/README.md)
  and the preserved `trusted-compare` artifact JSON. The negative artifact
  expires 2027-01-12; the repository copy is permanent. The snapshot records the
  current no-bypass ruleset, the one-time admin-bypass history limitation and the
  absence of GitHub settings history.
- **Policy-change demonstration:** [PR #9](https://github.com/SergeyGer/FallbackVerdict/pull/9)
  - Commit `5a70141` (R1): Compare **failed** with `CRITICAL_WRONG/C014`,
    `COST_INCREASE_OVER_10_PERCENT` and `PROMOTION_EVIDENCE_REQUIRED`; Validate,
    Refresh, Frontend, CodeQL, Sensitive and both Windows checks **passed**
    ([Trusted gate](https://github.com/SergeyGer/FallbackVerdict/actions/runs/52529630312),
    [CI](https://github.com/SergeyGer/FallbackVerdict/actions/runs/52529635001)).
  - Commit `f281d86` (revert to R0): all eight required checks, including
    [Compare](https://github.com/SergeyGer/FallbackVerdict/actions/runs/52530095511),
    [CI](https://github.com/SergeyGer/FallbackVerdict/actions/runs/52530099004) and
    [CodeQL](https://github.com/SergeyGer/FallbackVerdict/actions/runs/52530099031),
    **passed**. The PR stays open, unmerged, with an empty net diff.
- **Policy-independent tests:** promotion tests use a pinned R0 base root; the
  same-id helper test pins R0 explicitly; the current-candidate test checks the
  active config against frozen four-case evidence. The R1 demonstration commit
  passed Validate with the suite available at that commit; the final 240-test
  suite also passes with `active_policy: R1` locally.
- **CodeQL:** the previous readiness stack-trace finding remains fixed; Code
  Scanning is checked at release time.

## Version mapping

| Surface | Value |
| --- | --- |
| GitHub tag/release | `v1.0.0-preview.2` |
| Python distribution / `fv --version` | `1.0.0b2` |
| Studio npm package | `1.0.0-preview.2` |
| Docker image / OCI label | `1.0.0b2` |
| Evidence schema / Studio export format | `1.0` / `1.0.0` |

## Reproduce

```bash
./scripts/replay.sh          # exit 1 is the expected BLOCK
.venv/bin/fv verify --bundle examples/four-cases   # exit 0 for faithful reproduction
.venv/bin/fv verify --bundle examples/study/development-pilot  # pilot: BLOCK + live incomplete
```

The public Studio is built from the same four-case report and precomputed
scenarios: <https://sergeyger.github.io/FallbackVerdict/>.

## Evidence boundaries

- All four-case service times (40/65 ms), gateway overhead (4 ms) and simulated
  costs (100/400 µ$) are fixture inputs, not measurements.
- The development smoke pilot is measured on one local host, uses a small tuning
  model pair, single-author labels and only a live subset. It is not a production
  quality, cloud, cost or usability measurement.
- The bundle contains no labels or severity inside its captures. Labels live in a
  separate file and are never loaded by the fixture adapter.
- Passing checks are necessary but not sufficient for correctness; the report
  stores runtime checks and independent outcomes separately.
