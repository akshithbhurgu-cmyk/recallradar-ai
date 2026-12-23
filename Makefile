.PHONY: bootstrap up down logs migrate seed-auth seed-operational test lint typecheck check

export CI := true
API_UV_CACHE := $(CURDIR)/apps/api/.uv-cache
API_DATABASE_URL ?= postgresql+psycopg://recall_radar_app:recall-radar-app-local-password@localhost:5433/recall_radar
API_MIGRATION_DATABASE_URL ?= postgresql+psycopg://recall_radar:change-me-for-local-development@localhost:5433/recall_radar
API_REDIS_URL ?= redis://localhost:6380/0
API_JWT_ACCESS_TOKEN_SECRET ?= local-development-secret-change-before-shared-use

bootstrap:
	pnpm install --frozen-lockfile
	cd apps/api && UV_CACHE_DIR="$(API_UV_CACHE)" uv sync --all-groups --frozen

up:
	docker compose up --build --detach

down:
	docker compose down

logs:
	docker compose logs --follow

migrate:
	docker compose exec api uv run alembic upgrade head

seed-auth:
	docker compose exec api uv run python -m recall_radar_api.seed

seed-operational:
	docker compose exec api uv run python -m recall_radar_api.synthetic

test:
	pnpm test
	cd apps/api && DATABASE_URL="$(API_DATABASE_URL)" DATABASE_MIGRATION_URL="$(API_MIGRATION_DATABASE_URL)" REDIS_URL="$(API_REDIS_URL)" JWT_ACCESS_TOKEN_SECRET="$(API_JWT_ACCESS_TOKEN_SECRET)" PYTHONPATH=src UV_CACHE_DIR="$(API_UV_CACHE)" uv run alembic upgrade head
	cd apps/api && DATABASE_URL="$(API_DATABASE_URL)" REDIS_URL="$(API_REDIS_URL)" JWT_ACCESS_TOKEN_SECRET="$(API_JWT_ACCESS_TOKEN_SECRET)" PYTHONPATH=src UV_CACHE_DIR="$(API_UV_CACHE)" uv run pytest

lint:
	pnpm lint
	cd apps/api && UV_CACHE_DIR="$(API_UV_CACHE)" uv run ruff check .

typecheck:
	pnpm typecheck
	cd apps/api && UV_CACHE_DIR="$(API_UV_CACHE)" uv run mypy src

check: lint typecheck test
