# LocalFlow AI V3 (`v0.3.0`) — Implementation Plan & Acceptance Checklist

## 1. V3 Objectives

Elevate LocalFlow AI from a single-node model cockpit into a complete, production-ready local AI operations platform with deeper binary inspection, multi-shard transfer support, custom model catalog management, context-scaling benchmarks, side-by-side live model comparisons, standard Prometheus `/metrics` telemetry, and a clean zero-vulnerability frontend supply chain.

## 2. Workstreams

1. **Supply Chain Remediation & Package Hygiene**
   - Upgrade frontend toolchain (`vite`, `vitest`, `@vitejs/plugin-react`) to patched releases clearing all 15 open npm/Dependabot vulnerabilities (`tinypool`, `esbuild`, `vite`, `vitest`, `@vitest/mocker`).
   - Bump backend, CLI, API, and frontend packages to `0.3.0` (`SCHEMA_VERSION = 3`).

2. **Deep GGUF Metadata Parser, Custom Catalog & Local Artifact Manager**
   - **Extended Pure-Python GGUF Reader (`src/localflow/gguf.py`)**: Safely decode bounded KV metadata pairs (`general.architecture`, `general.name`, `<arch>.context_length`) in addition to the 24-byte header and SHA-256 without loading tensor payloads.
   - **SQLite Custom Catalog (`custom_models`)**: Persist user-registered local or verified Hugging Face models (`POST/DELETE /api/v1/catalog/custom`), seamlessly searchable in **Catalog** and ranked inside **Fit Advisor**.
   - **Multi-Shard Transfer Support & Disk Inventory (`src/localflow/downloads.py`, `api.py`)**: Support multi-URL shard downloads + companion `mmproj` resolution (`extra_urls`), list `.gguf` / `.sim-manifest.json` artifacts in `models_dir` (`GET /api/v1/downloads/local-files`), and allow path-confined cleanup (`DELETE /api/v1/downloads/local-files`).

3. **Benchmark Context Sweeps & Side-by-Side Gateway Arena**
   - **Context-Scaling Sweep (`POST /api/v1/benchmarks/sweep`)**: Run deterministic sweeps across multiple context windows (e.g., `4096`, `8192`, `16384`) or runtime targets and export Markdown comparison reports (`/api/v1/benchmarks/export?format=markdown`).
   - **Side-by-Side Gateway Arena (`POST /api/v1/gateway/compare`)**: Execute two `(runtime_id, model_id)` targets against the same prompt with TTFT/TPS metrics and zero SQLite prompt persistence.

4. **Prometheus OpenMetrics Endpoint (`/metrics`)**
   - Serve Prometheus `text/plain; version=0.0.4` diagnostics at `GET /metrics` reporting host CPU/RAM gauges, runtime health gauges, benchmark counts, rate-limit RPM ceiling, and gateway latency/request counters.

5. **Cockpit V3 UI (`frontend/`)**
   - **Catalog & Downloads**: Custom Model Import form, Disk Artifact Inventory with one-click Inspect & Delete, and parsed GGUF architecture/context badges.
   - **Benchmark Lab**: Multi-context Sweep Runner card and Markdown export button.
   - **Gateway & Routing**: Side-by-Side Model Comparison Arena alongside SSE Playground.
   - **Security & Matrix**: Live `/metrics` Prometheus endpoint inspector & SQLite schema version (`v3`) status.

## 3. V3 Acceptance Checklist

- [x] `npm audit` reports zero vulnerabilities in `frontend/` (`vitest@^4.1.12`, `@vitest/mocker@^4.1.12`, `vite@^6.4.6`).
- [x] `inspect_gguf_file()` decodes `general.architecture`, `general.name`, and `<arch>.context_length` from synthetic/real GGUF KV metadata safely and rejects oversized/malformed strings.
- [x] Custom models persist in SQLite (`custom_models`), rank in Fit Advisor, and delete cleanly.
- [x] Multi-shard `extra_urls` downloads verify aggregated SHA-256 integrity, and local artifact scan/delete enforces strict `models_dir` confinement.
- [x] Context sweeps (`POST /api/v1/benchmarks/sweep`), Markdown export, and side-by-side Gateway Arena (`POST /api/v1/gateway/compare`, zero prompt storage) pass backend tests.
- [x] `GET /metrics` emits valid Prometheus OpenMetrics text without leaking prompt content.
- [x] All V1 + V2 + V3 backend tests, `ruff`, strict `mypy`, frontend `tsc`/`vitest`/`vite build`, `uv build`, and browser E2E Overview/Catalog/Benchmarks checks pass (interactive clicks on Security & Arena after IDE restart noted as host Hub limitation; covered by pytest & Vitest).
