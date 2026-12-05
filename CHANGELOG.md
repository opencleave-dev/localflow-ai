# Changelog

All notable changes to LocalFlow AI are documented in this file.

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
