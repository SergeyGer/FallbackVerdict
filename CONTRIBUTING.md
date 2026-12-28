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
from a PowerShell prompt. Docker Compose or the VS Code Dev Container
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
  changes policy data.
- Export a damaging case with `fv export-test --bundle examples/four-cases
  --case C014 --out regressions` and keep the regression with the fix.
- Changing `active_policy` requires a full `PASS` from the release gate, not
  just green unit tests. The Compare job enforces this against the protected
  base revision.
- Keep all code, comments, documentation and commit messages in English.

Please read `SECURITY.md` before reporting an issue and never include tokens or
customer data.
