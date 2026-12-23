.PHONY: install lint format test check up down

install:
	uv sync

lint:
	uv run ruff check .

format:
	uv run ruff format .

test:
	uv run pytest

# The same steps as CI.
check:
	uv run ruff check .
	uv run ruff format --check .
	uv run pytest

up:
	docker compose up --build -d

down:
	docker compose down
