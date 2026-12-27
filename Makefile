# Shortcuts for local setup, checks, running each role, Docker and Terraform.

PYTHON ?= python3
VENV := .venv
BIN := $(VENV)/bin

.PHONY: install lint typecheck test run-api run-scheduler run-worker docker-build docker-up docker-down terraform-format terraform-validate

install:
	$(PYTHON) -m venv $(VENV)
	$(BIN)/pip install -r requirements-dev.txt

lint:
	$(BIN)/ruff format --check .
	$(BIN)/ruff check .

typecheck:
	$(BIN)/python -m mypy app tests

test:
	$(BIN)/python -m pytest

run-api:
	$(BIN)/python -m uvicorn app.api:app

run-scheduler:
	$(BIN)/python -m app.scheduler

run-worker:
	$(BIN)/python -m app.worker

docker-build:
	docker build -t aws-ecs-site-monitor:local .

docker-up:
	docker compose up --build api

docker-down:
	docker compose down

terraform-format:
	terraform fmt -recursive terraform

terraform-validate:
	terraform -chdir=terraform/environments/dev init -backend=false
	terraform -chdir=terraform/environments/dev validate
