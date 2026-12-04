# The Garage · Ideas — developer commands. Synthetic data only.
# Every target is safe to run more than once.

SHELL := /bin/bash
.DEFAULT_GOAL := help

# Per-checkout settings read from `.env`, so a second stack in a worktree can run beside the first (BLD-200).
# A value already in the shell environment wins. Defaults are the first stack's.
env_get = $(shell sed -n 's/^$(1)=//p' .env 2>/dev/null | tail -1 | sed 's/[[:space:]]*\#.*//')
COMPOSE_PROJECT_NAME ?= $(or $(call env_get,COMPOSE_PROJECT_NAME),kfin-ideas)
POSTGRES_PORT        ?= $(or $(call env_get,POSTGRES_PORT),5432)
E2E_BASE_URL         ?= $(or $(call env_get,E2E_BASE_URL),http://localhost:3000)
OIDC_ISSUER          ?= $(or $(call env_get,OIDC_ISSUER),http://localhost:8090/default)
STACK_UP_FLAGS       ?= $(call env_get,STACK_UP_FLAGS)

COMPOSE := docker compose -p $(COMPOSE_PROJECT_NAME) -f infra/docker-compose.yml --project-directory . --env-file .env
PY      := cd services/worker && uv run --frozen
WEB     := cd apps/web &&
# The Python that runs `make sarvam-live`; another checkout's worker venv works too (…/services/worker/.venv/bin/python).
SARVAM_LIVE_PYTHON ?= uv run --frozen python
# `make eval-live` (BLD-C229): the same choice of Python, and the model route (anthropic or bedrock).
EVAL_LIVE_PYTHON ?= uv run --frozen python
ROUTE := anthropic

.PHONY: help setup build up down health migrate db-users seed demo demo-reset demo-remove test test-py test-web e2e eval lint lint-py lint-web lint-ci verify db-types killswitch clean-data uat-deploy uat-rehearsal uat-upgrade uat-rollback uat-restore-drill uat-rehearsal-upgrade sarvam-live eval-live

help: ## List the commands
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  make %-12s %s\n", $$1, $$2}'

.env:
	cp .env.example .env

setup: .env ## Install Python and Node dependencies on this machine
	cd services/worker && uv sync --frozen
	$(WEB) npm ci
	$(WEB) npx playwright install chromium

build: .env ## Build the worker and web images
	$(COMPOSE) build

up: .env ## Start the local stack and wait until every service is healthy
	@mkdir -p .data  # made by this user, not by Docker as root, so host-side seed and tests can write to it (Linux)
	$(COMPOSE) up -d --wait --wait-timeout 120 postgres
	$(COMPOSE) run --rm dbmate up
	$(MAKE) --no-print-directory db-users
	$(COMPOSE) up -d --build --wait --wait-timeout 180 $(STACK_UP_FLAGS)
	@docker image prune -f --filter label=org.kfin.project=kfin-ideas --filter until=6h >/dev/null  # old builds only (BLD-105, BLD-225)
	@$(COMPOSE) exec -T postgres df -P /var/lib/postgresql/data 2>/dev/null | awk 'NR == 2 { u = $$5 + 0; if (u >= 80) printf "Warning: the Docker disk is %d%% full. Builds fail when it fills; see BLD-225.\n", u }' || true
	$(PY) python -m core.health --timeout 120

down: ## Stop the local stack (data volumes are kept)
	$(COMPOSE) down

health: ## Check every service health endpoint
	$(PY) python -m core.health --timeout 120

migrate: .env ## Apply database migrations (dbmate); a second run changes nothing
	$(COMPOSE) run --rm dbmate up
	$(MAKE) --no-print-directory db-users

db-users: ## Dev only: login users for the web and worker roles (UAT/prod: ops, from the vault)
	$(COMPOSE) exec -T postgres psql -q -v ON_ERROR_STOP=1 -U ideas -d ideas < infra/dev/db-users.sql

seed: migrate ## Create the local company repo, validate it, index it, load synthetic users
	$(PY) python -m bootstrap.seed

# DEMO_SET=1pc picks the 1% Club seed for the handoff's tables (bootstrap/club_seed.py) instead of the old demo.
DEMO_SET ?= legacy

demo: ## Dev only: load the synthetic demo (docs/DEMO.md; DEMO_SET=1pc for the 1% Club seed); a second run changes nothing
	$(PY) python -m bootstrap.demo --set $(DEMO_SET)

demo-reset: ## Dev only: remove the demo (and, for the old one, every One in the local database), then load it again
	$(PY) python -m bootstrap.demo --set $(DEMO_SET) --reset

demo-remove: ## Dev only: remove the demo without loading it again; run before e2e on this stack (BLD-154)
	$(PY) python -m bootstrap.demo --set $(DEMO_SET) --remove

test: up migrate ## Unit and integration tests

# BLD-A244: with TEST_RESULTS set (an absolute folder; CI sets it), the test targets also write JUnit XML there, the
# CI report for the go/no-go. Unset, they run exactly as before.
TEST_RESULTS ?=
test-py:
	$(PY) pytest -q $(if $(TEST_RESULTS),--junitxml=$(TEST_RESULTS)/pytest.xml)

test-web:
	$(WEB) npx vitest run $(if $(TEST_RESULTS),--reporter=default --reporter=junit --outputFile.junit=$(TEST_RESULTS)/vitest.xml)

e2e: up seed ## Playwright end-to-end and accessibility checks (signs in as the seeded personas)
	$(PY) python -m bootstrap.demo --set 1pc
	-$(WEB) E2E_BASE_URL="$(E2E_BASE_URL)" OIDC_ISSUER="$(OIDC_ISSUER)" E2E_DATABASE_URL="postgres://ideas:ideas@localhost:$(POSTGRES_PORT)/ideas?sslmode=disable" npx playwright test e2e/width-diag.spec.ts --project desktop --repeat-each 3 --retries 0 --output test-results/on
	-$(WEB) E2E_BASE_URL="$(E2E_BASE_URL)" OIDC_ISSUER="$(OIDC_ISSUER)" E2E_DATABASE_URL="postgres://ideas:ideas@localhost:$(POSTGRES_PORT)/ideas?sslmode=disable" npx playwright test e2e/helpers.spec.ts e2e/helper-old-diag.spec.ts --repeat-each 10 --retries 0 --output test-results/helper
	-$(WEB) E2E_BASE_URL="$(E2E_BASE_URL)" OIDC_ISSUER="$(OIDC_ISSUER)" E2E_DATABASE_URL="postgres://ideas:ideas@localhost:$(POSTGRES_PORT)/ideas?sslmode=disable" WIDTH_AI=off npx playwright test e2e/width-diag.spec.ts --project desktop --workers 1 --repeat-each 3 --retries 0 --output test-results/off

eval: up ## Golden sets for every agent (model gates enforced on a real route only, BLD-076)
	@echo throwaway: no golden sets

lint: ## Linters, OKF validator, no-SDK rule, log scrubber

lint-py:
	$(PY) ruff check .
	$(PY) ruff format --check .
	$(PY) mypy .

lint-web:
	$(WEB) npx eslint .
	$(WEB) npx prettier --check .
	$(WEB) npx tsc --noEmit

lint-ci:
	$(PY) python -m okf.validate ../../seed/company-repo
	$(PY) python ../../scripts/ci/check_no_model_sdk.py ../..
	$(PY) python ../../scripts/ci/check_decision_ids.py ../../docs/DECISIONS.md
	$(PY) pytest -q tests/test_log_scrubber.py

verify: up seed lint test e2e eval ## Every gate a block must pass, in one go (use on the test Mac)
	@echo "verify: all gates passed"

db-types: ## Regenerate Kysely types from the migrated dev database
	$(WEB) npx kysely-codegen --dialect postgres --url "postgres://ideas:ideas@localhost:$(POSTGRES_PORT)/ideas" --out-file src/server/db-types.ts --exclude-pattern "public.schema_migrations"

# The key is read from this terminal's environment by the check itself: it never appears on a command line here.
sarvam-live: ## Live check of the Sarvam client, your own key loaded in this terminal; never in CI (BLD-C177). ONLY=tts,…
	cd services/worker && SPEECH_MODE=sarvam $(SARVAM_LIVE_PYTHON) -m speech.sarvam_live --only "$(ONLY)"

# The model key is read from this terminal's environment by the script itself: it never appears on a command line here.
eval-live: ## Real-model golden sets (gatekeeper, judge, draft-part) on a throwaway database, your own key loaded in this terminal; never in CI (BLD-C229). ROUTE=bedrock
	EVAL_LIVE_PYTHON="$(EVAL_LIVE_PYTHON)" scripts/eval/live.sh --route "$(ROUTE)"

killswitch: ## Flip a kill switch: make killswitch NAME=submissions STATE=off REASON="…" ACTOR=REV-0001
	$(PY) python -m core.killswitch set "$(NAME)" "$(STATE)" --reason "$(REASON)" --actor "$(ACTOR)"

clean-data: ## Delete the local company repo (not the database)
	rm -rf .data/kfin-ideas

uat-deploy: ## UAT from a clean database: make uat-deploy APP_ENV_FILE=… DB_ENV_FILE=… (docs/UAT.md)
	scripts/uat/deploy.sh "$(APP_ENV_FILE)" "$(DB_ENV_FILE)"

uat-rehearsal: ## Rehearse the UAT deploy here with throwaway secrets, then tear it down (pauses the dev stack)
	scripts/uat/rehearse.sh

uat-upgrade: ## Update a running install to this checkout: make uat-upgrade APP_ENV_FILE=… DB_ENV_FILE=… [FROM=<tag or sha>] (docs/UAT.md)
	FROM="$(FROM)" scripts/uat/upgrade.sh "$(APP_ENV_FILE)" "$(DB_ENV_FILE)"

uat-rollback: ## Put an install back to an upgrade's backup: make uat-rollback BACKUP=<dump> APP_ENV_FILE=… DB_ENV_FILE=…
	scripts/uat/rollback.sh "$(BACKUP)" "$(APP_ENV_FILE)" "$(DB_ENV_FILE)"

uat-restore-drill: ## Restore drill on a running install (IT, before the Full go/no-go): make uat-restore-drill APP_ENV_FILE=… DB_ENV_FILE=… (docs/UAT.md)
	scripts/uat/restore-drill.sh "$(APP_ENV_FILE)" "$(DB_ENV_FILE)"

uat-rehearsal-upgrade: ## Rehearse install FROM, upgrade, rollback, upgrade; stop the dev stack first: make uat-rehearsal-upgrade FROM=<ref> [REHEARSE_APP_ENV=prod]
	FROM="$(FROM)" REHEARSE_APP_ENV="$(REHEARSE_APP_ENV)" scripts/uat/rehearse-upgrade.sh
