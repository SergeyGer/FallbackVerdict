# CI, Code Scanning and Rulesets

## Workflows

| Workflow | Trigger | Jobs / purpose |
| --- | --- | --- |
| `CI` (`.github/workflows/ci.yml`) | PR to `main`, push to `main`, manual | `Validate`, `Refresh`, `Frontend`, `Windows (3.11)`, `Windows (3.12)` |
| `Trusted gate` (`.github/workflows/trusted.yml`) | `pull_request_target` on `main`; manual | `Compare` (protected-base control + promotion), `Sensitive` (owner attestation) |
| `CodeQL` (`.github/workflows/codeql.yml`) | PR to `main`, push to `main`, weekly, manual | CodeQL for Python and JavaScript/TypeScript |
| `Pages` (`.github/workflows/pages.yml`) | Push to `main`, manual | Build static Studio from CLI artifacts and deploy GitHub Pages |

All actions are pinned to full commit SHAs. Dependabot updates actions, pip, npm
and Docker inputs weekly. Workflows use read-only `contents` permission except
CodeQL (`security-events: write`) and Pages (`pages: write`, `id-token: write`).
No provider credentials are available to pull requests.

GitHub's 2 December 2026 default block applies to `pull_request_target` in public
repositories. Repository policy **Allow protected-base trusted gate** allows only
`pull_request_target` and `workflow_dispatch` for `.github/workflows/trusted.yml`.
The workflow checks out only the protected base and never executes candidate
code.

### Validate

- installs pinned Python dependencies
- runs the dependency-free acceptance example self-test
- verifies frozen bundle checksums and expected report
- checks OpenAPI and Studio data for drift
- runs ruff
- runs the full 240-test pytest suite

### Compare (protected base)

Runs from the protected base checkout at
`${{ github.event.pull_request.base.sha }}`:

- verifies the base revision and reproduces the four-case control BLOCK
- fetches the candidate commit; the candidate contributes **only** its `config/`
  tree, extracted with `git archive` after rejecting non-config paths, symlinks
  and gaps
- reads the base evaluator, labels, thresholds and evidence; the candidate active
  policy snapshot must already exist in protected evidence
- evaluates the base → candidate comparison under `unshare -n` with no secrets
- exits 0 for unchanged content or PASS, 1 for BLOCK, 3 for invalid/unreadable
  inputs
- uploads `compare-report.json`, `promotion-report.json`,
  `promotion-result.json` and `summary.md` with `if: always()`, including blocked
  runs
- the four-case control alone can never promote R1: the fixture is not measured
  evidence; `PROMOTION_EVIDENCE_REQUIRED` remains until the acceptance study is
  in the protected base

The legacy `Compare` job and `scripts/check_promotion.py` were removed in
preview.2. `check_policy_promotion` remains as a fail-closed legacy helper; the
required gate is `scripts/trusted_compare.py`.

### Sensitive

The `Sensitive` job reads the PR diff and event labels; it never checks out or
executes candidate code. Changing any of these requires the
`sensitive-reviewed` label:

- `.github/workflows/`, `.github/CODEOWNERS`
- `backend/`, `eval/`, `examples/`, `regressions/`, `schemas/`, `scripts/`, `tests/`
- `pyproject.toml`, `Makefile`

A policy-only change under `config/` passes without the label. The label is
removed/added triggers a fresh event. In a single-maintainer repository this is
an explicit **owner self-attestation**, not an independent second review. An
independent reviewer remains desirable before stable release.

### Refresh

- checks that R0/R1 policy/provider/prompt snapshots in `config/routes.yaml`
  match the frozen bundle snapshots bit-for-bit (digests)
- fails when prompts, models, policy settings or provider snapshots drift
- a changed prompt/model/policy needs a reviewed refresh of the bundle and its
  captures; a data-only change cannot silently inherit new provenance

`scripts/check_evidence_freshness.py` prints JSON with the mismatches.

### Frontend and Windows

- `Frontend`: `npm ci`, `npm audit --audit-level=high`, 33 Vitest tests, Vite 8
  build.
- `Windows (3.11)` and `Windows (3.12)`: repeat acceptance self-test, `fv verify`,
  OpenAPI/Studio drift, ruff, pytest (240) and the frontend tests/build with
  pinned versions. The SQLite close before OpenAPI cleanup, LF output for Studio
  and regression files, and prompt copying instead of symlinks are covered.

The suite is independent of the active policy: promotion tests use a pinned R0
base root, the same-id helper test pins R0, and the current-candidate test checks
the active config against frozen four-case evidence. The full 240-test suite
passes with `active_policy: R1` locally; the R1 demonstration commit passed
Validate. `/health/ready` returns a generic storage detail; the previous CodeQL
`py/stack-trace-exposure` finding for this path remains fixed.

### CodeQL and Pages

CodeQL is an advanced workflow with pinned actions, scans Python and
JavaScript/TypeScript, and ignores generated fixtures, Studio data, docs, wiki and
regressions. Secret scanning, push protection and Dependabot are enabled. Pages
regenerates Studio data from the CLI, requires committed data to match
(`git diff --exit-code`), runs tests/build and deploys the static site.
`Code Scanning` has 0 open alerts; secret scanning 0; Dependabot 0.

## Required status checks and the Protect Main ruleset

`main` is protected by the modern **Repository Ruleset** `Protect Main` (not
legacy branch protection):

- target: default branch (`main`)
- enforcement: active
- bypass actors: **none**
- pull request required; 0 approving reviews because one maintainer at bootstrap
- required review thread resolution; stale approvals dismissed on push
- squash only; linear history required
- force pushes and deletion blocked
- required status checks, strict/up-to-date policy:
  - `Validate`
  - `Compare`
  - `Refresh`
  - `Frontend`
  - `CodeQL`
  - `Sensitive`
  - `Windows (3.11)`
  - `Windows (3.12)`
- no merges while a check is missing, pending or failing, or while behind `main`

The contexts are job names; update the ruleset if job names change.

### Bootstrap exception (disclosed)

Preview.2 added the trusted gate. The first trusted run hit GitHub's new
public-repository `pull_request_target` default block and a text/binary
`git archive` bug; both were fixed in PR #8. Because the broken Compare was
`main`'s own required gate, PR #8 was merged under a temporary repository-role
admin bypass. The bypass was removed immediately; no bypass actors remain. No
policy change or acceptance criterion was approved under the exception. The
event policy above is a repository setting, not a merge bypass.

### Applied and observed on 29 December 2026

- `Protect Main` (ruleset `30722857`) active; 8 required contexts; bypass empty.
- [PR #9](https://github.com/SergeyGer/FallbackVerdict/pull/9):
  - commit `5a70141` changed only `config/routes.yaml` to R1. **Compare failed**
    (`CRITICAL_WRONG/C014`, `COST_INCREASE_OVER_10_PERCENT`,
    `PROMOTION_EVIDENCE_REQUIRED`); Validate, Refresh, Frontend, CodeQL, Sensitive
    and Windows 3.11/3.12 **passed**. Merge blocked. The trusted report artifact
    was uploaded on the failing run ([Trusted gate](https://github.com/SergeyGer/FallbackVerdict/actions/runs/52529630312),
    [CI](https://github.com/SergeyGer/FallbackVerdict/actions/runs/52529635001)).
  - commit `f281d86` reverted to R0; all eight required checks passed
    ([Compare](https://github.com/SergeyGer/FallbackVerdict/actions/runs/52530095511),
    [CI](https://github.com/SergeyGer/FallbackVerdict/actions/runs/52530099004),
    [CodeQL](https://github.com/SergeyGer/FallbackVerdict/actions/runs/52530099031)).
    The PR remains open, unmerged, with an empty net diff.
  - Earlier R1 commit `13a9778` failed Validate because a helper test assumed R0
    was active. [PR #10](https://github.com/SergeyGer/FallbackVerdict/pull/10)
    pinned that test; the rebased R1 commit passes Validate and all
    non-Compare checks. The final demonstration has only Compare failing.
- The earlier preview.1 negative control (#3) predates the baseline-pinning fix;
  Compare failed there too, but Validate also failed on old R0-assuming tests.
  That observation is why the policy-independent tests and the new demo exist.

## CODEOWNERS and review

`.github/CODEOWNERS` assigns evaluator, tests, workflows, config, evidence and
scripts to `@SergeyGer`. Code-owner approval is not required by the bootstrap
ruleset because GitHub does not allow a sole maintainer to approve their own PR.
When a second maintainer joins, enable `require_code_owner_review` and keep
evaluator/workflow changes separately reviewed. Until then the ruleset's required
checks are the merge gate; `sensitive-reviewed` documents owner review.

## Fork safety

- PR workflows use read-only permissions and no secrets.
- `pull_request` from a fork cannot read provider keys because none are repository
  secrets.
- The trusted gate checks out only the base SHA; it fetches candidate commits as
  data, extracts only `config/`, rejects symlinks/links and runs no candidate
  code. `actions/checkout` v7's guard for fork PR code is a second layer.
- Do not add a `pull_request_target` workflow that checks out untrusted code.
  The optional capture/refresh workflow must remain manually dispatched on a
  trusted revision with provider credentials in a protected environment; it is
  not part of this preview.

## Local equivalent

```bash
fv verify --bundle examples/four-cases
fv replay --bundle examples/four-cases --json > report.json   # exit 1 expected
python scripts/ci_summary.py report.json
python scripts/trusted_compare.py --base-root . --base-ref <protected-base-sha> \
  --candidate-config-dir <candidate-tree> --report-dir reports
python scripts/check_sensitive.py --base-ref <base> --head-ref <head> --labels ""
python scripts/check_evidence_freshness.py
.venv/bin/ruff check backend eval tests scripts
.venv/bin/pytest -q
cd frontend && npm test && npm run build
```

Required checks block merges only because the ruleset enforces them; green
checks without rules are advisory. See
[ADR 0005](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/adr/0005-repository-rulesets-and-required-checks.md),
[ADR 0009](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/adr/0009-protected-base-trusted-promotion.md)
and [Development and contributing](Development-and-Contributing).
