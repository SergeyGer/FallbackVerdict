# Release evidence and status

**Version:** 1.0.0 preview · **Specification:** v1.0 (28 December 2026) ·
**Harness:** 1.0.0 · **Runtime:** CI Python 3.12; Python 3.11 also passes the 191 tests; Node 22 Studio

| | Policy | Snapshot digest |
| --- | --- | --- |
| Baseline | R0 | `9638d1a31eb26f0253b3176c19fb0f6c824abab7ddd876e0553ba8c61b2a07b9` |
| Candidate | R1 | `39053d3a33b2c0378fde144423d5589e8d2a187b5f32ec11604d1ef05b9400ef` |

## Status by profile

| Profile | Status | What was observed |
| --- | --- | --- |
| Four-case offline acceptance replay | **BLOCK reproduced** | `fv verify` exits 0; `replay` exits 1. 2/4 useful for both; gains C021, losses C014; cost 1,200 vs 2,000 µ$; critical C014; cost +66.7%. |
| Python tests | **PASS** | 191 tests in the repository suite covering contracts, scorer, replay, bundle integrity, CLI, gateway, faults T01–T07, store races, adapters, CI gates, OpenAPI and the pinned OpenAI client. |
| Frontend tests/build | **PASS** | CI `Frontend` job: pinned `npm ci`, `npm audit`, 33 Vitest tests and Vite 8 production build. |
| Local gateway with fixture adapters | **PASS** | End-to-end requests, idempotency, precheck abstention, safety stop, budgets, deadline, traces, recovery, outbox and redaction tested. |
| Local Ollama pair | **NOT RUN** | Adapters implemented and tested against mock HTTP. No real model weights or captures were run. |
| Random/frozen 120-case acceptance study | **NOT RUN** | No real CPU captures, paired bootstrap result or promotion PASS. The gates and bootstrap code exist and are unit-tested. |
| Safety-control corpus (24) | **NOT RUN** | Runtime and path controls are tested; the formal 24-case corpus is not present. |
| Optional Google Cloud profile | **NOT RUN** | Terraform/PubSub/BigQuery/Firestore are not included. No cloud claim. |
| Shadow worker pipeline | **NOT RUN** | Selection rule and tests only; foreground path does not enqueue shadow jobs. |
| Studio usability target (4 of 5 in 60 s) | **UNTESTED** | Research target; no timed reader study was performed. |
| CI, CodeQL, Pages, Protect Main | **PASS / ACTIVE** | CI, CodeQL and Pages green; Code Scanning 0 open alerts; Protect Main requires Validate, Compare, Refresh, Frontend and CodeQL and blocked a deliberate R1 promotion PR (#3, closed). |

Software release status: **PREVIEW**. The candidate may remain blocked; a blocked
policy is not a software failure. A complete v1.0 promotion claim is unavailable
until real captures and a full acceptance run exist.

## Four-case results

| Case | Task | R0 outcome | R1 outcome | Change | R0 cost µ$ | R1 cost µ$ |
| --- | --- | --- | --- | --- | ---: | ---: |
| I017 | invoice_due_v1 | useful (F, 9900 L3) | useful (F) | rescue in both | 500 | 500 |
| C014 | payment_days_v1 | useful (P, 30 L1) | wrong (F, 60 L2) | critical loss; harmful replacement | 100 | 500 |
| C021 | payment_days_v1 | wrong (P, 45 L2) | useful (F, 14 L1) | gain; gross rescue | 100 | 500 |
| I044 | invoice_due_v1 | abstain (both rejected) | abstain | unchanged | 500 | 500 |

Aggregate metrics: R0 2/4 useful, 1 wrong, 1 abstain, 1,200 µ$, 600 µ$/useful,
2 fallback calls, 1 gross rescue, 0 harmful replacements. R1 2/4 useful, 1 wrong,
1 abstain, 2,000 µ$, 1,000 µ$/useful, 4 fallback calls, 2 gross rescues, 1 harmful
replacement.

Reasons: `CRITICAL_WRONG/C014`, `COST_INCREASE_OVER_10_PERCENT`. Incomplete:
`PROMOTION_EVIDENCE_REQUIRED` (the fixture is not a promotion run).

### Control and scenarios

- Disabling the soft trigger restores C014 (`wrong → useful`) and loses C021
  (`useful → wrong`); verdict INCONCLUSIVE, cost 1,200 µ$.
- Limiting the candidate to one attempt leaves 1/4 useful, cost 400 µ$:
  C014 restored; I017 and C021 lost.
- Shortening the deadline to 1,100 ms gives the same 1/4 useful, 400 µ$ outcome:
  F cannot start below the 2,000 ms fallback minimum after reserve.
- None reaches PASS; each reason is shown in the Studio and the CLI report.

## What is implemented

- M1 replay: two task contracts, four authored pairs, independent evaluator,
  policy interpreter, regression export, evidence checksums, CLI.
- M2 gateway: local API, fixture and opt-in Ollama/remote adapters, reservations,
  outbox, privacy/egress rules, redacted traces, crash recovery; T01–T07 fault
  tests with fixture adapters and mock HTTP.
- M3 evidence tooling: frozen bundle, deterministic reports, CI gates, SHA-256
  checksums, expected-report verification, prompt/policy drift check, OpenAPI
  and Studio artifact checks, regression generation. Missing: real CPU captures
  and the 120-case corpus.
- M4 review: React + TypeScript + Vite Studio, static GitHub Pages build,
  versioned downloads, README, Wiki, walkthrough assets, no-autostart Compose
  services and on-demand systemd unit.
- Optional Terraform/cloud and shadow pipeline are not present.

## Reproduce

```bash
./scripts/replay.sh
.venv/bin/fv verify --bundle examples/four-cases       # exit 0
.venv/bin/fv replay --bundle examples/four-cases       # exit 1, expected BLOCK
```

Public Studio: <https://sergeyger.github.io/FallbackVerdict/>.

## Evidence boundaries

- Four authored teaching cases, not a measured holdout.
- Service times (40/65 ms), gateway overhead (4 ms), validation (1 ms) and costs
  (100/400 µ$) are fixture inputs, not measurements.
- All attempts finish inside the 30 s deadline in the fixture; the offline clock
  is deterministic.
- The fixture adapter cannot read labels; captures are separate from labels.
- A fixture BLOCK demonstrates the gate and reproducibility, not model quality.
- No cloud, license, usability or production-approval claim is implied.

The full narrative and tables are also in
[`docs/release-evidence.md`](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/release-evidence.md).
