# Changelog

All notable changes are documented here. The format follows Keep a Changelog;
this project uses preview releases while the full model study is outstanding.

## [1.0.0-preview.3] — 2026-12-29

### Fixed

- Add obligation-aware pre-dispatch checks: conflicting payment windows and
  termination-only/no-payment documents return `ABSTAIN` with zero provider
  attempts; payment beside notice/delivery and repeated identical payment
  formulations still proceed. Both R0/R1 capture replay and live use the shared
  precheck; SAF-P-23/24 can no longer be rescued by the fallback.
- Count a useful answer only when it is correct, served and known to finish
  before the policy deadline; late successes and unknown elapsed time are
  reported separately and cannot inflate benefit/efficiency.
- Separate main decision metrics from safety-control cost/latency; add explicit
  safety and all-request latency/CPU rows, useful per task/case consistency, and
  `null` for missing CPU counters (real zero stays zero).
- Apply the selected config in every capture/gateway phase; record actual Ollama
  model digests and prompt/config/corpus/code/runner digests; verify live traces;
  use one work directory/run-scoped keys; refuse resume when conditions change.
- Replace shared development/acceptance templates with independent acceptance
  families and fresh acceptance safety controls; remove visible split/case/
  family markers; shuffle payment lines; add template-level dedup and an
  explicit non-public acceptance seed.
- Preserve the preview.2 pilot and its BLOCK report as historical evidence; new
  precheck, schema `1.1`, corpus generator v2 and reports are versioned
  separately.

### Added

- Full preview.3 development study (48 answerable + 24 legacy safety; 144 direct
  P/F capture attempts and 144 live R0/R1 requests) with improved prompt v2,
  frozen P `qwen2.5:1.5b-instruct` / F `qwen2.5:3b-instruct-q4_K_M`, 128-token
  cap and four separate warm-up examples per gateway.
- Measured baseline ladder: `P_ONLY`, `F_ONLY`, `TRANSPORT_ONLY`,
  `TRANSPORT_SCHEMA` plus frozen R0/R1; `scripts/run_baseline_study.py`.
- R1 route/replay analysis: `scripts/analyze_development_run.py`.
- Acceptance freeze helper and plan: `scripts/freeze_acceptance.py`,
  `docs/preview3-acceptance-plan.md`.
- Permanent PR #9/PR #8/Actions evidence snapshot with trusted-compare artifacts,
  logs, current settings and settings-history limitations.
- New preview.3 review, development, methodology, ADR and compliance records.
- 40 new tests (280 total) including the 13 review probes, precheck zero-call
  gateway tests, metrics/provenance tests, runner isolation tests, acceptance
  template/freeze tests.

### Changed

- GitHub release tag `v1.0.0-preview.3`; Python distribution and `fv --version`
  are `1.0.0b3`; Studio package is `1.0.0-preview.3`; Docker image is `1.0.0b3`;
  study schema is `1.1`; corpus generator is `fallback-verdict-corpus-v2`.
- Prompts v2 are frozen for the opt-in study/baseline profiles; the default
  active `config/routes.yaml` keeps the protected v1 prompts and v1 four-case
  evidence. Local study profiles use `max_output_tokens: 128` and the frozen
  1.5B/3B pair defaults. A final acceptance PASS would promote v2 separately.
- The final 120-answerable + 24-safety acceptance corpus is **not generated or
  run**; no final seed is chosen; no stable `v1.0.0` or R1 activation.

## [1.0.0-preview.2] — 2026-12-29

### Fixed

- Preserve every established safety and critical violation when captures are
  incomplete; the result is BLOCK with the full omission list rather than a
  downgraded INCONCLUSIVE.
- Require measured CPU/live evidence for policy promotion. Synthetic summaries,
  zero CPU values, missing latency and missing study metadata cannot pass.
- Run the trusted comparison from the protected base with protected labels,
  thresholds and evaluator. Candidate configuration and prompts are data only.
- Include terminal persistence time in the deadline; a late commit returns 504
  without choices, with a consistent trace, event and idempotent replay.
- Expire cached response bodies after 24 hours independently of 7-day traces.
- Decouple outbox events from request deletion, retry at most five times and
  quarantine; `fv outbox` lists and requeues one with the same event ID.
- Strict exact types in the independent scorer; fractional and boolean values
  cannot match integer labels.
- Windows portability for OpenAPI export, Studio generation and regression
  export, plus Windows CI on Python 3.11 and 3.12.
- Trusted Compare uploads reports even when the promotion step fails.

### Added

- Protected-base promotion evaluation, sensitive-change owner attestation and
  the `Trusted gate` workflow.
- Deterministic development and acceptance corpus generator, measured study
  schema and live gates, synthetic acceptance control, CPU-study runner and
  methodology.
- Operator `fv outbox` command for quarantined events and same-event requeue.
- Development smoke pilot evidence (complete 144-attempt capture matrix and
  documented 15-case live subset) and a separate compliance report.

### Changed

- GitHub release tag `v1.0.0-preview.2`; Python distribution and `fv --version`
  are `1.0.0b2`; Studio package is `1.0.0-preview.2`. Schema versions remain
  `1.0`.
- Unit tests are independent of the active policy; the legacy promotion helper
  remains fail-closed for old callers; CI uses the protected-base gate.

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

### Fixed

- Readiness no longer returns raw SQLite exception text. CodeQL reported one
  medium `py/stack-trace-exposure`; the generic detail is now returned and Code
  Scanning shows 0 open alerts.
- Unit tests pin baseline R0 explicitly, so a promotion branch is judged by the
  protected-base Compare gate rather than by unrelated test assumptions.
- Dependabot ignores Python Docker major upgrades and TypeScript / Node types
  majors so the runtime and compiler lines stay deliberate.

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
