# LocalFlow AI Architecture

## System Overview

LocalFlow AI splits host-level inspection and inference orchestration from browser rendering so that browser sandboxes never fabricate host hardware or driver metrics.

```text
+-------------------------------------------------------------------+
| Web Cockpit (React + TypeScript + Tailwind, served via Vite/SPA)  |
| - Overview, Hardware & Runtimes, Catalog & Downloads, Advisor,    |
|   Benchmark Lab, Gateway & Routing, Security & Support Matrix     |
+---------------------------------+---------------------------------+
                                  | Typed HTTP/JSON (/api/v1/*)
                                  v
+-------------------------------------------------------------------+
| Companion Service & CLI (`src/localflow/`) — FastAPI + Typer      |
|                                                                   |
|  [probe.py]      OS/CPU/RAM/Disk + nvidia-smi + WMI + Synthetic   |
|  [adapters.py]   Ollama | llama.cpp | LM Studio | vLLM | Sim      |
|  [catalog.py]    Offline JSON catalog + gated HF lookup + License |
|  [advisor.py]    Weights + KV Cache + Overhead + Fit Tiers        |
|  [downloads.py]  Path-safe queue + Quant checks + SHA-256 + Cancel|
|  [benchmark.py]  AST/JSON/Logic rubrics + TTFT/TPS + CSV/JSON     |
|  [gateway.py]    Priority rule router + Explain + Fallback        |
|  [monitor.py]    Host CPU/RAM/Disk + NVML GPU util (graceful N/A) |
|  [storage.py]    SQLite WAL persistence (metadata only)           |
+---------------------------------+---------------------------------+
                                  | Loopback Adapters (trust_env=False)
        +-------------------------+-------------------------+
        v                         v                         v
  Ollama (:11434)       llama-server (:8080)       LM Studio (:1234) / vLLM (:8000)
```

## Key Data Flows

1. **Hardware Probe & Provenance**:
   - `probe_host()` queries OS, CPU, RAM, and disk via `psutil` and native OS queries (`winreg` / Windows CIM / `sysctl` / `/proc/cpuinfo`), plus `nvidia-smi` when available.
   - Every section attaches a `FactSource` (`detected`, `estimated`, `synthetic`, or `unavailable`) so downstream advisor confidence levels reflect true measurement quality.
2. **Runtime Adapter Discovery**:
   - Each `RuntimeAdapter` probes its configured local endpoint with `httpx.AsyncClient(trust_env=False)` so HTTP proxies never intercept `127.0.0.1` loopback calls.
   - `SimulatedRuntimeAdapter` shares the exact `RuntimeAdapter` contract while flagging `is_simulated=True` everywhere.
3. **OpenAI-Compatible Gateway (`/v1/*`)**:
   - Evaluates enabled `RoutingRule`s sorted by priority, resolves primary or fallback runtime, forwards chat/embeddings requests, and returns `X-LocalFlow-Rule`, `X-LocalFlow-Runtime`, `X-LocalFlow-Mode`, and `X-LocalFlow-Fallback` headers.
