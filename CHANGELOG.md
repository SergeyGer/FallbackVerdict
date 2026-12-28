# Changelog

All notable changes are documented here. The format follows Keep a Changelog;
this project uses preview releases while the full model study is outstanding.

## [1.0.0-preview.1] — 2026-12-28

### Added

- Offline replay engine with four authored pairs, an independent scorer, runtime
  checks and expected-report verification.
- Evidence bundle format with SHA-256 checksums, canonical JSON, price/timing
  inputs, policy snapshots and a separate label file.
- CLI: `replay`, `explain`, `export-test`, `verify`, `serve`, `worker`,
  `openapi`, `studio-data`.
- Bounded local gateway: bearer auth, idempotency, strict JSON output, runtime
  validation, deadlines, atomic cost reservations, circuit breaker, bounded
  queue, SQLite WAL, redacted traces and transactional outbox.
- Fixture adapters and opt-in Ollama, OpenAI-compatible and Gemini adapters with
  mock-HTTP tests, normalised usage/refusal/errors and 8 KiB output caps.
- T01–T07 fault-injection coverage, including UNKNOWN crash recovery, budget
  races and outbox subscriber loss.
- React + TypeScript + Vite Studio with release decision, changed-answer
  filters, trace inspector, precomputed policy scenarios, downloadable evidence
  and accessible cost/useful chart.
- CI (`Validate`, `Compare`, `Refresh`, `Frontend`), CodeQL code scanning,
  GitHub Pages deployment, Dependabot and repository hygiene checks.
- Docker Compose stack with `restart: "no"` and an on-demand systemd unit with
  no boot target.
- README, GitHub Wiki, ADRs, threat model, cost model, licence notes, rollback
  runbook and release evidence.

### Known limitations

- The 120-case acceptance corpus, 24 safety controls and real CPU captures are
  **NOT RUN**; the candidate R1 remains blocked and no full promotion PASS is
  claimed.
- Opt-in local Ollama pair and remote adapters are mock-tested, not measured on
  live models.
- The optional Google Cloud profile and background shadow pipeline are not
  implemented in this preview.
- Studio usability target is **UNTESTED**.
- Single-host SQLite; no exactly-once provider billing guarantee.
