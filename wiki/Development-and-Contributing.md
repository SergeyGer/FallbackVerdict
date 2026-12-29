# Development and contributing

## Supported toolchain

- Python **3.11+** (CI uses Linux 3.12 and Windows 3.11/3.12; the suite also runs
  in a Linux 3.11 container; dependencies are pinned in `pyproject.toml`).
- Node.js **22** for the React/Vite Studio (`frontend/package-lock.json` pinned).
- Docker with Compose v2 for the container path (optional).

No absolute paths or host-specific secrets are required. Contributors can work
from macOS, Linux or Windows; repository line endings are normalized to LF.

## First setup on a laptop

```bash
git clone https://github.com/SergeyGer/FallbackVerdict.git
cd FallbackVerdict
./scripts/bootstrap-dev.sh   # venv + dev extras + npm ci + .env from example
# edit .env and replace both placeholder tokens
```

Equivalent manual commands:

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
cd frontend && npm ci && cd ..
cp .env.example .env
```

On Windows use `scripts/replay.ps1` and `python -m ...` / `npm` commands from a
PowerShell prompt. Windows 3.11 and 3.12 CI covers the same Python checks and the
Studio build. Docker Compose or the VS Code Dev Container
(`.devcontainer/devcontainer.json`) are the most reproducible cross-laptop options.

## Everyday commands

```bash
./scripts/replay.sh                       # expected exit 1: BLOCK
.venv/bin/fv verify --bundle examples/four-cases
.venv/bin/fv explain --bundle examples/four-cases --case C014
.venv/bin/fv export-test --bundle examples/four-cases --case C014 --out regressions
.venv/bin/fv verify --bundle examples/study/development-pilot
.venv/bin/ruff check backend eval tests scripts
.venv/bin/pytest -q
cd frontend && npm test && npm run build
```

Useful shortcuts are in the `Makefile` (`make test`, `make lint`, `make replay`,
`make openapi`, `make studio-data`, `make serve`, `make gateway-worker`,
`make docker-up`, `make docker-down`).

`fv openapi --check` and `fv studio-data --check` must be clean before a PR. CI
also checks the dependency-free acceptance companion:

```bash
python FallbackVerdict_Acceptance_Example.py --self-test
```

## Generated artifacts

| Artifact | Regenerate with | Checked by |
| --- | --- | --- |
| `schemas/gateway.openapi.yaml` | `fv openapi --out schemas/gateway.openapi.yaml` | Validate job, `fv openapi --check` |
| `examples/four-cases/expected_report.json`, `checksums.sha256` | `python scripts/build_four_cases.py` | `fv verify`, Validate |
| `frontend/public/data/**` | `fv studio-data --out frontend/public/data` | Validate, Pages, `--check` |
| `regressions/C014/` | `fv export-test ...` | Tests and review |
| `examples/study/development-pilot/` | `scripts/run_cpu_study.py run --split development ...` | `tests/test_development_pilot.py`, `fv verify` |

Do not hand-edit generated artifacts. If prompts/models/policy snapshots change,
the Refresh job (`scripts/check_evidence_freshness.py`) fails until the frozen
bundle is refreshed and reviewed. A prompt/model/decoding change requires new
captures; an authored fixture cannot silently inherit new provenance.

### Refreshing the four-case teaching bundle

1. Update authored sources/captures/labels in `scripts/build_four_cases.py`.
2. Run `python scripts/build_four_cases.py`; it rebuilds the bundle, expected
   report and checksums, then verifies itself.
3. Regenerate Studio data and root regression export.
4. Run `pytest`, `fv verify`, `fv openapi --check`, `fv studio-data --check`.
5. Explain in the PR what changed and why labels were not weakened.

For a real model study, follow the full capture protocol in
[Evaluation methodology](Evaluation-Methodology) and
[CPU study methodology](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/cpu-study-methodology.md);
do not edit fixture labels to fit a candidate. The preview.2 development smoke
pilot is a complete capture matrix plus a documented live subset; it is not
acceptance evidence. The acceptance split is intentionally not generated or run.

## Extending the system

### Add a task

1. Add the task name to `TASKS` in `backend/fallback_verdict/contracts.py`.
2. Implement parser/precheck/runtime checks for it; keep correctness out of
   these functions.
3. Add a strict JSON Schema in `schemas/` and a label shape.
4. Add versioned prompt(s) in `config/prompts/`, task aliases, provider task
   lists and policy tasks in config.
5. Add independent labels and at least one passing and one failing case.
6. Cover the scorer, replay, gateway, trace and Studio paths with tests.
7. Update generated OpenAPI/Studio data and documentation.

Do not import routing checks into the scorer, read labels in a router/adapter,
or use a label to decide whether an answer is servable.

### Add a provider adapter

Implement the `ModelAdapter` protocol (`available`, `unavailable_reason`,
`generate`), normalise usage/refusal/errors, cap content at 8 KiB, disable
automatic retries, and add mock-HTTP tests for 429/5xx/timeout/oversized output.
Remote providers require an explicit allowlist, key env, external budget and the
synthetic catalogue gate. Never add a client-selected endpoint.

## Git workflow and review rules

- Work on a branch, open a pull request into `main`, and keep the PR focused.
- `main` is protected by the **Protect Main** ruleset; required checks are
  Validate, Compare, Refresh, Frontend, CodeQL, Sensitive, Windows (3.11) and
  Windows (3.12). Direct pushes, force pushes and deletion are blocked; the
  ruleset has no bypass actors.
- CODEOWNERS assigns evaluator, tests, workflows, config and evidence paths to
  `@SergeyGer`. With one maintainer, code-owner approval is not required at
  bootstrap; enable that review requirement when a second maintainer joins.
- A policy PR should change only `config/`. The trusted Compare extracts its
  config as data and runs the protected-base evaluator; candidate code/tests are
  not used for promotion.
- Evaluator, thresholds, evidence, tests, schemas or workflow changes require the
  owner `sensitive-reviewed` label (self-attestation for one maintainer).
- A PR that changes `active_policy` must earn a full measured `PASS` from the
  protected-base Compare job. A fixture BLOCK, a development pilot, synthetic
  control or missing acceptance evidence never authorizes promotion.
- Add/reproduce a failing case before changing a rule; keep the historical
  negative fixture intact. Do not edit tests to make a policy promotion pass.
- Never commit `.git-token`, `.env`, provider keys, captured customer data or
  local SQLite files. Use synthetic fixtures or review a redacted capture.

## Code conventions

- All code, comments, documentation, commit messages and PR text in English.
- Python: type hints on new boundaries, `ruff check` clean, no bare `except`
  unless the failure is explicitly contained and logged.
- Frontend: React + TypeScript, accessible semantics, keyboard paths, no runtime
  external calls/CDNs. Keep generated data out of hand edits.
- Prefer independent tests for failure modes: wrong citation, malformed JSON,
  duplicate key, timeout/429/5xx, capacity/budget race, crash recovery, outbox
  subscriber loss and evidence tampering.

## Security and reporting

Read [SECURITY.md](https://github.com/SergeyGer/FallbackVerdict/blob/main/SECURITY.md).
Report vulnerabilities privately through GitHub Security Advisories. Do not open
a public issue containing a token, raw provider body or private source.

## Related

- [Architecture](Architecture)
- [CI, Code Scanning and Rulesets](CI-Code-Scanning-and-Rulesets)
- [Operations and rollback](Operations-and-Rollback)
