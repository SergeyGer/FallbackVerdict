PYTHON ?= python3
FV := .venv/bin/fv
VENV_STAMP := .venv/.fv-installed

.PHONY: setup replay verify test lint openapi studio-data serve gateway-worker docker-up docker-down docker-config clean

.venv/bin/python:
	$(PYTHON) -m venv .venv
	.venv/bin/python -m pip install --quiet --upgrade pip

$(VENV_STAMP): pyproject.toml
	.venv/bin/python -m pip install --quiet -e '.[dev]'
	@touch $(VENV_STAMP)

setup: $(VENV_STAMP)
	cd frontend && npm ci
	@test -f .env || cp .env.example .env

replay: $(VENV_STAMP)
	$(FV) replay --bundle examples/four-cases

verify: $(VENV_STAMP)
	$(FV) verify --bundle examples/four-cases

test: $(VENV_STAMP)
	.venv/bin/python -m pytest -q

lint: $(VENV_STAMP)
	.venv/bin/ruff check backend eval tests scripts

openapi: $(VENV_STAMP)
	$(FV) openapi --out schemas/gateway.openapi.yaml

studio-data: $(VENV_STAMP)
	$(FV) studio-data --out frontend/public/data

serve: $(VENV_STAMP)
	$(FV) serve

gateway-worker: $(VENV_STAMP)
	$(FV) worker

docker-config:
	docker compose config --quiet

docker-up:
	docker compose up -d --build

docker-down:
	docker compose down

clean:
	rm -rf .pytest_cache .ruff_cache .mypy_cache htmlcov .coverage
