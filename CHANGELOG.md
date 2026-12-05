# Changelog

All notable changes to LocalFlow AI are documented in this file.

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
