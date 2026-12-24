.DEFAULT_GOAL := help
UV := uv run --python 3.12
COMPOSE := docker compose --env-file .env -f Docker/docker-compose.yml
ROLES := user operator admin

.PHONY: help env install frontend-install run backend worker frontend $(addprefix frontend-,$(ROLES)) seed seed-demo-operator
.PHONY: docker-up docker-voice docker-seed docker-logs docker-down
.PHONY: test test-coverage frontend-check ci-check check-uv-sync lint compile migration-check module-length contracts format typecheck check clean

help:
	@echo "Setup: make env, edit .env, make install"
	@echo "Local: make backend, make seed, make worker"
	@echo "Docker: make docker-up or docker-voice, then docker-seed, docker-logs, docker-down"
	@echo "Web: make frontend-user (5175), frontend-operator (5176), frontend-admin (5177)"
	@echo "Checks: make test, make frontend-check, make lint. See RUNBOOK.md."

env:
	uv run --no-project --python 3.12 scripts/init_dev_env.py

install: frontend-install
	uv sync --locked --python 3.12

frontend-install:
	npm --prefix src/frontend ci

run: backend

backend:
	$(UV) python -m src.main

worker:
	$(UV) python -m src.voice_agent.server dev --log-level INFO

frontend:
	npm --prefix src/frontend run dev

frontend-user: PORT := 5175
frontend-operator: PORT := 5176
frontend-admin: PORT := 5177
$(addprefix frontend-,$(ROLES)):
	npm --prefix src/frontend run dev -- --mode $(@:frontend-%=%) --port $(PORT) --strictPort

seed:
	$(UV) python -m scripts.seed_dev

seed-demo-operator:
	$(UV) python -m scripts.seed_demo_operator

docker-up:
	$(COMPOSE) up -d --build --wait backend

docker-voice:
	$(COMPOSE) --profile voice up -d --build --wait

docker-seed:
	$(COMPOSE) exec -T backend python -m scripts.seed_dev

docker-logs:
	$(COMPOSE) --profile voice logs -f

docker-down:
	$(COMPOSE) --profile voice down

test:
	$(UV) pytest tests -q

test-coverage:
	$(UV) pytest -q --cov=src --cov-report=term-missing --cov-report=xml:coverage.xml --cov-fail-under=60

frontend-check:
	cd src/frontend && npm run lint && npm run test && npm run build

ci-check: check-uv-sync lint compile migration-check test-coverage frontend-check

check-uv-sync:
	uv lock --check

lint:
	$(UV) ruff check src tests scripts eval_cases

compile:
	$(UV) python -m compileall -q src tests scripts eval_cases

migration-check: export APP_ENV := test
migration-check: export DATABASE_URL := sqlite:///./data/ci.db
migration-check:
	$(UV) python -m alembic heads

# Budget: 500 lines per Python module, 400 per React component; exceptions live in
# scripts/module_length_allowlist.txt. CI runs this non-blocking until Phase 2.
module-length:
	$(UV) python scripts/check_module_length.py --strict

# Regenerate contracts/*.schema.json after changing snapshot or command models.
contracts:
	$(UV) python scripts/export_contract_schemas.py

format:
	$(UV) ruff format src/ tests/

typecheck:
	mypy src/

check: lint test frontend-check

clean:
	find . -type d -name __pycache__ -exec rm -rf {} +
	find . -type d -name .pytest_cache -exec rm -rf {} +
	find . -type d -name .ruff_cache -exec rm -rf {} +
