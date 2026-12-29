# Contributing to FallbackVerdict

Thank you for helping make fallback-policy decisions reproducible. The detailed
architecture, contracts and release process live in the
[Wiki](https://github.com/SergeyGer/FallbackVerdict/wiki).

## Local setup

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
cd frontend && npm ci && cd ..
cp .env.example .env   # replace both placeholder tokens
```

Windows contributors can use `scripts/replay.ps1` and the equivalent commands
from a PowerShell prompt. CI runs Python 3.11 and 3.12 on Windows as well as
Linux; the same 240 tests and Studio build must pass there. Docker Compose or the VS Code Dev Container
(`.devcontainer/devcontainer.json`) are the most repeatable options across
laptops:

```bash
cp .env.example .env
# edit .env
docker compose up -d --build
```

Containers use `restart: "no"` and are never installed at boot. Start and stop
them explicitly.

## Before opening a pull request

```bash
python FallbackVerdict_Acceptance_Example.py --self-test
fv verify --bundle examples/four-cases
fv verify --bundle examples/study/development-pilot
fv openapi --check
fv studio-data --check
ruff check backend eval tests scripts
pytest -q
cd frontend && npm test && npm run build
```

Run `python scripts/check_evidence_freshness.py` whenever config, prompts,
providers or models change. A prompt, model or policy-snapshot change requires a
fresh capture and review; CI's Refresh check enforces this.

## Rules for evidence and policy changes

- Do not edit labels to make a failing candidate pass.
- Do not weaken runtime checks, thresholds or workflows in the same PR that
  changes policy data. A policy PR should change only `config/`.
- Export a damaging case with `fv export-test --bundle examples/four-cases
  --case C014 --out regressions` and keep the regression with the fix.
- Changing `active_policy` requires a full measured `PASS` from the protected-base
  Compare job, not just green unit tests. The four-case fixture and a development
  pilot are not promotion evidence.
- Evaluator, threshold, evidence, test, schema and workflow changes require the
  owner `sensitive-reviewed` label. This is self-attestation in a
  single-maintainer repository; do not treat it as independent review.
- `main` is protected by `Protect Main`: required checks are Validate, Compare,
  Refresh, Frontend, CodeQL, Sensitive, Windows (3.11) and Windows (3.12), with
  no bypass actors. The trusted Compare runs only the base evaluator and treats
  candidate `config/` as data.
- The final 120-case acceptance study is **NOT RUN** in preview.3; do not claim a
  promotion PASS or a stable release from fixture or development evidence.
- Keep all code, comments, documentation and commit messages in English.

Please read `SECURITY.md` before reporting an issue and never include tokens or
customer data.
