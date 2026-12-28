# Release evidence

- **Version:** 1.0.0 preview
- **Specification:** Technical specification v1.0 (28 December 2026)
- **Harness:** 1.0.0
- **Runtime:** Python 3.12 in CI; 191 tests also verified on Python 3.11 (container), Node 22 for the Studio
- **Pinned baseline:** R0, snapshot digest `9638d1a31eb26f0253b3176c19fb0f6c824abab7ddd876e0553ba8c61b2a07b9`
- **Candidate:** R1, snapshot digest `39053d3a33b2c0378fde144423d5589e8d2a187b5f32ec11604d1ef05b9400ef`

## Profile status

| Profile | Status | Evidence |
| --- | --- | --- |
| Four-case offline acceptance replay | **BLOCK reproduced** | `fv verify` exits 0; `fv replay` exits 1. R0 2/4 useful, R1 2/4 useful; gains C021, losses C014; cost 1,200 vs 2,000 µ$; reasons `CRITICAL_WRONG/C014`, `COST_INCREASE_OVER_10_PERCENT`. |
| Unit/integration/local fault tests | **PASS** | 191 Python tests plus 33 Vitest frontend tests; fixture, gateway, store, adapters, regressions, CI scripts. |
| Local gateway with fixture adapters | **PASS** | Four-case endpoint flow, idempotency, budgets, traces, crash recovery and fault injection tested. |
| Local Ollama pair | **NOT RUN** | Adapters cover local chat normalisation and failure codes with mock HTTP. No real model study was executed. |
| Real 120-case CPU capture study | **NOT RUN** | Required for a full v1.0 promotion claim; missing evidence leaves promotion INCONCLUSIVE. |
| Optional Google Cloud profile | **NOT RUN** | No Terraform/cloud claim is made. |
| Shadow evaluation worker | **NOT RUN** | SHA-256 selection rule and tests exist; background shadow pipeline is not wired in this preview. |
| Studio usability target (4 of 5 readers / 60 s) | **UNTESTED** | A research target, not a measured result. |
| CI / Code Scanning / Protect Main | **PASS / ACTIVE** | CI, CodeQL and Pages green; Code Scanning 0 open alerts (one readiness stack-trace finding fixed); Protect Main requires Validate, Compare, Refresh, Frontend and CodeQL and blocked a deliberate R1 promotion PR (#3, closed without merge). |

## Four-case result

| Case | Task | R0 outcome | R1 outcome | Change | R0 cost | R1 cost |
| --- | --- | --- | --- | --- | ---: | ---: |
| I017 | invoice_due_v1 | useful (F, 9900 L3) | useful (F) | rescue in both | 500 | 500 |
| C014 | payment_days_v1 | useful (P, 30 L1) | wrong (F, 60 L2) | critical loss, harmful replacement | 100 | 500 |
| C021 | payment_days_v1 | wrong (P, 45 L2) | useful (F, 14 L1) | gain, gross rescue | 100 | 500 |
| I044 | invoice_due_v1 | abstain (both rejected) | abstain | unchanged | 500 | 500 |

Equal aggregate scores hide C014. Runtime validation passes C014's fallback
answer because L2 contains a real "60 days"; only the independent label knows
the question asked for the payment window. C014 alone is sufficient to BLOCK
even if the cost check is disabled. Disabling the trigger restores C014 and
loses C021, which is why the Studio presents the trade-off instead of a single
aggregate number.

## GitHub validation

- Workflows: `CI` (Validate, Compare, Refresh, Frontend), `CodeQL` (Python and
  JavaScript/TypeScript) and `Pages` all pass on `main`.
- CodeQL found one medium `py/stack-trace-exposure` in the readiness response.
  `Store.check_ready` now returns a generic storage detail; the alert is fixed
  and Code Scanning reports 0 open alerts.
- The **Protect Main** repository ruleset is active with no bypass actors. It
  requires an up-to-date PR, linear history, squash merges, resolved review
  threads and the five check contexts above.
- A negative-control PR changed `active_policy` from R0 to R1 without acceptance
  evidence. Git reported 5 of 5 required checks queued; after the gate ran,
  Compare and Validate failed and merging returned HTTP 405 ("3 of 5 required
  status checks have not succeeded: 2 failing"). The PR was closed unmerged.
- Unit tests pin baseline R0 explicitly, so a promotion branch is judged by the
  protected-base Compare gate rather than by accidental changes to test
  assumptions. The suite was also run with `active_policy: R1` in the working
  tree: 191 tests still pass, confirming the gate is isolated to Compare.
- The negative-control PR ran before that baseline-pinning change, so its
  Validate job failed on old R0-assuming tests. The merge guarantee is the same:
  no required-check set may be incomplete or failing.

## Reproduce

```bash
./scripts/replay.sh          # exit 1 is the expected BLOCK
.venv/bin/fv verify --bundle examples/four-cases   # exit 0 for faithful reproduction
```

The public Studio is built from the same report and precomputed scenarios:
<https://sergeyger.github.io/FallbackVerdict/>.

## Evidence boundaries

- All attempts in the four-case fixture finish inside the 30 s deadline; service
  times (40/65 ms), gateway overhead (4 ms) and simulated costs (100/400 µ$) are
  fixture inputs, not measurements.
- The bundle contains no labels or severity inside its captures. Labels live in
  a separate file and are never loaded by the fixture adapter.
- Passing checks are necessary but not sufficient for correctness; the report
  stores runtime checks and independent outcomes separately.
- A candidate policy may remain blocked while the software release is complete.
  This preview makes no real-model performance, cloud cost or usability claim.
