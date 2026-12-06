# Changelog

All notable changes to LocalFlow AI are documented in this file.

## [0.3.1] - 2026-12-06

### Improved & Hardened
- **Multi-Shard `.part` Cleanup & Atomic `mmproj` (`localflow.downloads`)**: Tracked all multi-shard and vision projector temporary `.part` files across failure and cancellation paths so zero partial files remain on disk, plus enforced `http://`/`https://` download URL validation.
- **Extended GGUF Metadata Inspector (`localflow.gguf`, `localflow.cli`, `frontend/`)**: Added `general.file_type` quantization mapping (`Q4_K_M`, `Q8_0`, `F16`, `BF16`, etc.) and bounded skipping over small scalar arrays (`<= 256` items) without stalling before context metadata.
- **Concurrent Gateway Arena & Authenticated `/metrics` (`localflow.api`)**: Parallelized Arena candidate evaluations via `asyncio.gather()` with fastest-TPS highlighting in the UI, enforced `read`-scope Bearer auth on `GET /metrics` when auth is enabled, and added license/URL validation on `POST /api/v1/catalog/custom`.
- **Catalog & Downloads Ergonomics (`frontend/`)**: Added 1-click `Pre-fill Import` on Hugging Face Hub search cards and a `Refresh` trigger for Local Disk Artifacts.

## [0.3.0] - 2026-12-06

### Added
- **Deep Bounded GGUF Metadata Parser (`localflow.gguf`)**: Safely decodes early GGUF KV entries (`general.architecture`, `general.name`, `<arch>.context_length`) without loading tensor payloads, exposed in the CLI, API, and Catalog Inspector.
- **Custom Model Catalog Persistence (`localflow.storage`, `localflow.catalog`, `localflow.api`)**: Upgraded SQLite store to `SCHEMA_VERSION = 3` with `custom_models` persistence (`POST/DELETE /api/v1/catalog/custom`), merged seamlessly into catalog search, downloads, and Fit Advisor ranking.
- **Multi-Shard Transfers, Companion `mmproj` & Disk Artifact Inventory (`localflow.downloads`, `localflow.api`)**: Added `extra_urls` shard streaming + companion vision projector downloads (`mmproj_url`) with aggregated SHA-256 verification, plus `GET/DELETE /api/v1/downloads/local-files` confined strictly within `models_dir`.
- **Context-Scaling Benchmark Sweeps & Markdown Reports (`localflow.benchmark`, `localflow.cli`, `localflow.api`)**: Added `POST /api/v1/benchmarks/sweep`, `localflow sweep` CLI command, and `/api/v1/benchmarks/export?format=markdown`.
- **Side-by-Side Gateway Model Arena (`localflow.api`, `frontend/`)**: Added `POST /api/v1/gateway/compare` to compare multiple `(runtime_id, model_id)` pairs side-by-side on latency and output with zero SQLite prompt persistence.
- **Prometheus OpenMetrics Exporter (`localflow.metrics`, `localflow.api`)**: Added `GET /metrics` (`text/plain; version=0.0.4`) exposing host CPU/RAM, runtime online gauges, rate-limit ceilings, and gateway latency percentiles.
- **Cockpit V3 UI (`frontend/`)**: Added Custom Model Import, Local Disk Artifacts inventory with quick-inspect & delete, Benchmark Context Sweep (`4K/8K/16K`) runner & Markdown export, Side-by-Side Gateway Arena, AMD ROCm & Apple MLX Support Matrix rows, and Prometheus `/metrics` preview.

### Security
- **Zero Open npm Vulnerabilities (`frontend/`)**: Upgraded `vitest` (`^4.1.12`), `@vitest/mocker` (`^4.1.12`), and `vite` (`^6.4.6`) to eliminate all 15 open Dependabot/npm advisories (`npm audit`: 0 vulnerabilities).

## [0.2.1] - 2026-12-05

### Security & Reliability
- **GGUF Inspector Fast-Fail & LAN Confinement (`localflow.gguf`, `localflow.api`)**: Validate 24-byte `GGUF` magic headers before full-file SHA-256 hashing (`skipped-invalid-gguf` on malformed headers), and confine HTTP GGUF path inspection to `models_dir` when bound outside localhost.
- **Custom Runtime Offline SSRF Guard (`localflow.api`)**: Reject non-loopback custom runtime URLs with HTTP `403` whenever `offline_mode=true`.
- **Control-Plane RBAC (`admin` Scope) & SPA Traversal Guard (`localflow.api`)**: Enforce `admin` scope on mutating control-plane endpoints (`PATCH /api/v1/settings`, tokens, routes, custom runtimes/suites) when token auth is active, and verify resolved static paths remain inside `frontend/dist`.
- **Gateway Streaming Resilience & Rate-Limit Headers (`localflow.api`)**: Expose live `X-RateLimit-Limit`, `X-RateLimit-Remaining`, and dynamic `Retry-After` headers; log streamed completion tokens accurately and recover gracefully (`503` audit + SSE error chunk) if a backend adapter disconnects mid-stream.

### UI & Ergonomics
- **Live Version Badge, Dual Telemetry Sparklines & Session Token Ergonomics (`frontend/`)**: Sync header version dynamically from `/health`, display side-by-side `CPU%` and `RAM%` sparklines in Overview, add one-click SHA-256 copy in GGUF Inspector, and add scope documentation + one-click `Use Token` session binding in Gateway & Routing.

## [0.2.0] - 2026-12-05

### Added
- **AMD ROCm Support (`localflow.probe`, `localflow.monitor`)**: Added `rocm-smi --showmeminfo vram --showuse --json` GPU discovery and live VRAM/utilization telemetry, plus the synthetic `synthetic-rx7900xtx-24` hardware profile.
- **Apple MLX & Custom OpenAI Runtimes (`localflow.adapters`, `localflow.api`)**: Added `MLXServerAdapter` (`mlx_lm.server`) and SQLite-persisted user-registered local OpenAI-compatible runtimes (`GenericOpenAIAdapter`, `GET/POST/DELETE /api/v1/runtimes/custom`).
- **True Multi-Adapter Streaming (`localflow.adapters`)**: Added NDJSON streaming to `OllamaAdapter` and real SSE streaming across `LlamaCppAdapter`, `LMStudioAdapter`, `VLLMAdapter`, `MLXServerAdapter`, and `GenericOpenAIAdapter`.
- **KV-Cache Precision Advisor (`localflow.advisor`, `localflow.cli`)**: Added `kv_quant` (`FP16`, `Q8_0`, `Q4_0`) modeling across API and `--kv-quant` CLI with explicit accuracy/memory trade-off notes.
- **Pure-Python GGUF Inspector (`localflow.gguf`, `localflow.cli`)**: Added zero-dependency 24-byte header validation, version/tensor/KV count reporting, streaming SHA-256 verification, and path-traversal guards (`POST /api/v1/catalog/inspect-gguf`, `localflow inspect-gguf`).
- **Resumable Range Downloads (`localflow.downloads`)**: Added HTTP `Range: bytes=<offset>-` and `206 Partial Content` `.part` resumption preserving streaming SHA-256 verification.
- **Custom Benchmark Suites & Gateway Controls (`localflow.benchmark`, `localflow.storage`, `localflow.api`)**: Added SQLite-persisted custom deterministic benchmark suites (`POST/DELETE /api/v1/benchmarks/suites`), telemetry history ring buffer (`GET /api/v1/telemetry/history`), sliding-window RPM rate limiting (`429` + `Retry-After`), scoped Bearer tokens (`inference`, `read`, `admin`), and gateway `p50`/`p95` latency analytics (`GET /api/v1/gateway/stats`).
- **Cockpit V2 UI (`frontend/`)**: Added live CPU/RAM SVG sparklines, custom runtime registration, KV-cache selector, GGUF header inspector, Custom Benchmark Suite Builder (with create & delete), and live SSE streaming Gateway Playground.

## [0.1.1] - 2026-12-05

### Improved
- **Gateway Input & Model Matching**: Added strict `400`/`422` validation for malformed `/v1/chat/completions` payloads, exact discovered-model matching (without requiring `runtime/` prefix), `503` error audit logging, and true multi-chunk SSE streaming in `SimulatedRuntimeAdapter`.
- **Benchmark Lab & Hardware Inspector**: Added `GET`/`DELETE /api/v1/benchmarks/{run_id}`, expandable per-case rubric breakdowns and run deletion in the UI, quick-pick model suggestions, live 5-second Overview telemetry polling, detected host binary display, and Bearer token input + cURL snippet toggle in the Gateway Tester.

## [0.1.0] - 2026-12-05

### Added
- **Hardware Probe & Synthetic Profiles (`localflow.probe`)**: Cross-platform inspection of OS, CPU, RAM, disk, NVIDIA CUDA (`nvidia-smi`), Apple Metal estimates, Windows CIM GPUs, and installed runtime binaries with `detected` vs `estimated` vs `unavailable` vs `synthetic` provenance.
- **Runtime Adapter Interface (`localflow.adapters`)**: Non-invasive discovery and OpenAI-normalized inference for Ollama, llama.cpp (`llama-server`), LM Studio, vLLM, and a clearly badged deterministic Simulated Runtime.
- **Offline-First Model Catalog & License Gate (`localflow.catalog`)**: Curated 10-model catalog with GGUF/AWQ/FP16 metadata, license verification, and optional Hugging Face Hub lookup blocked when `offline_mode=true`.
- **Transparent Fit Advisor (`localflow.advisor`)**: Weights + FP16 KV-cache + runtime overhead calculation with fit tiers, confidence levels, assumptions, and uncertainty warnings.
- **Safe Download Workflow (`localflow.downloads`)**: Explicit path validation, runtime-verified quantization selection, SHA-256 verification, and cancellation cleanup.
- **Reproducible Benchmark Lab (`localflow.benchmark`)**: Canonical deterministic task suites measuring TTFT, TPS, load latency, and task quality score, strictly separating `real` vs `simulated` runs with side-by-side comparison and JSON/CSV export.
- **Local API Gateway & Router (`localflow.gateway`, `localflow.api`)**: Priority-based routing with dry-run explainability, automatic fallback, loopback default bind, hashed Bearer tokens for LAN access, `/v1/models`, `/v1/chat/completions` (JSON + SSE), and `/v1/embeddings` capability gating.
- **Web Cockpit Dashboard (`frontend/`)**: Responsive React + TypeScript + Tailwind UI with keyboard navigation and 7 operational views.
