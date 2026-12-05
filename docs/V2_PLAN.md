# LocalFlow AI V2 (`v0.2.0`) — Implementation Plan & Acceptance Checklist

## 1. V2 Objectives

Build on the verified V1 foundation to expand hardware vendor coverage, support real streaming across adapters and the UI, handle local `.gguf` inspection and resumable transfers, unlock KV-cache quantization modeling and custom benchmark suites, and strengthen local API gateway observability and rate protection.

## 2. Workstreams

1. **Multi-Vendor GPU & Expanded Runtime Ecosystem**
   - **AMD ROCm Probe & Telemetry**: Parse `rocm-smi --showmeminfo vram --showuse --json` in `probe.py` and `monitor.py`, plus synthetic AMD RX 7900 XTX 24 GB profile (`synthetic-rx7900xtx-24`).
   - **Apple MLX Server Adapter**: Implement `MLXServerAdapter` for `mlx_lm.server` (`/health`, `/v1/models`, `/v1/chat/completions` JSON + SSE).
   - **Custom Local OpenAI Runtime Registration**: Persist user-registered local OpenAI-compatible endpoints (e.g. `tabbyAPI`, `koboldcpp`, `SGLang`, `LocalAI`) in SQLite (`custom_runtimes`) with `GenericOpenAIAdapter` and `trust_env=False`.
   - **Real Token-by-Token Adapter Streaming**: Add NDJSON streaming to `OllamaAdapter` and SSE `stream=True` parsing to `LlamaCppAdapter`, `LMStudioAdapter`, `VLLMAdapter`, `MLXServerAdapter`, and `GenericOpenAIAdapter`.

2. **KV-Cache Quantization, GGUF Inspector & Resumable Downloads**
   - **KV-Cache Precision Advisor**: Support `kv_quant` (`FP16`, `Q8_0`, `Q4_0`) in `FitRequest` and `recommend_models()`, displaying KV savings and accuracy trade-offs.
   - **Local `.gguf` Binary Header Inspector**: Pure-Python GGUF header parser (`src/localflow/gguf.py`) validating `GGUF` magic bytes, version, tensor count, KV metadata count, and SHA-256 with path-traversal protection.
   - **HTTP Range Resume**: Support resumable partial downloads (`Range: bytes=<offset>-`, `206 Partial Content`) in `DownloadManager`.

3. **Custom Benchmark Suites, Gateway Stats & Protection**
   - **Custom Reproducible Benchmark Suites**: Persist user-authored suites in SQLite (`custom_suites`) with deterministic evaluators (`contains_all`, `json_keys`, `regex_match`, `python_ast`).
   - **Gateway Stats, Rate Limiting & Scoped Tokens**: Sliding-window RPM rate limiter (`429 Too Many Requests` + `Retry-After`), `GET /api/v1/gateway/stats` (`p50`/`p95` latency, mode counts), token scopes (`inference`, `read`, `admin`), and telemetry history ring buffer (`GET /api/v1/telemetry/history`).

4. **Cockpit V2 UI Enhancements**
   - Live CPU/RAM SVG sparklines and Gateway p50/p95 KPI in **Overview**
   - Custom local runtime registration panel in **Hardware & Runtimes**
   - Local `.gguf` header inspector in **Catalog & Downloads**
   - KV-cache precision toggle in **Fit Advisor**
   - Custom Suite Builder in **Benchmark Lab**
   - Live SSE Streaming Gateway Playground with TTFT timer & analytics in **Gateway & Routing**

## 3. V2 Acceptance Checklist

- [x] `rocm-smi` parsing detects AMD VRAM/utilization cleanly in probe, monitor, and tests.
- [x] `MLXServerAdapter` and SQLite-persisted custom OpenAI runtimes probe and stream cleanly.
- [x] Fit Advisor supports `FP16` / `Q8_0` / `Q4_0` KV-cache quantization modeling.
- [x] Pure-Python `.gguf` inspector validates real binary headers and rejects corrupted/non-GGUF or path-escaping files.
- [x] `DownloadManager` resumes `.part` transfers when server returns `206 Partial Content`.
- [x] Custom benchmark suites run, evaluate deterministically, persist in SQLite, and clean up via DELETE.
- [x] Gateway enforces RPM rate limiting (`429`), scoped tokens, and computes accurate `p50`/`p95` stats without storing private prompts.
- [x] Frontend V2 UI renders live sparklines, SSE streaming playground, GGUF inspector, KV selector, and custom runtime/suite builders cleanly (including UI delete for custom suites).
- [x] Local verification gates (`scripts/verify.ps1`, `uv build`, V2 tests, browser E2E checks) pass; CI verifies on push to `main`.
