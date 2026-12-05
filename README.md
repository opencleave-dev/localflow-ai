# LocalFlow AI

> **Run the right open model on the hardware you have.**

**LocalFlow AI** is an offline-first local model operations cockpit that probes your physical machine's capabilities, discovers installed inference runtimes, estimates memory fit transparently, measures real performance against deterministic task suites, compares runs side-by-side, routes requests by rules, and serves an OpenAI-compatible API gateway on localhost.

---

## Why LocalFlow AI?

Developers running open-weight models locally constantly hit guesswork:
*"Will a 14B Q5_K_M fit at 16K context? Why is my laptop GPU reporting 2 GB VRAM in WMI? Did this quantization actually preserve JSON/code accuracy? What happens when Ollama is stopped?"*

LocalFlow AI replaces marketing claims with reproducible measurements and explicit provenance:
- **Detected facts vs. estimates**: Separates verified host measurements (`nvidia-smi`, `psutil`, `winreg`, `sysctl`) from heuristics (Apple Silicon unified memory estimates, integrated GPU shared RAM) and synthetic reference profiles.
- **Simulated vs. real runs**: Deterministic Simulated Runtime is built in for CI and GPU-less machines and is **always** labeled `SIMULATED` (`run_mode="simulated"`)—never presented as real hardware throughput.
- **Offline-first & zero silent egress**: Outbound Hugging Face metadata lookups and external downloads are blocked while `offline_mode=true`, and SQLite stores benchmark metadata without persisting private prompt bodies.

![LocalFlow AI Operations Cockpit](docs/screenshots/cockpit-overview.png)

---

## Key Features

1. **Hardware Probe (`localflow probe`)**
   - Reports OS, CPU architecture & logical/physical cores, RAM, disk space, GPUs, VRAM/driver availability, and detected runtime binaries (`ollama`, `llama-server`, `llama-cli`, `lms`, `vllm`).
   - Ships synthetic reference profiles (RTX 4070 12 GB, Dual RTX 3090 48 GB, Apple M3 Max 64 GB, 4 GB Constrained Edge Node) for testing and planning across hardware tiers.
2. **Runtime Discovery (`localflow runtimes`)**
   - Non-invasive adapters implementing `RuntimeAdapter` for **Ollama**, **llama.cpp (`llama-server`)**, **LM Studio**, **vLLM**, and **Simulated Runtime**.
   - Inspects versions, loaded models, capability flags (chat, streaming, embeddings, structured outputs), and supported quantizations without mutating host services.
3. **Model Catalog & License Gate**
   - Curated offline catalog (`src/localflow/data/catalog.json`) with parameter counts, KV-cache dimensions, modalities, tasks, quantizations, and license links.
   - Enforces explicit license acceptance before downloading gated models (e.g., Llama 3.1, Llama 3.3, Gemma) and supports optional live Hugging Face Hub lookups when online mode is explicitly enabled.
4. **Transparent Fit Advisor (`localflow advise`)**
   - Estimates quantized weights + FP16 KV cache + runtime overhead for your task, context length, modality, latency priority, and privacy boundary.
   - Outputs explicit fit tiers (`comfortable_vram`, `tight_vram`, `hybrid_offload`, `cpu_only_slow`, `incompatible`), confidence levels, and uncertainty warnings.
5. **Safe Download & Quantization Workflow**
   - Requires explicit storage path (rejecting `..` path traversal) and validates quantization choices against runtime-verified options.
   - Streams progress, checks SHA-256 integrity, and supports clean cancellation with partial `.part` cleanup.
6. **Benchmark Lab (`localflow bench`)**
   - Reproducible prompt suites (`coding_python_algo`, `structured_json_extract`, `reasoning_logic`, `summarization_compact`) evaluated with deterministic AST/JSON/deduction rubrics.
   - Records TTFT, tokens/sec, prompt TPS, load latency, memory metrics (gracefully marked unsupported when unavailable), side-by-side comparison, and JSON/CSV export.
7. **Telemetry Monitoring**
   - Displays CPU, RAM, disk, loaded runtime models, and NVIDIA GPU utilization/VRAM where supported—explicitly reporting `unsupported` when drivers/hardware do not expose GPU telemetry.
8. **Local API Gateway & Task Router (`localflow serve`)**
   - Exposes `/v1/models`, `/v1/chat/completions` (JSON and SSE streaming), and `/v1/embeddings` (capability-gated, returning `501` if the runtime lacks embeddings).
   - Evaluates priority-ordered routing rules with automatic fallback and an interactive **Dry-Run / Explain Route** inspector.
   - Binds to `127.0.0.1` by default, blocks non-loopback startup unless hashed Bearer tokens (`lf_...`) are configured, and logs metadata only (`prompt_content_not_stored`).

---

## Architecture

```text
Web Cockpit (React + TypeScript + Tailwind CSS, served from frontend/dist or Vite dev)
        │
        ▼ /api/v1/* and /v1/* (OpenAI-compatible)
Companion Service & CLI (Python 3.11+ · FastAPI · Typer · SQLite WAL)
 ├── probe.py      Host facts + synthetic profiles
 ├── adapters.py   Ollama | llama.cpp | LM Studio | vLLM | Simulated
 ├── catalog.py    Offline catalog + gated HF lookup + license gate
 ├── advisor.py    Weights + KV cache + overhead + uncertainty
 ├── downloads.py  Path-safe pulls + SHA-256 + cancellation
 ├── benchmark.py  Reproducible suites + real/simulated separation
 ├── gateway.py    Priority rules + explain + fallback
 ├── monitor.py    Host/GPU telemetry with graceful N/A
 └── storage.py    SQLite persistence (zero prompt bodies)
```

See [docs/architecture.md](docs/architecture.md), [docs/hardware-support-matrix.md](docs/hardware-support-matrix.md), [docs/security-privacy.md](docs/security-privacy.md), and [docs/decisions/](docs/decisions/).

---

## Prerequisites

- **Python** 3.11+ and [`uv`](https://docs.astral.sh/uv/)
- **Node.js** 20+ and `npm` (for building or developing the web cockpit)
- Optional local runtimes: Ollama (`11434`), llama.cpp `llama-server` (`8080`), LM Studio (`1234`), or vLLM (`8000`)

---

## Quick Start (Clean Clone)

```bash
# 1. Clone and enter repository
git clone https://github.com/opencleave-dev/localflow-ai.git
cd localflow-ai

# 2. Install Python dependencies from uv.lock
uv sync --python 3.11

# 3. Build the web dashboard
cd frontend
npm ci
npm run build
cd ..

# 4. Run CLI hardware & runtime checks
uv run localflow doctor
uv run localflow probe
uv run localflow runtimes
uv run localflow advise --task coding --context 8192

# 5. Start the dashboard + OpenAI-compatible gateway on http://127.0.0.1:8787
uv run localflow serve
```

Then open **http://127.0.0.1:8787** in your browser.

### Example OpenAI Python SDK Client

```python
from openai import OpenAI

client = OpenAI(
    base_url="http://127.0.0.1:8787/v1",
    api_key="local-dev",  # required by OpenAI SDK; use a generated lf_... token for LAN or auth mode
)

response = client.chat.completions.create(
    model="auto",
    messages=[{"role": "user", "content": "Write a Python binary_search function."}],
)
print(response.choices[0].message.content)
```

---

## Development, Testing & Verification

```bash
# Backend lint, format check, strict type check, and tests
uv run ruff check src tests
uv run ruff format --check src tests
uv run mypy src
uv run pytest -v

# Frontend type check, unit tests, and production build
cd frontend
npm run lint
npm test
npm run build
```

---

## Configuration

Copy `.env.example` to `.env` for local overrides (`.env` is gitignored and must never be committed):

| Variable | Default | Description |
| :--- | :--- | :--- |
| `LOCALFLOW_HOST` | `127.0.0.1` | Bind host (`0.0.0.0` refuses start without generated auth tokens) |
| `LOCALFLOW_PORT` | `8787` | Service and gateway HTTP port |
| `LOCALFLOW_OFFLINE_MODE` | `true` | Blocks outbound Hugging Face lookups and external downloads |
| `LOCALFLOW_ALLOW_CLOUD_PROVIDERS` | `false` | Blocks `cloud_optional` routes unless explicitly enabled |
| `LOCALFLOW_DATA_DIR` | `.localflow` | SQLite DB and state directory |
| `LOCALFLOW_MODELS_DIR` | `.localflow/models` | Default explicit destination directory for model downloads |

---

## Security & Privacy Notes

- Localhost binding (`127.0.0.1`) by default; non-loopback bindings enforce SHA-256-hashed Bearer tokens.
- Loopback runtime probes bypass `HTTP_PROXY` environment variables (`trust_env=False`).
- Private prompt text is never written to SQLite `gateway_audit_logs`.
- See [SECURITY.md](SECURITY.md) and [docs/security-privacy.md](docs/security-privacy.md).

---

## Known Limitations

- **Integrated GPUs & Apple Silicon**: Windows integrated GPUs (e.g. Intel Iris Xe) and Apple Silicon unified memory do not expose NVML-style per-process VRAM utilization counters; LocalFlow marks unsupported telemetry explicitly rather than guessing.
- **Fit Advisor Heuristics**: Memory calculations model GGUF/quantized weights + FP16 KV cache + scratch margin as estimates—always confirm on target hardware with Benchmark Lab.
- **Direct GGUF Downloads**: Non-simulated pulls route directly through a running Ollama daemon (`/api/pull`) or explicit variant URLs; direct unbundled Hugging Face multi-shard GGUF transfers are planned for a future release.

---

## Roadmap

- Live streaming SSE token-by-token inspector inside Benchmark Lab and Gateway Playground
- Multi-shard Hugging Face GGUF direct downloader with resumable HTTP Range support
- Extended runtime adapters for Apple MLX Server and TensorRT-LLM

---

## Contributing & License

Contributions are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) and [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).

Licensed under the [MIT License](LICENSE).
