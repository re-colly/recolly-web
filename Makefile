.PHONY: dev up down migrate test test-permissions lint fmt verify

dev:
	cd backend && uvicorn app.main:app --reload --port 8000

up:
	docker compose up -d postgres redis

down:
	docker compose down

migrate:
	cd backend && alembic upgrade head

test:
	cd backend && pytest -q

test-permissions:
	cd backend && pytest -q -m permissions

lint:
	cd backend && ruff check .

fmt:
	cd backend && ruff format .

verify: lint test
