# FallbackVerdict

**Evaluate LLM fallback policies on the same requests. See which answers improved, which got worse, and what each change cost. Replay a blocked release locally without API keys.**

[![CI](https://github.com/SergeyGer/FallbackVerdict/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/SergeyGer/FallbackVerdict/actions/workflows/ci.yml)
[![CodeQL](https://github.com/SergeyGer/FallbackVerdict/actions/workflows/codeql.yml/badge.svg?branch=main)](https://github.com/SergeyGer/FallbackVerdict/actions/workflows/codeql.yml)
[![Pages](https://github.com/SergeyGer/FallbackVerdict/actions/workflows/pages.yml/badge.svg?branch=main)](https://github.com/SergeyGer/FallbackVerdict/actions/workflows/pages.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Status: preview](https://img.shields.io/badge/status-v1.0.0--preview.4-6b5b95.svg)](docs/preview4-acceptance-readiness.md)
[![Release: v1.0.0-preview.4](https://img.shields.io/badge/release-v1.0.0--preview.4-2f6f4e.svg)](https://github.com/SergeyGer/FallbackVerdict/releases/tag/v1.0.0-preview.4)

[![Open the interactive Studio](docs/assets/studio-home.png)](https://sergeyger.github.io/FallbackVerdict/)

> **Two models got two answers right out of four. Would you ship the change?**  
> The aggregate score says it is a tie. The candidate silently replaced a correct payment window with a real duration from the termination clause. **FallbackVerdict blocks it — and shows the regression test that would catch it next time.**

## The 2/4 problem

Both models return HTTP 200 and schema-valid JSON for every case. Equal totals hide the release decision:

| | R0 baseline | R1 candidate |
| --- | ---: | ---: |
| Useful answers | 2 / 4 | 2 / 4 |
| Wrong-served answers | 1 | 1 |
| Critical wrong cases | — | **C014** |
| Foreground cost* | 1,200 µ$ | 2,000 µ$ |
| Cost per useful answer* | 600 µ$ | 1,000 µ$ |
| Verdict | — | **BLOCK** |

\* Simulated microdollars in the authored fixture; all attempts finish on time. **No measured model performance is claimed.**

**C014 — two supported values with different meanings.** Payment is due in **30 days** on L1; termination notice is **60 days** on L2. The runtime check confirms that L2 contains a real duration and serves the fallback. Only the independent label knows the request asked for the payment window. That is a **critical regression**, even though both total scores are 2/4 and even though the fallback rescued C021.

**C021 — the gain that makes the trade-off real.** With the extra trigger enabled, C021 is fixed. Disable it and C014 is restored, but C021 is lost, cost falls from 2,000 to 1,200 µ$, and the release is still **INCONCLUSIVE** because the teaching fixture cannot supply promotion evidence. The Studio makes that choice explicit; it does not hide it in an aggregate.

![C014 case file in the FallbackVerdict Studio, highlighting the 30-day payment window against the 60-day termination notice](docs/assets/studio-c014.png)

*The C014 case file: L1 is the payment obligation; L2 is a runtime-valid distractor. Only the independent label can distinguish them.*

## Try it in one command

```bash
./scripts/replay.sh
```

No API key, GPU, cloud account, or model call. On first use the script bootstraps a local Python virtualenv from pinned dependencies, then replays the four authored pairs. **Exit code 1 is intentional** — it is the expected BLOCK. Windows PowerShell:

```powershell
.\scripts\replay.ps1
```

To inspect the exact evidence behind C014, verify the frozen bundle, or export the regression test:

```bash
.venv/bin/fv explain --bundle examples/four-cases --case C014
.venv/bin/fv verify --bundle examples/four-cases            # exit 0 when the BLOCK is faithfully reproduced
.venv/bin/fv export-test --bundle examples/four-cases --case C014 --out regressions
```

The generated test passes for R0 and fails for R1 until the harmful replacement is fixed.

**Live Studio:** [sergeyger.github.io/FallbackVerdict](https://sergeyger.github.io/FallbackVerdict/) — static, read-only, built from the same CLI report; no login, secrets, or provider endpoints.

## Final Acceptance & Comparative Evaluation (30 December 2026)

The approved one-time final R0/R1 study and the separate zero-LLM RULES_ONLY
extension on the frozen 144 cases are complete. The frozen R0/R1 verdict is
**BLOCK** (`EFFICIENCY_GATE`, `NO_BENEFIT`): R1 and R0 both achieved 120/120
useful, 0 wrong and 24/24 safety, but R1 used 133.3% of R0 CPU per useful
response and gave no useful gain; **R1 is not promoted, R0 remains active**.
RULES_ONLY achieved **120/120 useful, 0 wrong, 24/24 safety with 0 LLM calls,
4.42 ms CPU/useful and 9 ms p95**; no case was found where an LLM was justified
over rules-only. The R1 negative remains; no stable `v1.0.0`, no active-policy
change, no seed/corpus/raw-label publication. Full report:
[docs/final-acceptance-report.md](docs/final-acceptance-report.md) ([PR #14](https://github.com/SergeyGer/FallbackVerdict/pull/14)); summary:
[docs/evidence/final-acceptance/summary.json](docs/evidence/final-acceptance/summary.json);
human review (24 critical + 24 control) is pending before any stable decision.

## Preview.4 status (30 December 2026)

Preview.4 is the **Acceptance Readiness** stage: it closes the new security and
methodology gaps, prepares the private final acceptance artifacts, and does
**not** run the final model study. R0 remains active, R1 is not promoted, v2
stays in the opt-in study profile, and no stable `v1.0.0` is published. The
final 120+24 acceptance model run requires the owner's separate confirmation;
the pre-model commitment gate is in place and the final corpus/seed are private.

- **Security:** all 48 open secret-scanning alerts were individually verified as
  synthetic request_ids and closed as false positive; **0 open** secret-scanning,
  CodeQL and Dependabot alerts; scanning/push protection enabled; historical
  evidence and checksums unchanged; future live request IDs use `req-`. See
  [the audit](docs/evidence/security-alerts/README.md).
- **Rules-only baseline:** **48/48 useful, 0 wrong, 24/24 safety, 0 LLM calls,
  p95 20 ms, 350 ms CPU total** on the 72 development cases, versus R0 45,
  R1 43, P_ONLY 43, F_ONLY 39, transport-only 43, transport+schema 43. No model
  call was justified by correctness on that development set; rules-only is
  recommended there. R0 stays active by owner decision; the final acceptance
  plan records the final-corpus rules-only extension/limitation. See
  [readiness §2](docs/preview4-acceptance-readiness.md).
- **Gateway overhead (§13):** 100 warm-ups + 1000 timed requests/mode at
  concurrency 8 with 2 KiB inputs, 4 vCPU/8 GiB limit; validation p95 0.029 ms;
  gateway p95 75.052 ms online / 80.937 ms offline; 0 errors; worker online
  delivered 1100 events, offline left 1100 pending. See
  [the raw evidence](docs/evidence/gateway-overhead/preview4-20261230/).
- **Final acceptance preparation:** private 128-bit seed, closed 144-case corpus
  (120 answerable + 24 safety, 24 critical), commitment and pre-model
  verification gate. The commitment (`docs/acceptance-commitment.json`) binds
  models, prompts, config, host, code, thresholds and labels; **no final model
  call has run**. See [the final plan](docs/preview4-acceptance-plan.md).
- **Independent review:** two separate independent **automated** reviewers
  checked all 144 labels (144 agree / 0 disagree, both approved). This is not a
  human independent review and is recorded truthfully
  (`human_reviewer_count: 0`); the owner must decide whether a human review is
  additionally required before stable. See
  [the review record](docs/acceptance-review.json) and
  [protocol](docs/preview4-acceptance-review-protocol.md).
- **Public demo:** a 60-second captioned video with C014, the real CPU study,
  the policy comparison, PR #9's block and the confirmed revert to R0:
  [video](docs/assets/demo/fallbackverdict-preview4-demo.mp4) and
  [storyboard](docs/assets/demo/README.md). PR #9 remains open and unmerged.
- **M3/M4:** final acceptance is not run (M3 partial); the video and rollback
  evidence are complete (M4); cloud/shadow/usability remains a separate optional
  track. No paid API or cloud resource was used; no GitHub rule was weakened.

## Preview.3 status (historical, 29 December 2026)

Preview.3 addresses the independent review of preview.2's measurements,
precheck and sampling. The full development study (48 answerable + 24 legacy
safety controls, 144 direct P/F captures and 144 live R0/R1 requests) is
measured on the local CPU host with the frozen pair, improved prompts and
128-token cap. The default active `config/routes.yaml` keeps the protected v1
prompts; the v2 study profile is opt-in. The final 120-answerable + 24-safety
acceptance split remains **NOT RUN**; no stable `v1.0.0`, no R1 activation and no
promotion PASS is claimed.

- [Preview.3 review response](docs/preview3-review-response.md) - finding-by-finding
  decisions, tests and original/new safety cases.
- [Preview.3 development report](docs/preview3-development-report.md) - measured
  full run, baseline ladder, R1 route analysis and limitations.
- [Preview.3 acceptance plan](docs/preview3-acceptance-plan.md) - independent
  template families, fresh 24 safety controls, seed/freeze procedure and
  explicit non-actions.
- [CPU study methodology](docs/cpu-study-methodology.md) - updated schema `1.1`
  metrics, provenance, trace verification and run isolation.
- [Permanent PR #9 / PR #8 / Actions evidence](docs/evidence/github-actions/README.md)
  - preserved trusted-compare artifacts, logs, current settings and explicit
  settings-history/self-attestation limitations.

The preview.2 smoke pilot and its BLOCK report remain untouched and reproducible
at tag `v1.0.0-preview.2`. Preview.3 changes the metric schema, precheck rules
and acceptance templates; it does not rewrite old evidence.

## Review response in preview.2

The independent review of preview.1 found four priority P0 issues and five P1
issues. Preview.2 addresses all of them without weakening acceptance criteria:

- Missing captures no longer hide an established critical or safety violation;
  the report still blocks and lists every omission. Full-sample numerical floors
  apply only to a complete run.
- Promotion requires a measured CPU/live study. Synthetic summaries, zero CPU,
  missing latency and absent study metadata cannot pass; boundary arithmetic and
  missing-versus-zero handling are covered by tests. Invalid study packages exit
  with code 3.
- The trusted Compare job runs from the protected base with the base evaluator,
  labels, thresholds and evidence. Only candidate configuration/prompt data is
  extracted as data; candidate code is not executed. The four-case control is
  checked separately and reports are uploaded on failure.
- Persistence time counts toward the deadline. A late commit returns 504 without
  choices, a consistent trace/event, and an idempotent 504 replay without a
  second provider call.
- The scorer checks exact types before equality, response bodies expire after
  24 hours independently of 7-day traces, and outbox events survive request
  deletion, quarantine after five failures and can be requeued by the operator.
- Windows portability patches and Windows CI at Python 3.11 and 3.12 are in
  place; generated OpenAPI, Studio and regression files use LF line endings.

The final 120-case acceptance study remains **NOT RUN** and no PASS is claimed.
The preview.2 development smoke pilot with its 144-attempt capture matrix and
documented 15-case live subset is preserved as **BLOCK** on
`SAFETY_CONTROL_VIOLATION`; preview.3's full development run is separate tuning
evidence. See the
[preview.2 compliance report](docs/compliance-report-preview2.md),
[preview.3 review response](docs/preview3-review-response.md),
[preview.3 development report](docs/preview3-development-report.md),
[CPU study methodology](docs/cpu-study-methodology.md) and
[release evidence](docs/release-evidence.md).

## What is in the box

| Surface | What it does |
| --- | --- |
| **Replay CLI** | Independent evaluator, runtime checks, policy interpreter, evidence checksums, `explain`, `verify`, `export-test`, and the reviewed four-case acceptance bundle. |
| **Local gateway** | Bounded, non-streaming OpenAI-style subset on `POST /v1/chat/completions`; bearer auth, idempotency, budgets, deadlines, circuit breaker, redacted traces, SQLite WAL, outbox, crash recovery. Fixture and opt-in Ollama / remote adapters. |
| **Evaluation Studio** | React + TypeScript + Vite review interface: release decision, changed answers, trace inspector, precomputed policy scenarios and versioned evidence downloads. |
| **Release gates** | Runtime check ≠ correctness; critical regressions block; measured CPU/live evidence is required for promotion; missing cells preserve proven violations; protected-base comparison and sensitive-change attestation. |
| **Operator assets** | OpenAPI 3.1 schema, Docker Compose stack with `restart: "no"`, an on-demand systemd unit with no boot target, rollback runbook, threat model, cost model and ADRs. |

Technical details live in the **[GitHub Wiki](https://github.com/SergeyGer/FallbackVerdict/wiki)**. This README is the front door, not the manual.

## Architecture at a glance

```mermaid
flowchart LR
    R[Client request] --> A{Admit:<br/>auth, idempotency,<br/>input precheck}
    A -->|contract violated| X[422 ABSTAIN]
    A -->|valid| P[P: runtime check]
    P -->|valid, no soft trigger| S1[Serve primary]
    P -->|recoverable failure| F[F: runtime check]
    P -->|soft trigger| F
    F -->|valid| S2[Serve fallback]
    F -->|ordinary failure<br/>and P still valid| S1
    F -->|explicit abstain / safety stop / verifier outage| X2[No answer<br/>never restore P]
    P -->|explicit abstain / safety stop| X2
    F -->|both rejected| X3[422 CHECK_FAILED]
    A -.-> Q[(SQLite WAL<br/>attempts · reservations · outbox)]
    S1 --> C[Commit state + event<br/>then respond]
    S2 --> C
```

The router reaches inside the label boundary only after the response is served: **checks may pass while independent scoring fails**. The fixture adapter never loads `labels.json`. The independent scorer does not import routing checks. See [Architecture](https://github.com/SergeyGer/FallbackVerdict/wiki/Architecture) and [Task contracts and scoring](https://github.com/SergeyGer/FallbackVerdict/wiki/Task-Contracts-and-Scoring).

## Quick start

### Offline replay

```bash
git clone https://github.com/SergeyGer/FallbackVerdict.git
cd FallbackVerdict
./scripts/replay.sh                 # expected exit 1: BLOCK
.venv/bin/fv verify --bundle examples/four-cases   # exit 0: expected report reproduced
```

Requirements: Python 3.11+ (240 tests verified on Linux 3.11/3.12 and Windows 3.11/3.12) and network access only for the first dependency install. The acceptance companion also runs with the standard library alone:

```bash
python FallbackVerdict_Acceptance_Example.py --self-test
```

### Local gateway

```bash
cp .env.example .env
# replace both placeholders with random values of at least 16 characters
.venv/bin/fv serve
```

The gateway binds `127.0.0.1:8080` by default. `GET /health/live`, `GET /health/ready`, `GET /v1/traces/{id}`, and the exact request/response subset are documented in the [Gateway API Wiki](https://github.com/SergeyGer/FallbackVerdict/wiki/Gateway-API) and [OpenAPI schema](schemas/gateway.openapi.yaml). The default `config/routes.yaml` uses the offline fixture adapters; `config/routes.ollama.yaml` is the opt-in local model profile.

Outbox delivery is bounded: after five failures an event is quarantined and is not
automatically retried. `fv outbox` lists quarantined events and
`fv outbox --requeue <EVENT_ID>` re-queues one with the same `event_id`; see the
[Operations Wiki](https://github.com/SergeyGer/FallbackVerdict/wiki/Operations-and-Rollback).

### Studio

```bash
cd frontend
npm ci
npm run dev       # local dev server
npm run build     # static build used by GitHub Pages
```

### Docker Compose

```bash
cp .env.example .env
# set FV_API_TOKEN and FV_OPERATOR_TOKEN
docker compose up -d --build
docker compose down
```

**Services never start automatically after a reboot.** Every service in `docker-compose.yml` uses `restart: "no"`; the optional systemd unit has no `[Install]` section and cannot be boot-enabled. Start them explicitly when you need them. The optional Ollama service is behind the `local-models` profile. See [Operations and rollback](https://github.com/SergeyGer/FallbackVerdict/wiki/Operations-and-Rollback).

## Verification, CI and protection

| Check | Purpose |
| --- | --- |
| **Validate** | Acceptance self-test, frozen bundle checksums, generated OpenAPI/Studio drift, lint, 240 Python tests. |
| **Compare** | Protected-base control BLOCK, candidate promotion decision and JSON reports; uploads reports even when the gate fails. |
| **Refresh** | Fails when prompts, model snapshots or policy settings drift from frozen captures; a reviewed refresh is required. |
| **Frontend** | Installs pinned npm dependencies, runs `npm audit` and Studio tests, and builds the static site. |
| **Sensitive** | Protected-base trust check: evaluator, thresholds, evidence, tests or workflow changes need the owner `sensitive-reviewed` attestation. |
| **Windows (3.11 / 3.12)** | Repeats Python, CLI, evidence, lint, pytest and the Studio build on Windows with pinned versions. |
| **CodeQL** | Code Scanning for Python and TypeScript/JavaScript (also scheduled weekly). |

The `main` branch is protected by a **Repository Ruleset** named **Protect Main**: pull requests are required, force pushes and deletions are blocked, and all required status checks must pass on an up-to-date branch before merge. The protected-base `Compare` job uses the base evaluator, labels and thresholds; `Sensitive` uses an owner attestation because this repository has one maintainer. See [CI, Code Scanning and Rulesets](https://github.com/SergeyGer/FallbackVerdict/wiki/CI-Code-Scanning-and-Rulesets).

Secrets are never committed: `.git-token`, `.env`, local SQLite files and build output are ignored. CodeQL, secret scanning/push protection, Dependabot, read-only workflow permissions and the protected-base trusted gate are configured for the public repository. After preview.4's audit, 48 historical alerts are closed as false positive; 0 secret-scanning, 0 CodeQL and 0 Dependabot alerts are open. See [the security audit](docs/evidence/security-alerts/README.md). GitHub's default `pull_request_target` block for public repositories is handled by the repository Actions policy `Allow protected-base trusted gate`, scoped to `.github/workflows/trusted.yml`; the workflow checks out only the base and treats candidate configuration as data. [Code Scanning](https://github.com/SergeyGer/FallbackVerdict/security/code-scanning) currently shows **0 open alerts**; one readiness stack-trace finding was fixed before the first release. Security details and residual risks are in the [Threat model](docs/threat-model.md).

## Current status

| Profile | Status |
| --- | --- |
| Four-case offline acceptance replay | **BLOCK reproduced** (R0 2/4, R1 2/4; C014 critical; cost +66.7%) |
| Python unit/integration/fault tests | **PASS** — 301 tests in CI; Linux 3.11/3.12 and Windows 3.11/3.12 |
| Frontend tests (33) and static build | **PASS** in CI; deployed to GitHub Pages |
| GitHub CI, Code Scanning and Protect Main | **ACTIVE** — CI, CodeQL and Pages green; 0 open Code Scanning alerts; trusted Compare, Sensitive and Windows required checks block merges on PRs |
| Gateway with fixture adapters | **PASS** — idempotency, budgets, deadlines, traces, crash recovery and fault injection tested |
| Development CPU smoke pilot (preview.2) | **RUN / BLOCK** — historical; complete 144-attempt capture matrix plus a 15-case live subset with qwen2.5 0.5b/1.5b; forbidden serves on SAF-P-23/24; not acceptance evidence |
| Full development CPU study (preview.3) | **RUN / INCONCLUSIVE** — 144 captures + 144 live R0/R1, safety 24/24 both; R0 45 vs R1 43; R1 not promoted |
| Rules-only baseline (preview.4) | **RUN** — 48/48 useful, 0 wrong, 24/24 safety, 0 LLM calls; R0/R1/P/F/T/S reference measured |
| Gateway overhead (§13, preview.4) | **PASS** — validation p95 0.029 ms; gateway p95 75.052 ms online / 80.937 ms offline; 0 errors; worker on/off verified |
| Final acceptance R0/R1 + RULES_ONLY (preview.4 code) | **RUN — BLOCK for R1** (`EFFICIENCY_GATE`, `NO_BENEFIT`); R0 120/120, R1 120/120, RULES_ONLY 120/120, 0 wrong, 24/24 safety; RULES_ONLY 0 LLM calls, 4.42 ms CPU/useful; R1 not promoted; no stable |
| Final 120+24 acceptance corpus and model captures | **PREPARED, NOT RUN** — private seed/corpus/commitment/review ready; final model run requires owner confirmation; no final corpus publication |
| Local Ollama acceptance pair | **RUN IN PREVIEW.3 DEVELOPMENT; FINAL NOT RUN** — P 1.5B / F 3B measured on development; final acceptance not started |
| 48 secret-scanning alerts | **RESOLVED FALSE POSITIVE** — 0 open secret-scanning, 0 CodeQL, 0 Dependabot; scanning/push protection enabled |
| One-minute public demo | **READY** — 60 s captioned video, C014/CPU/policy comparison/PR #9 block/rollback |
| Optional Google Cloud profile | **NOT RUN** — no Terraform or cloud claim is included |
| Shadow evaluation worker | **NOT RUN** — sampling rule is implemented/tested; the background pipeline is not wired |
| Studio usability target (4 of 5 readers in 60 s) | **UNTESTED** — a research target, not a measured result |

The candidate being blocked does not mean the software is broken. A reproducible negative result is a valid deliverable. A complete v1.0 promotion still requires the real model study and acceptance evidence. Full details: [Release evidence and status](https://github.com/SergeyGer/FallbackVerdict/wiki/Release-Evidence-and-Status).

## Repository map

```text
backend/fallback_verdict/   gateway, contracts, routing, adapters, SQLite store, outbox worker
eval/fallback_verdict_eval/ replay, independent scorer, regression export, CI gates, Studio data, CLI
                            corpus generation, measured study gates/builder, protected-base promotion
config/                     routing policies, model aliases, prompts, egress rules
schemas/                    task output schemas, label schema, generated OpenAPI 3.1
examples/four-cases/        frozen authored evidence bundle with checksums and expected report
examples/study/             development pilot/studies, baseline ladders and rules-only baseline; final acceptance corpus is private and not in the repository
FallbackVerdict_Acceptance_Example.py   dependency-free acceptance companion
regressions/C014/           generated self-contained regression fixture and pytest
frontend/                   React + TypeScript + Vite Studio and committed static data
tests/                      contracts, scorer, replay, gateway, store, adapters, CI, OpenAPI
docs/adr/                   decision records; cost model, licences, threat model, rollback, evidence
deploy/systemd/             optional on-demand unit (not boot-enabled)
scripts/                    replay/bootstrap, four-case builder, trusted comparison, sensitive check, CPU study runner
wiki/                       source for the technical GitHub Wiki
```

## Documentation

| Read | For |
| --- | --- |
| [Architecture](https://github.com/SergeyGer/FallbackVerdict/wiki/Architecture) | Components, request lifecycle, storage boundaries, deployment profiles |
| [Task contracts and scoring](https://github.com/SergeyGer/FallbackVerdict/wiki/Task-Contracts-and-Scoring) | Input grammar, runtime checks vs independent labels, extension contract |
| [Gateway API](https://github.com/SergeyGer/FallbackVerdict/wiki/Gateway-API) | Exact OpenAI-style subset, auth, idempotency, typed failures, trace reads |
| [Routing, budgets and deadlines](https://github.com/SergeyGer/FallbackVerdict/wiki/Routing-Budgets-and-Deadlines) | Decision order, timing model, reservations, capacity, circuit, recovery |
| [Evidence bundle and CLI](https://github.com/SergeyGer/FallbackVerdict/wiki/Evidence-Bundle-and-CLI) | Bundle schema, checksums, commands, exit codes, regression export |
| [Evaluation methodology](https://github.com/SergeyGer/FallbackVerdict/wiki/Evaluation-Methodology) | Metrics, paired comparison, release gates, verdict precedence |
| [Security, privacy and threat model](https://github.com/SergeyGer/FallbackVerdict/wiki/Security-Privacy-and-Threat-Model) | Assets, egress, redaction, tokens, residual risks |
| [Operations and rollback](https://github.com/SergeyGer/FallbackVerdict/wiki/Operations-and-Rollback) | Keys, backups, restoring the baseline, no-autostart services |
| [CI, Code Scanning and Rulesets](https://github.com/SergeyGer/FallbackVerdict/wiki/CI-Code-Scanning-and-Rulesets) | Workflows, required checks, ruleset, Dependabot, fork safety |
| [Development and contributing](https://github.com/SergeyGer/FallbackVerdict/wiki/Development-and-Contributing) | Multi-laptop setup, test commands, adding a task, evidence rules |
| [Release evidence and status](https://github.com/SergeyGer/FallbackVerdict/wiki/Release-Evidence-and-Status) | Profile-by-profile results, the development smoke pilot and preview limits |
| [CPU study methodology](docs/cpu-study-methodology.md) · [Preview.2 review response](docs/compliance-report-preview2.md) | Splits, capture/live protocol, exact gates, development smoke pilot and finding-by-finding evidence |
| [Decision records](https://github.com/SergeyGer/FallbackVerdict/wiki/Decision-Records) · [Glossary](https://github.com/SergeyGer/FallbackVerdict/wiki/Glossary) | Why the boundaries are where they are; terms such as check, label, R0/R1 |

## Contributing

Developers work from different laptops; nothing depends on a maintainer's local
path. Python and npm versions are pinned, Docker Compose is optional, and the
offline demo needs no credentials. Start with [CONTRIBUTING.md](CONTRIBUTING.md)
and the [Development Wiki](https://github.com/SergeyGer/FallbackVerdict/wiki/Development-and-Contributing). Security reports follow [SECURITY.md](SECURITY.md); never paste tokens or customer data into an issue.

## Licence

Apache License 2.0 — see [LICENSE](LICENSE). The fixture is synthetic. No model weights are included or redistributed.
