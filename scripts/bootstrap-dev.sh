#!/usr/bin/env bash
# Set up a contributor laptop: Python virtualenv, dev tools, frontend packages.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
PYTHON_BIN="${PYTHON:-python3}"
"$PYTHON_BIN" -m venv .venv
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -e '.[dev]'
(cd frontend && npm ci)
if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created .env from .env.example. Replace the placeholder tokens before serving." >&2
fi
echo "Development environment ready."
