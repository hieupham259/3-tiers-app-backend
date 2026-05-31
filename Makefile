# Convenience targets. None of them download new packages on their own; the
# install step is left explicit so the developer chooses when to mutate their
# Python environment.

.PHONY: help install install-dev dev migrate revision test lint fmt typecheck \
        docker-build docker-up docker-down clean

help:
	@echo "Common targets:"
	@echo "  install        - pip install runtime deps (you choose when to run this)"
	@echo "  install-dev    - pip install runtime + dev/test deps"
	@echo "  dev            - run uvicorn locally with reload"
	@echo "  migrate        - alembic upgrade head"
	@echo "  revision m=    - alembic revision --autogenerate -m \"$(m)\""
	@echo "  test           - pytest"
	@echo "  lint           - ruff check ."
	@echo "  fmt            - ruff format ."
	@echo "  typecheck      - mypy app"
	@echo "  docker-build   - docker compose build"
	@echo "  docker-up      - docker compose up --build"
	@echo "  docker-down    - docker compose down -v"

install:
	pip install -e .

install-dev:
	pip install -e ".[dev]"

dev:
	uvicorn app.main:app --reload --host 0.0.0.0 --port 8080

migrate:
	alembic upgrade head

revision:
	@if [ -z "$(m)" ]; then echo "usage: make revision m=\"message\""; exit 2; fi
	alembic revision --autogenerate -m "$(m)"

test:
	pytest

lint:
	ruff check .

fmt:
	ruff format .

typecheck:
	mypy app

docker-build:
	docker compose build

docker-up:
	docker compose up --build

docker-down:
	docker compose down -v

clean:
	rm -rf .pytest_cache .ruff_cache .mypy_cache .coverage htmlcov dist build *.egg-info
