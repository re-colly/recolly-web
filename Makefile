.PHONY: install dev up down migrate test test-permissions test-injection lint fmt verify smoke build prod-migrate prod-up

PYTHON ?= python3
BASE_URL ?= http://localhost:8000

install:
	cd backend && $(PYTHON) -m venv .venv && .venv/bin/pip install -e ".[dev]"

dev:
	cd backend && .venv/bin/python -m uvicorn app.main:app --reload --port 8000

up:
	docker compose up -d postgres redis

down:
	docker compose down

migrate:
	cd backend && .venv/bin/python -m alembic upgrade head

test:
	cd backend && .venv/bin/python -m pytest -q

test-permissions:
	cd backend && .venv/bin/python -m pytest -q -m permissions

test-injection:
	cd backend && .venv/bin/python -m pytest -q tests/test_agent_injection.py

lint:
	cd backend && .venv/bin/ruff check app tests

fmt:
	cd backend && .venv/bin/ruff format app tests

smoke:
	cd backend && .venv/bin/python ../scripts/smoke_test.py --base-url $(BASE_URL)

build:
	docker build -t recolly-backend:local backend

prod-migrate:
	docker compose -f docker-compose.prod.yml --profile release run --rm migrate

prod-up:
	docker compose -f docker-compose.prod.yml up -d api worker

verify: lint test test-permissions test-injection
