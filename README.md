<div align="center">

# LocalFlow AI

**Run the right open model on the hardware you have.**

An offline-first local model operations cockpit that probes host capabilities, discovers inference runtimes, models memory fit transparently, measures reproducible benchmarks, routes tasks by explicit rules, and serves a secure OpenAI-compatible gateway on localhost.

[![CI](https://github.com/opencleave-dev/localflow-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/opencleave-dev/localflow-ai/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-emerald.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB.svg)](pyproject.toml)
[![TypeScript + React](https://img.shields.io/badge/Frontend-React%20%2B%20TypeScript-3178C6.svg)](frontend/package.json)
[![Offline-First](https://img.shields.io/badge/Privacy-Offline--First-10B981.svg)](docs/security-privacy.md)

[Product Tour](#product-tour) · [Quick Start](#quick-start) · [Architecture](#architecture) · [API Reference](docs/api-reference.md) · [Hardware Matrix](docs/hardware-support-matrix.md) · [Security](docs/security-privacy.md)

</div>

---

## Why LocalFlow AI?

Local open-weight AI engineering often relies on guesswork—unclear VRAM math, silent proxy or cloud fallback, and synthetic numbers disguised as hardware benchmarks. LocalFlow AI enforces **provenance and reproducibility** across every layer:

- **Detected Facts vs. Estimates (`FactSource`)**: Separates directly probed host measurements (`nvidia-smi`, `rocm-smi`, `psutil`, `winreg`, `sysctl`) from heuristics (Apple Silicon unified memory estimates, Windows WMI integrated GPU shared RAM) and synthetic reference profiles.
- **Real Hardware vs. Simulated Lab (`run_mode`)**: Ships a deterministic `SimulatedRuntimeAdapter` for CI and GPU-less machines that is **always** labeled `SIMULATED` (`is_simulated=True`) across API headers, SQLite exports, and UI charts.
- **Offline-First & Zero Silent Egress**: Outbound Hugging Face metadata queries and external pulls remain blocked while `offline_mode=true`. Local runtime probes use `trust_env=False` so environment HTTP proxies never hijack `127.0.0.1` loopback traffic, and SQLite never persists private user prompt bodies.

---

## Product Tour

### Operations Cockpit & Live Telemetry Sparklines
Live host vs. synthetic profile switching, offline-mode enforcement indicator, runtime adapter statuses, gateway `p50`/`p95` stats, real-time CPU% SVG sparklines, and honest telemetry reporting (`Unsupported on host` when GPU counters are unavailable).

![LocalFlow AI Operations Cockpit](docs/screenshots/cockpit-overview.png)

### Hardware-Aware Fit Advisor
Transparent stacked memory breakdowns (**Weights + KV Cache (`FP16` / `Q8_0` / `Q4_0`) + Runtime Overhead** vs. available VRAM/RAM), confidence ratings, fit tiers, and expandable calculation assumptions.

![LocalFlow AI Fit Advisor](docs/screenshots/fit-advisor.png)

### Reproducible Benchmark Lab
Canonical deterministic suites (`coding_python_algo`, `structured_json_extract`, `reasoning_logic`, `summarization_compact`) with TTFT, tokens/sec, task quality scoring, side-by-side comparison, and JSON/CSV exports.

![LocalFlow AI Benchmark Lab](docs/screenshots/benchmark-lab.png)

---

## Core Capabilities

| Subsystem | Capabilities | Implementation |
| :--- | :--- | :--- |
| **Hardware Probe** | OS, CPU architecture/threads, RAM, disk, multi-GPU CUDA (`nvidia-smi`), AMD ROCm (`rocm-smi`), Apple Metal unified estimate, Windows CIM iGPU caveats, binary discovery, synthetic lab profiles | [`src/localflow/probe.py`](src/localflow/probe.py) |
| **Runtime Adapters** | Non-invasive discovery & streaming execution for **Ollama**, **llama.cpp (`llama-server`)**, **LM Studio**, **vLLM**, **Apple MLX (`mlx_lm.server`)**, user-registered OpenAI endpoints, and **Simulated Runtime** | [`src/localflow/adapters.py`](src/localflow/adapters.py) |
| **Model Catalog & GGUF Inspector** | Curated offline catalog (`10` models), optional gated Hugging Face Hub lookup, explicit license gate, and pure-Python binary `.gguf` header + SHA-256 verification | [`src/localflow/catalog.py`](src/localflow/catalog.py), [`src/localflow/gguf.py`](src/localflow/gguf.py) |
| **Fit Advisor** | GQA/MHA KV-cache math with selectable `FP16`/`Q8_0`/`Q4_0` precision, weight footprint, overhead margins, task/latency/privacy scoring (`0–100`), explicit uncertainty warnings | [`src/localflow/advisor.py`](src/localflow/advisor.py) |
| **Safe Downloads** | Path-traversal guard, runtime-verified quantization validation, chunked SHA-256 verification, HTTP `206` Range resume, and cancellation with `.part` cleanup | [`src/localflow/downloads.py`](src/localflow/downloads.py) |
| **Benchmark Lab** | Built-in & SQLite-persisted custom suites (`contains_all`, `json_keys`, `regex_match`, `python_ast`), real vs. simulated separation, comparison guard, JSON & CSV export | [`src/localflow/benchmark.py`](src/localflow/benchmark.py) |
| **Local API Gateway & Router** | Priority rules, `/api/v1/routes/explain`, fallback, `/v1/models`, `/v1/chat/completions` (JSON + live SSE), `/v1/embeddings`, RPM rate limiting (`429`), scoped Bearer tokens, `p50`/`p95` stats | [`src/localflow/gateway.py`](src/localflow/gateway.py), [`src/localflow/api.py`](src/localflow/api.py) |
| **SQLite Persistence** | WAL-mode storage for hardware snapshots, benchmarks, rules, downloads, hashed tokens, and metadata-only audit logs | [`src/localflow/storage.py`](src/localflow/storage.py) |

---

## Architecture

```mermaid
flowchart LR
    UI["Web Cockpit (React + TypeScript + Tailwind)"] -->|"/api/v1/* (JSON)"| API["Companion Service (FastAPI + Typer)"]
    SDK["OpenAI SDK / cURL Clients"] -->|"/v1/* (Bearer Auth + SSE)"| API
    API --> Probe["Hardware Probe & Synthetic Profiles"]
    API --> Advisor["Fit Advisor & Catalog"]
    API --> Bench["Benchmark Lab & Monitor"]
    API --> Router["Priority Router & Fallback"]
    API --> DB[("SQLite WAL (.localflow/localflow.db)")]
    Router -->|"trust_env=False (127.0.0.1)"| Runtimes["Ollama · llama-server · LM Studio · vLLM · MLX · Custom OpenAI · Simulated"]
```

Detailed guides:
- [Architecture Overview](docs/architecture.md)
- [HTTP & OpenAI Gateway API Reference](docs/api-reference.md)
- [Hardware Support Matrix](docs/hardware-support-matrix.md)
- [Security & Privacy Guide](docs/security-privacy.md)
- [Implementing Custom Runtime Adapters](docs/contributing-adapters.md)
- [Architecture Decision Records (ADRs)](docs/decisions/0001-offline-first-split-architecture.md)

---

## Quick Start

### Prerequisites
- **Python 3.11+** and [`uv`](https://docs.astral.sh/uv/)
- **Node.js 20+** and `npm`
- *(Optional)* Running local inference daemon: Ollama (`:11434`), `llama-server` (`:8080`), LM Studio (`:1234`), or vLLM (`:8000`)

### Install, Verify & Launch from Clean Clone

```bash
git clone https://github.com/opencleave-dev/localflow-ai.git
cd localflow-ai

# Install locked Python dependencies and build the web UI
uv sync --python 3.11
cd frontend && npm ci && npm run build && cd ..

# Run companion CLI diagnostics
uv run localflow doctor
uv run localflow probe
uv run localflow runtimes
uv run localflow advise --task coding --context 8192

# Launch unified dashboard & OpenAI-compatible gateway on http://127.0.0.1:8787
uv run localflow serve
```

### Companion CLI Reference

| Command | Description |
| :--- | :--- |
| `uv run localflow probe [--profile ID] [--json]` | Inspect host hardware or synthetic profiles with `FactSource` provenance |
| `uv run localflow runtimes [--json]` | Probe Ollama, llama.cpp, LM Studio, vLLM, MLX, custom OpenAI, and Simulated Runtime non-invasively |
| `uv run localflow advise --task coding --context 8192 [--kv-quant FP16|Q8_0|Q4_0]` | Rank open-weight models for your active hardware profile and KV-cache precision |
| `uv run localflow inspect-gguf <file.gguf> [--json]` | Validate local `.gguf` header magic, version, tensor/KV counts, and SHA-256 |
| `uv run localflow bench --runtime simulated --model ...` | Run reproducible benchmark suite and persist metadata to SQLite |
| `uv run localflow token create --label my-client [--scope inference|read|admin]` | Generate a scoped high-entropy `lf_...` Bearer token (stored as SHA-256 hash) |
| `uv run localflow doctor` | Audit bind host, offline enforcement, cloud guard, and SQLite state |
| `uv run localflow serve [--host 127.0.0.1] [--port 8787]` | Start FastAPI dashboard API, SPA server, and `/v1/*` OpenAI gateway |

### OpenAI Python SDK Example

```python
from openai import OpenAI

client = OpenAI(
    base_url="http://127.0.0.1:8787/v1",
    api_key="local-dev",  # use a generated lf_... token when auth mode or LAN bind is enabled
)

response = client.chat.completions.create(
    model="auto",
    messages=[{"role": "user", "content": "Write a Python binary_search function."}],
)
print(response.choices[0].message.content)
```

---

## Development & Verification

Use the provided verification scripts to run formatting, linting, strict type checking, tests, and production builds:

```bash
# Linux / macOS
make verify

# Windows PowerShell
./scripts/verify.ps1
```

Or run individual checks directly:

```bash
uv run ruff check src tests
uv run ruff format --check src tests
uv run mypy src
uv run pytest -v

cd frontend && npm run lint && npm test && npm run build
```

---

## Configuration & Security Defaults

Copy [`.env.example`](.env.example) to `.env` for local overrides (`.env` is gitignored):

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `LOCALFLOW_HOST` | `127.0.0.1` | Bind host (`0.0.0.0` refuses start without registered Bearer tokens) |
| `LOCALFLOW_PORT` | `8787` | Companion HTTP service & gateway port |
| `LOCALFLOW_OFFLINE_MODE` | `true` | Blocks outbound Hugging Face metadata lookups and external artifact pulls |
| `LOCALFLOW_ALLOW_CLOUD_PROVIDERS` | `false` | Blocks `cloud_optional` routing rules unless explicitly opted in |
| `LOCALFLOW_DATA_DIR` | `.localflow` | Local SQLite WAL database directory |
| `LOCALFLOW_MODELS_DIR` | `.localflow/models` | Default explicit destination directory for downloads |
| `LOCALFLOW_MLX_URL` | `http://127.0.0.1:8081` | Endpoint for Apple `mlx_lm.server` discovery & inference |
| `LOCALFLOW_RATE_LIMIT_RPM` | `120` | Sliding-window RPM limit on `/v1/chat/completions` & `/v1/embeddings` (`0` disables) |

See [SECURITY.md](SECURITY.md) for vulnerability disclosure and [docs/security-privacy.md](docs/security-privacy.md) for the full threat model.

---

## Known Limitations & Roadmap

### Known Limitations
- **Integrated GPUs & Apple Silicon**: Windows integrated GPUs (e.g., Intel Iris Xe) and Apple Silicon unified memory do not expose NVML per-process GPU utilization counters; unsupported metrics are flagged `supported=false` rather than guessed.
- **Advisory Fit Modeling**: Fit Advisor memory totals model quantized weights + FP16 KV cache + runtime scratch overhead as transparent heuristics—always validate on target hardware in Benchmark Lab.
- **Direct GGUF Pulls**: Non-simulated pulls support running Ollama daemons (`/api/pull`) and single-file HTTP URLs; multi-shard Hugging Face GGUF direct transfers are planned.

### Roadmap
- Multi-shard Hugging Face GGUF downloader and companion `mmproj` resolution
- OpenTelemetry trace export (`OTLP`) and Prometheus `/metrics` endpoint for gateway monitoring
- Signed release installers and optional Electron/Tauri desktop shell packaging

---

## Governance & License

- [Contributing Guide](CONTRIBUTING.md) · [Code of Conduct](CODE_OF_CONDUCT.md) · [Security Policy](SECURITY.md) · [Changelog](CHANGELOG.md)
- Licensed under the [MIT License](LICENSE).
