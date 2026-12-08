SHELL := /bin/bash
PY ?= python
COMPOSE ?= docker compose

.DEFAULT_GOAL := help

.PHONY: help
help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-22s\033[0m %s\n", $$1, $$2}'

# ---------------------------------------------------------------- lifecycle
.PHONY: up
up: ## Build and start the full stack (postgres, mockapi, pipeline, dagster, metabase)
	$(COMPOSE) up --build -d

.PHONY: down
down: ## Stop the stack and remove volumes
	$(COMPOSE) down -v

.PHONY: logs
logs: ## Tail logs of all services
	$(COMPOSE) logs -f --tail=200

.PHONY: ps
ps: ## Show service status
	$(COMPOSE) ps

# ---------------------------------------------------------------- data
.PHONY: generate
generate: ## Generate the demo dataset (small, ${DH_ORDER_LINES:-25000} lines)
	$(PY) -m generator --order-lines $${DH_ORDER_LINES:-25000} --months $${DH_MONTHS:-36} $${DH_END_DATE:+--end-date $${DH_END_DATE}}

.PHONY: generate-full
generate-full: ## Generate ~1M order lines
	$(PY) -m generator --order-lines 1000000 --months 36

.PHONY: seeds
seeds: ## Regenerate dbt reference seeds (currencies, synthetic FX, AR holidays)
	$(PY) -m generator.seeds --out dbt/seeds

.PHONY: ingest
ingest: ## Run ingestion for all demo sources
	$(PY) -m ingestion --all

.PHONY: dbt-deps
dbt-deps: ## Install dbt packages
	cd dbt && dbt deps --profiles-dir .

.PHONY: dbt
dbt: ## dbt deps + create partitioned fact tables + build
	cd dbt && dbt deps --profiles-dir . && dbt run-operation create_fact_tables --profiles-dir . && dbt build --profiles-dir .

.PHONY: dbt-snapshot
dbt-snapshot: ## Run dbt snapshots only
	cd dbt && dbt snapshot --profiles-dir .

.PHONY: dbt-docs
dbt-docs: ## Generate dbt docs
	cd dbt && dbt docs generate --profiles-dir .

.PHONY: pipeline
pipeline: generate ingest seeds dbt dbt-docs ## End-to-end local pipeline
	$(PY) -m ingestion.dq --all || true

.PHONY: bi
bi: ## Provision the Metabase warehouse connection, cards and dashboards
	$(PY) -m bi.provision --all

.PHONY: tenant
tenant: ## Create an isolated tenant schema set (TENANT=acme; set DH_*_PASSWORD)
	@test -n "$(TENANT)" || { echo "TENANT is required"; exit 1; }
	$(PY) -m ops.scripts.bootstrap_tenant "$(TENANT)"

.PHONY: smoke
smoke: ## End-to-end smoke test inside Compose, print summary
	$(PY) -m ingestion.smoke

# ---------------------------------------------------------------- quality
.PHONY: test
test: ## Run unit tests with coverage
	$(PY) -m pytest --cov --cov-report=term-missing

.PHONY: test-integration
test-integration: ## Run integration tests (needs PostgreSQL)
	$(PY) -m pytest -m integration

.PHONY: lint
lint: ## Lint Python and SQL
	$(PY) -m ruff check ingestion generator orchestration bi ops tests
	$(PY) -m mypy
	cd dbt && sqlfluff lint models --dialect postgres

.PHONY: format
format: ## Auto-format Python
	$(PY) -m ruff format ingestion generator orchestration bi ops tests

.PHONY: sqlfluff
sqlfluff: ## Lint SQL only
	cd dbt && sqlfluff lint models

.PHONY: audit-assertions
audit-assertions: ## Show all test/threshold changes in git history
	git log -p -- '*test*' '*threshold*' 'dbt/models/**/*.yml' 'dbt/tests/*' | grep -E '^[+-].*(severity|threshold|warn|error|accepted_values)' || true

# ---------------------------------------------------------------- housekeeping
.PHONY: clean
clean: ## Remove caches and generated data
	rm -rf data dbt/target dbt/logs dbt/dbt_packages dbt/.user.yml
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	rm -rf .pytest_cache .ruff_cache .mypy_cache .coverage htmlcov
