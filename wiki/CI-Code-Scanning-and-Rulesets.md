# CI, Code Scanning and Rulesets

## Workflows

| Workflow | Trigger | Jobs / purpose |
| --- | --- | --- |
| `CI` (`.github/workflows/ci.yml`) | PR to `main`, push to `main`, manual | `Validate`, `Compare`, `Refresh`, `Frontend` |
| `CodeQL` (`.github/workflows/codeql.yml`) | PR to `main`, push to `main`, weekly schedule, manual | `CodeQL` for Python and JavaScript/TypeScript |
| `Pages` (`.github/workflows/pages.yml`) | Push to `main`, manual | Build static Studio from CLI artifacts and deploy GitHub Pages |

All actions are pinned to full commit SHAs with version comments. Dependabot
updates actions, pip, npm and Docker inputs weekly. Workflows use read-only
`contents` permission unless a job needs a specific scope (CodeQL
`security-events: write`; Pages `pages: write`, `id-token: write`). No provider
credentials are available to pull requests.

### Validate

- installs pinned Python dependencies
- runs the dependency-free acceptance example self-test
- verifies frozen bundle checksums and expected report
- checks OpenAPI and Studio data for drift
- runs ruff
- runs the full pytest suite

### Compare

- checks out full history so the protected base policy can be read
- verifies the expected report and reproduces the expected BLOCK
- writes a Markdown job summary (`scripts/ci_summary.py`) with verdict, reasons,
  metrics, gains/losses and case table
- uploads `compare-report.json` as an artifact
- runs the **protected-base promotion gate**:
  - reads `active_policy` from the protected base revision
  - if the PR changes it, runs the base → candidate comparison and requires a
    full `PASS`; otherwise fails
  - an unchanged active policy passes the guard
  - fixture evidence can never produce PASS, so a data-only promotion is blocked

The job uses no secrets and makes no provider calls. Replay is offline by
construction (no HTTP client in that path; a socket-free test covers it).

### Refresh

- checks that R0/R1 policy/provider/prompt snapshots in `config/routes.yaml`
  match the frozen bundle snapshots bit-for-bit (digests)
- fails when prompts, models, policy settings or provider snapshots drift
- a changed prompt/model/policy needs a reviewed refresh of the bundle and its
  captures; a data-only change cannot silently inherit new provenance

The `check_evidence_freshness.py` script prints JSON with the mismatches. A
manual trusted capture workflow is not included in this preview; real capture
requires the protocol in [Evaluation methodology](Evaluation-Methodology).

### Frontend

- `npm ci` with the pinned lockfile
- `npm audit --audit-level=high`
- Vitest suite (33 tests)
- Vite 8 build (base `/FallbackVerdict/`)

Unit tests pin baseline R0 in their fixtures. A candidate branch that changes
`active_policy` is therefore judged by the protected-base Compare gate, not by
unrelated baseline assertions. The suite was also run locally with
`active_policy: R1`: 191 tests pass. `/health/ready` returns a generic storage
detail so raw SQLite exceptions never reach a caller; a CodeQL
`py/stack-trace-exposure` finding for this path was fixed.

### CodeQL

CodeQL is an **advanced workflow** (default setup was disabled before the first
push) so scanning is versioned with the repository and pinned actions. It scans
`python` and `javascript-typescript`, ignoring generated fixtures, public Studio
data, docs, wiki and regressions via `.github/codeql/codeql-config.yml`.

The GitHub repository also has secret scanning and push protection enabled,
Dependabot alerts/security updates, and Code Scanning alerts available under the
Security tab. CodeQL runs on PRs and main, and weekly.

### Pages

The Pages workflow regenerates Studio data from the CLI, requires the committed
data to match (`git diff --exit-code`), runs tests/build, then uses the official
Pages actions. It deploys without secrets or login. The site is read-only and
loads only static JSON assets; it has no provider endpoint.

## Required status checks and the Protect Main ruleset

`main` is protected by a modern GitHub **Repository Ruleset** named
**Protect Main** (not legacy branch protection):

- target: default branch (`main`)
- enforcement: active
- bypass actors: none (including administrators)
- pull request required; at least 0 approving reviews because the repository has
  one maintainer at bootstrap
- required review thread resolution enabled; stale approvals dismissed on push
- merge methods: squash only; linear history required
- force pushes (non-fast-forward), branch deletion blocked
- required status checks, strict/up-to-date policy:
  - `Validate`
  - `Compare`
  - `Refresh`
  - `Frontend`
  - `CodeQL`
- no direct pushes, no merging while a required check is missing, failing or
  pending, and no merging while the branch is behind `main`

The check contexts are the job names shown above. If job names change, update the
ruleset; otherwise GitHub will wait for checks that no longer exist.

### Bootstrapping and evidence of blocking

The initial empty repository required a bootstrap push to `main` before rules
could reference checks. After the first CI/CodeQL runs, Protect Main was applied.
Subsequent changes use PRs. To verify enforcement:

1. Open a PR that changes `active_policy: R0 → R1` (or a trivial docs change
   while checks are pending).
2. Attempt to merge before the checks complete: GitHub rejects it (required
   status checks missing/pending).
3. For the policy change, `Compare` fails on the protected-base promotion gate;
   merging remains blocked even after other checks pass.
4. Close the demonstration PR; keep the failing evidence in the pull-request
   history and use a clean PR for the actual change.

### Applied and observed on 28 December 2026

- `Protect Main` (ruleset `30722857`) is active on `~DEFAULT_BRANCH`, with no
  bypass actors.
- A negative-control PR changed `active_policy: R0 → R1` on the four-case
  fixture. Merging while checks were queued returned HTTP 405 with
  `5 of 5 required status checks are queued`; after the run, `Compare` and
  `Validate` failed and merging returned HTTP 405 with
  `3 of 5 required status checks have not succeeded: 2 failing`. The PR was
  closed unmerged (#3). This control predates the baseline-pinning change, so
  Validate failed on old tests that assumed R0; Compare failed independently on
  the missing promotion evidence.
- CI, CodeQL and Pages pass on the initial and hardening commits. Code Scanning
  lists 0 open alerts after the readiness fix.
- Dependabot keeps the dependency update stream small: Python Docker majors and
  TypeScript / `@types/node` majors are ignored so those lines change
  deliberately; the grouping and weekly schedule remain.

## CODEOWNERS and review

`.github/CODEOWNERS` assigns the evaluator, tests, workflows, config, evidence and
scripts to `@SergeyGer`. This auto-requests review on sensitive paths. Code-owner
approval is **not** required by the bootstrap ruleset because GitHub does not
allow a sole maintainer to approve their own PR; when a second maintainer joins,
enable `require_code_owner_review` in Protect Main and keep evaluator/workflow
changes separately reviewed. Until then, the ruleset's required checks are the
merge gate and the release owner reviews changes manually.

## Fork safety

- PR workflows use read-only permissions and no secrets.
- `pull_request` from a fork cannot read `FV_*` or provider keys because none
  are configured as repository secrets.
- CodeQL uploads use the workflow's `security-events: write` permission; no
  provider credentials are involved.
- Do not add a `pull_request_target` workflow that checks out untrusted code.
  The optional capture/refresh workflow must remain manually dispatched on a
  trusted revision, with provider credentials kept in a protected environment;
  it is not part of this preview.

## Local equivalent

```bash
fv verify --bundle examples/four-cases
fv replay --bundle examples/four-cases --json > report.json   # exit 1 expected
python scripts/ci_summary.py report.json
python scripts/check_promotion.py --base-ref <protected-base-sha> --report report.json
python scripts/check_evidence_freshness.py
.venv/bin/ruff check backend eval tests scripts
.venv/bin/pytest -q
cd frontend && npm test && npm run build
```

Required checks block merges only because the ruleset enforces them; green
checks without rules are only advisory. See
[ADR 0005](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/adr/0005-repository-rulesets-and-required-checks.md)
and [Development and contributing](Development-and-Contributing).
