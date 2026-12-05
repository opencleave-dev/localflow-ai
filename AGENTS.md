# AGENTS.md — Project Guidance for Antigravity Sessions

## Project Identity
- **Name**: LocalFlow AI (`localflow-ai`)
- **Tagline**: *Run the right open model on the hardware you have.*
- **Architecture**: Python 3.11+ FastAPI companion service & CLI (`src/localflow/`) + React/TypeScript/Vite dashboard (`frontend/`) + SQLite WAL persistence (`.localflow/localflow.db`).

## Key Engineering Rules
1. **Truthfulness & Provenance**:
   - Always separate directly detected host hardware facts from estimates (`FactSource`: `detected`, `estimated`, `synthetic`, `unavailable`).
   - Never label simulated runtime outputs or simulated benchmarks as real hardware inference (`is_simulated=True`, `run_mode="simulated"`).
2. **Offline-First & Privacy**:
   - `offline_mode=True` by default: outbound calls to Hugging Face Hub or external download URLs must remain gated behind explicit user opt-in.
   - Local loopback runtime probes (`127.0.0.1`) use `httpx.AsyncClient(trust_env=False)` so system HTTP proxies do not intercept localhost traffic.
   - Never persist private user prompts in SQLite (`gateway_audit_logs` records metadata only).
3. **Gateway Security**:
   - Default bind host is `127.0.0.1`. Non-loopback bindings must require at least one hashed Bearer token in `gateway_tokens`.
4. **Commands & Verification**:
   - Backend sync: `uv sync --python 3.11`
   - Backend checks: `uv run ruff check src tests` · `uv run mypy src` · `uv run pytest -v`
   - Frontend checks: `cd frontend && npm run lint && npm test && npm run build`
   - Start unified app (after frontend build): `uv run localflow serve`
