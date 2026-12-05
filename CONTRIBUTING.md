# Contributing to LocalFlow AI

Thank you for helping make local open-weight model operations transparent and reproducible!

## Development Setup

### Prerequisites
- Python 3.11+ and [`uv`](https://docs.astral.sh/uv/)
- Node.js 20+ and `npm`

### Install & Run Locally

```bash
# Backend + CLI
uv sync --python 3.11

# Frontend
cd frontend && npm ci && cd ..

# Run backend tests, lint, and type checks
uv run ruff check src tests
uv run mypy src
uv run pytest -v

# Run frontend type checks, unit tests, and production build
cd frontend && npm run lint && npm test && npm run build
```

## Adding a New Runtime Adapter

1. Subclass `RuntimeAdapter` in `src/localflow/adapters.py`.
2. Implement `probe()` (non-invasive discovery only—never launch or mutate daemons unexpectedly) and `chat_completion()`.
3. Declare accurate `RuntimeCapability` flags (`embeddings`, `streaming`, `structured_outputs`, etc.) and verified `supported_quantizations`.
4. Add unit tests using `httpx.MockTransport` covering online discovery, error handling, and capability limits.

## Pull Request Standards

- Keep hardware facts clearly separated from estimates (`FactSource`).
- Never mark simulated results as real hardware inference (`is_simulated=True`, `run_mode="simulated"`).
- Never persist private prompt contents in SQLite by default.
- Ensure `ruff`, `mypy`, `pytest`, `tsc`, `vitest`, and `vite build` pass before opening a PR.
