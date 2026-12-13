.PHONY: run livekit-backend livekit-worker livekit-frontend seed-demo-operator test test-coverage frontend-check ci-check lint compile migration-check module-length contracts format typecheck check clean

run:
	uvicorn src.main:app --reload --host 0.0.0.0 --port 8000

livekit-backend:
	uv run --python 3.12 uvicorn src.main:app --reload --host 0.0.0.0 --port 8000

livekit-worker:
	uv run --python 3.12 python -m src.voice_agent.server dev --log-level INFO

livekit-frontend:
	cd src/frontend && npm run dev

seed-demo-operator:
	uv run python -m scripts.seed_demo_operator

test:
	pytest tests/ -v

test-coverage:
	uv run pytest -q --cov=src --cov-report=term-missing --cov-report=xml:coverage.xml --cov-fail-under=60

frontend-check:
	cd src/frontend && npm run lint && npm run test && npm run build

ci-check: check-uv-sync lint compile migration-check test-coverage frontend-check

check-uv-sync:
	@if [ ! -d .venv ] && [ ! -f uv.lock ]; then echo "ERROR: Run 'uv sync' first"; exit 1; fi

lint:
	uv run --python 3.12 ruff check src tests scripts eval_cases

compile:
	uv run --python 3.12 python -m compileall -q src tests scripts eval_cases

migration-check:
	APP_ENV=test DATABASE_URL=sqlite:///./data/ci.db uv run python -m alembic heads

# Budget: 500 lines per Python module, 400 per React component; exceptions live in
# scripts/module_length_allowlist.txt. CI runs this non-blocking until Phase 2.
module-length:
	uv run --python 3.12 python scripts/check_module_length.py --strict

# Regenerate contracts/*.schema.json after changing snapshot or command models.
contracts:
	uv run --python 3.12 python scripts/export_contract_schemas.py

format:
	ruff format src/ tests/

typecheck:
	mypy src/

check: lint format test

clean:
	find . -type d -name __pycache__ -exec rm -rf {} +
	find . -type d -name .pytest_cache -exec rm -rf {} +
	find . -type d -name .ruff_cache -exec rm -rf {} +
