# FallbackVerdict

**Evaluate LLM fallback policies on the same requests. See which answers improved, which got worse, and what each change cost. Replay a blocked release locally without API keys.**

[![CI](https://github.com/SergeyGer/FallbackVerdict/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/SergeyGer/FallbackVerdict/actions/workflows/ci.yml)
[![CodeQL](https://github.com/SergeyGer/FallbackVerdict/actions/workflows/codeql.yml/badge.svg?branch=main)](https://github.com/SergeyGer/FallbackVerdict/actions/workflows/codeql.yml)
[![Pages](https://github.com/SergeyGer/FallbackVerdict/actions/workflows/pages.yml/badge.svg?branch=main)](https://github.com/SergeyGer/FallbackVerdict/actions/workflows/pages.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Status: preview](https://img.shields.io/badge/status-v1.0.0--preview-6b5b95.svg)](docs/release-evidence.md)
[![Release: v1.0.0-preview.1](https://img.shields.io/badge/release-v1.0.0--preview.1-2f6f4e.svg)](https://github.com/SergeyGer/FallbackVerdict/releases/tag/v1.0.0-preview.1)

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

## What is in the box

| Surface | What it does |
| --- | --- |
| **Replay CLI** | Independent evaluator, runtime checks, policy interpreter, evidence checksums, `explain`, `verify`, `export-test`, and the reviewed four-case acceptance bundle. |
| **Local gateway** | Bounded, non-streaming OpenAI-style subset on `POST /v1/chat/completions`; bearer auth, idempotency, budgets, deadlines, circuit breaker, redacted traces, SQLite WAL, outbox, crash recovery. Fixture and opt-in Ollama / remote adapters. |
| **Evaluation Studio** | React + TypeScript + Vite review interface: release decision, changed answers, trace inspector, precomputed policy scenarios and versioned evidence downloads. |
| **Release gates** | Runtime check ≠ correctness; critical regressions block; cost and safety gates; fixture vs promotion evidence; required PR checks for validation, comparison, evidence freshness, frontend, and CodeQL. |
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

Requirements: Python 3.11+ (191 tests verified on 3.11 and 3.12) and network access only for the first dependency install. The acceptance companion also runs with the standard library alone:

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
| **Validate** | Acceptance self-test, frozen bundle checksums, generated OpenAPI/Studio drift, lint, 191 Python tests. |
| **Compare** | Reproduces the expected BLOCK, publishes the Markdown summary and JSON report, and enforces the protected-base promotion gate. |
| **Refresh** | Fails when prompts, model snapshots or policy settings drift from frozen captures; a reviewed refresh is required. |
| **Frontend** | Installs pinned npm dependencies, runs `npm audit` and Studio tests, and builds the static site. |
| **CodeQL** | Code Scanning for Python and TypeScript/JavaScript (also scheduled weekly). |

The `main` branch is protected by a **Repository Ruleset** named **Protect Main**: pull requests are required, force pushes and deletions are blocked, and all required status checks must pass on an up-to-date branch before merge. See [CI, Code Scanning and Rulesets](https://github.com/SergeyGer/FallbackVerdict/wiki/CI-Code-Scanning-and-Rulesets).

Secrets are never committed: `.git-token`, `.env`, local SQLite files and build output are ignored. CodeQL, secret scanning/push protection, Dependabot and read-only workflow permissions are configured for the public repository. [Code Scanning](https://github.com/SergeyGer/FallbackVerdict/security/code-scanning) currently shows **0 open alerts**; one readiness stack-trace finding was fixed before the first release. Security details and residual risks are in the [Threat model](docs/threat-model.md).

## Current status

| Profile | Status |
| --- | --- |
| Four-case offline acceptance replay | **BLOCK reproduced** (R0 2/4, R1 2/4; C014 critical; cost +66.7%) |
| Python unit/integration/fault tests | **PASS** — 191 tests locally; CI green |
| Frontend tests (33) and static build | **PASS** in CI; deployed to GitHub Pages |
| GitHub CI, Code Scanning and Protect Main | **ACTIVE** — CI, CodeQL and Pages green; 0 open Code Scanning alerts; required checks block merges on PRs |
| Gateway with fixture adapters | **PASS** — idempotency, budgets, deadlines, traces, crash recovery and fault injection tested |
| Local Ollama pair | **NOT RUN** — adapters are implemented and mock-tested; no real model study was executed |
| 120-case acceptance corpus and real CPU captures | **NOT RUN** — required for a full promotion claim; this is a preview |
| Optional Google Cloud profile | **NOT RUN** — no Terraform or cloud claim is included |
| Shadow evaluation worker | **NOT RUN** — sampling rule is implemented/tested; the background pipeline is not wired |
| Studio usability target (4 of 5 readers in 60 s) | **UNTESTED** — a research target, not a measured result |

The candidate being blocked does not mean the software is broken. A reproducible negative result is a valid deliverable. A complete v1.0 promotion still requires the real model study and acceptance evidence. Full details: [Release evidence and status](https://github.com/SergeyGer/FallbackVerdict/wiki/Release-Evidence-and-Status).

## Repository map

```text
backend/fallback_verdict/   gateway, contracts, routing, adapters, SQLite store, outbox worker
eval/fallback_verdict_eval/ replay, independent scorer, regression export, CI gates, Studio data, CLI
config/                     routing policies, model aliases, prompts, egress rules
schemas/                    task output schemas, label schema, generated OpenAPI 3.1
examples/four-cases/        frozen authored evidence bundle with checksums and expected report
FallbackVerdict_Acceptance_Example.py   dependency-free acceptance companion
regressions/C014/           generated self-contained regression fixture and pytest
frontend/                   React + TypeScript + Vite Studio and committed static data
tests/                      contracts, scorer, replay, gateway, store, adapters, CI, OpenAPI
docs/adr/                   decision records; cost model, licences, threat model, rollback, evidence
deploy/systemd/             optional on-demand unit (not boot-enabled)
scripts/                    replay/bootstrap, four-case builder, CI gates and summaries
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
| [Release evidence and status](https://github.com/SergeyGer/FallbackVerdict/wiki/Release-Evidence-and-Status) | Profile-by-profile results and preview limits |
| [Decision records](https://github.com/SergeyGer/FallbackVerdict/wiki/Decision-Records) · [Glossary](https://github.com/SergeyGer/FallbackVerdict/wiki/Glossary) | Why the boundaries are where they are; terms such as check, label, R0/R1 |

## Contributing

Developers work from different laptops; nothing depends on a maintainer's local
path. Python and npm versions are pinned, Docker Compose is optional, and the
offline demo needs no credentials. Start with [CONTRIBUTING.md](CONTRIBUTING.md)
and the [Development Wiki](https://github.com/SergeyGer/FallbackVerdict/wiki/Development-and-Contributing). Security reports follow [SECURITY.md](SECURITY.md); never paste tokens or customer data into an issue.

## Licence

Apache License 2.0 — see [LICENSE](LICENSE). The fixture is synthetic. No model weights are included or redistributed.
