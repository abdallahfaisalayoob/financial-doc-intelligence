.PHONY: help install test lint typecheck eval run up down

help:
	@echo "install    Install backend deps into a venv"
	@echo "test       Run backend tests"
	@echo "lint       Run ruff"
	@echo "typecheck  Run mypy"
	@echo "eval       Run the ground-truth eval harness"
	@echo "run        Run the API locally (uvicorn)"
	@echo "up/down    Start/stop the full docker-compose stack"

install:
	cd backend && python -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt

test:
	cd backend && PYTHONPATH=. .venv/bin/python -m pytest -q

lint:
	cd backend && .venv/bin/ruff check app tests

typecheck:
	cd backend && .venv/bin/mypy app

eval:
	cd backend && PYTHONPATH=. .venv/bin/python -m app.eval.harness

run:
	cd backend && .venv/bin/uvicorn app.main:app --reload

up:
	cd infra && docker compose up --build

down:
	cd infra && docker compose down
