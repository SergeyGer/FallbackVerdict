#!/usr/bin/env bash
# One-command offline replay. Creates the local virtualenv on first use.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
PYTHON_BIN="${PYTHON:-python3}"

if [ ! -x ".venv/bin/fv" ]; then
  echo "Bootstrapping the local Python environment (first run only)..." >&2
  "$PYTHON_BIN" -m venv .venv
  .venv/bin/python -m pip install --quiet --upgrade pip
  .venv/bin/python -m pip install --quiet -e .
fi

exec .venv/bin/fv replay --bundle examples/four-cases "$@"
