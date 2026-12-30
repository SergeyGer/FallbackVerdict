# FallbackVerdict Wiki

**Evaluate LLM fallback policies on the same requests. See which answers improved, which got worse, and what each change cost.**

FallbackVerdict is a reproducible release gate for routing changes. It replays a
baseline and a candidate policy on the same frozen captures, shows every changed
answer, separates a runtime safety check from independent correctness, and turns
a damaging case into a regression test.

**Current preview release:** [v1.0.0-preview.4](https://github.com/SergeyGer/FallbackVerdict/releases/tag/v1.0.0-preview.4) · **Live Studio:** [sergeyger.github.io/FallbackVerdict](https://sergeyger.github.io/FallbackVerdict/)

[![FallbackVerdict Studio showing BLOCK and the C014 critical blocker](https://raw.githubusercontent.com/SergeyGer/FallbackVerdict/main/docs/assets/studio-home.png)](https://sergeyger.github.io/FallbackVerdict/)

> **Release status: v1.0.0 preview.4 (not stable) — final acceptance run.** The
> approved one-time final R0/R1 study and the separate zero-LLM RULES_ONLY
> extension are complete. Frozen R0/R1 verdict **BLOCK** (`EFFICIENCY_GATE`,
> `NO_BENEFIT`): R0 and R1 each 120/120 useful, 0 wrong, 24/24 safety; R1 CPU
> 133.3% of R0 and no useful gain; **R1 not promoted, R0 active**. RULES_ONLY
> achieved **120/120 useful, 0 wrong, 24/24 safety, 0 LLM calls, 4.42 ms
> CPU/useful, 9 ms p95**; no case justified an LLM over rules-only. **No stable
> v1.0.0; independent human review of 24 critical + 24 control cases is pending;
> no seed/corpus/raw labels published.** See the
> [final acceptance report](Final-Acceptance-Report),
> [release evidence and status](Release-Evidence-and-Status) and
> [preview.4 acceptance readiness](Preview-4-Acceptance-Readiness). Do not read
> fixture green or development evidence as a promotion claim.

## Start here

| Page | What it answers |
| --- | --- |
| [Architecture](Architecture) | How the gateway, policy engine, store, worker, CLI and Studio fit together |
| [Task contracts and scoring](Task-Contracts-and-Scoring) | What counts as a valid response, what counts as correct, and why they are different |
| [Gateway API](Gateway-API) | Exact OpenAI-style subset, auth, idempotency, headers, errors and traces |
| [Routing, budgets and deadlines](Routing-Budgets-and-Deadlines) | Decision order, fallback eligibility, timing model, atomic reservations, recovery |
| [Evidence bundle and CLI](Evidence-Bundle-and-CLI) | Frozen bundle layout, checksums, commands and regression export |
| [Evaluation methodology](Evaluation-Methodology) | Metrics, gates, verdict precedence and the 120-case study protocol |
| [Security, privacy and threat model](Security-Privacy-and-Threat-Model) | Trust boundaries, redaction, egress, secrets and residual risk |
| [Operations and rollback](Operations-and-Rollback) | Keys, restore, rollback, data retention and no-autostart services |
| [CI, Code Scanning and Rulesets](CI-Code-Scanning-and-Rulesets) | Required checks, protected-base Compare, sensitive attestation, CodeQL, Dependabot, branch protection |
| [Development and contributing](Development-and-Contributing) | Multi-laptop setup, tests, generated artifacts, adding a task |
| [Release evidence and status](Release-Evidence-and-Status) | Profile-by-profile results, the full development run, baseline ladder, preview.2 pilot and explicit gaps |
| [Final acceptance report](Final-Acceptance-Report) | Final R0/R1 BLOCK, RULES_ONLY 120/120, LLM-justified cases, uncertainty, review/human-review status and release proposal |
| [CPU study methodology](CPU-Study-Methodology) · [Preview.3 review response](Preview-3-Review-Response) · [Preview.3 development report](Preview-3-Development-Report) · [Preview.3 acceptance plan](Acceptance-Plan) | Splits, capture/live protocol, exact gates, findings, measured run and final-data freeze procedure |
| [Decision records](Decision-Records) · [Glossary](Glossary) | Why the boundaries are where they are; terms in one place |

## Reproduce the decision

```bash
git clone https://github.com/SergeyGer/FallbackVerdict.git
cd FallbackVerdict
./scripts/replay.sh
```

- Exit `1`: the expected **BLOCK** was reproduced.
- `fv verify --bundle examples/four-cases` exit `0`: checksums and the expected
  report were faithfully reproduced.
- `fv explain --bundle examples/four-cases --case C014` shows the runtime
  `PASS` on both answers and the independent failure on F.
- `fv export-test --bundle examples/four-cases --case C014 --out regressions`
  creates a test that passes for R0 and fails for R1.

No API key, GPU, cloud account or provider call is needed. Service times, prices
and latency are fixture inputs; this is not a measurement study.

## The release story

| Policy | Useful | Wrong served | Cost (µ$) | Cost / useful | Fallback calls |
| --- | ---: | ---: | ---: | ---: | ---: |
| R0 baseline | 2 / 4 | 1 | 1,200 | 600 | 2 |
| R1 candidate | 2 / 4 | 1 | 2,000 | 1,000 | 4 |

R1 fixes C021 and breaks C014. C014 is a **critical regression** because L2
contains a real 60-day termination notice while the question asks for the
30-day payment window. Runtime validation cannot know that obligation; the
independent label can. R1 also raises cost per useful answer by 66.7%. Either
finding is enough to BLOCK; both are displayed.

## Repository at a glance

```text
backend/fallback_verdict/       gateway, contracts, routing, adapters, SQLite store, worker
eval/fallback_verdict_eval/     replay, scorer, gates, regression export, Studio data, CLI
config/                         R0/R1 policies, aliases, prompts, egress allowlists
schemas/                        task/label JSON Schemas and generated OpenAPI
examples/four-cases/            frozen four-case bundle with checksums and expected report
frontend/                       React + TypeScript + Vite Studio
tests/                          240 Python tests across the boundary and fault matrix
examples/study/                 development smoke pilot (capture matrix + live subset)
docs/adr/                       decision records and operational reference documents
deploy/systemd/                 optional on-demand unit with no boot target
wiki/                           this documentation source
```

Technical source of truth: the
[repository](https://github.com/SergeyGer/FallbackVerdict) and the
[OpenAPI schema](https://github.com/SergeyGer/FallbackVerdict/blob/main/schemas/gateway.openapi.yaml).

## What this preview deliberately does not claim

- No measured performance of any model, prompt or host.
- No completion of the 120-case acceptance study or the 24 safety controls.
- No cloud deployment, cost or latency claim.
- No usability result for the 60-second review target.
- No background shadow evaluation pipeline; only the sampling rule and its
  tests exist.
- No exactly-once provider billing guarantee across a crash or network failure.

Those are release criteria, not marketing footnotes. See
[Release evidence and status](Release-Evidence-and-Status).


## Preview.4 — Acceptance Readiness

- [Preview.4 acceptance readiness](Preview-4-Acceptance-Readiness)
- [Preview.4 final acceptance plan](Preview-4-Acceptance-Plan)
- [Preview.4 compliance report](Compliance-Report-Preview-4)
- [Security alerts audit](Security-Alerts-Audit)
- [Gateway overhead §13](Gateway-Overhead-Preview-4)
- [Preview.4 demo video and storyboard](Preview-4-Demo)
- [Preview.4 review protocol](Preview-4-Review-Protocol)
