.PHONY: sync dev serve test lint typecheck build verify clean

sync:
	uv sync --python 3.11
	cd frontend && npm ci

lint:
	uv run ruff check src tests
	uv run ruff format --check src tests
	cd frontend && npm run lint

typecheck:
	uv run mypy src
	cd frontend && npm run lint

test:
	uv run pytest -v
	cd frontend && npm test

build:
	cd frontend && npm run build
	uv build

verify: lint typecheck test build

serve:
	uv run localflow serve --host 127.0.0.1 --port 8787

clean:
	rm -rf dist build .pytest_cache .mypy_cache .ruff_cache frontend/dist
