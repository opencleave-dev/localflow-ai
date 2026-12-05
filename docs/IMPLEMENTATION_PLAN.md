# LocalFlow AI — Implementation Plan & Acceptance Checklist

> Tagline: **Run the right open model on the hardware you have.**

## 1. Architecture Overview

LocalFlow AI uses an offline-first split architecture:

1. **Local Companion Service & CLI (`src/localflow/`)** — Python 3.11+ package managed with `uv`, serving a FastAPI typed API (`http://127.0.0.1:8787`) and a Typer/Rich companion CLI (`localflow`).
   - `probe/`: Host hardware detector (OS, CPU, RAM, disks, GPUs, VRAM/driver availability) distinguishing detected facts from estimates, plus deterministic synthetic hardware profiles.
   - `adapters/`: Independently testable `RuntimeAdapter` interface and implementations for **Ollama**, **llama.cpp (`llama-server`)**, **LM Studio**, **vLLM**, and a clearly labeled **Simulated Runtime**.
   - `catalog/`: Offline-first curated open-weight model catalog (`src/localflow/data/catalog.json`), optional online Hugging Face Hub metadata lookup when permitted, and explicit license enforcement.
   - `advisor/`: Transparent fit advisor calculating weights + KV cache + runtime overhead vs. available VRAM/RAM with explicit assumptions, uncertainty warnings, and task/context/latency/privacy scoring.
   - `downloads/`: Safe model download & quantization workflow with explicit storage root validation, verified runtime quantization compatibility checks, SHA-256 verification, progress tracking, and clean cancellation.
   - `benchmark/`: Reproducible benchmark suites with real measurements (TTFT, TPS, prompt TPS, load time, memory delta, deterministic task quality score) strictly separated from simulated runs, persisted in SQLite, with side-by-side comparison and JSON/CSV export.
   - `gateway/`: Rule-based task router, dry-run/explain simulator, and OpenAI-compatible API surface (`/v1/models`, `/v1/chat/completions`, `/v1/embeddings` when supported) bound to `127.0.0.1` by default, with hashed bearer token enforcement for LAN access and zero private prompt persistence.
   - `monitor/`: Live CPU/RAM/disk/GPU telemetry and graceful unsupported-metric reporting.
   - `storage/`: SQLite persistence with WAL mode and schema versioning.
2. **Web Dashboard (`frontend/`)** — React + TypeScript + Vite + Tailwind CSS precision workbench UI communicating with the typed `/api/v1/*` backend (and static-served cleanly from the backend in production or via Vite dev proxy in development).
3. **Documentation, Security & CI (`docs/`, `.github/workflows/`)** — Architecture guide, ADRs (`docs/decisions/`), hardware support matrix, security/privacy guide, MIT license, contributor guides, `.env.example`, and automated GitHub Actions CI.

## 2. Implementation Phases

1. **Phase 1: Backend Project Scaffold & Core Domain Models**
   - Initialize `pyproject.toml`, `uv.lock`, `.env.example`, `.gitignore`, `src/localflow/` package structure, Pydantic v2 typed schemas, and SQLite storage layer.
2. **Phase 2: Hardware Probe, Runtime Adapters & Catalog**
   - Implement host probe (`psutil`, Windows WMI/CIM, `nvidia-smi`, `rocm-smi`, Apple `sysctl`/Metal detection), synthetic profiles, `RuntimeAdapter` implementations (Ollama, llama.cpp, LM Studio, vLLM, Simulated), offline catalog, optional Hugging Face Hub verifier, and license gate.
3. **Phase 3: Fit Advisor, Download Manager, Benchmark Lab, Monitoring & Gateway**
   - Implement transparent memory/fit calculator, safe path-validated download queue, reproducible benchmark suites + side-by-side comparison + JSON/CSV export, live monitoring, rule-based routing + explain view + OpenAI-compatible gateway + auth token hashing, and CLI commands (`probe`, `runtimes`, `advise`, `bench`, `serve`, `doctor`).
4. **Phase 4: Web Cockpit UI**
   - Build responsive, keyboard-accessible React + TypeScript UI covering Overview, Hardware & Runtimes, Model Catalog & Downloads, Fit Advisor, Benchmark Lab, Gateway & Routing, and Security & Support Matrix.
5. **Phase 5: Verification, Screenshots, Documentation & Publication**
   - Comprehensive pytest suite (missing GPU drivers, multi-GPU, insufficient memory, runtime unavailable, interrupted downloads, invalid licenses, offline mode, gateway auth, routing fallback), frontend Vitest + TypeScript + build checks, Playwright end-to-end journey test & screenshot capture, secret scan, documentation (`README.md`, `docs/*`, `LICENSE`, `AGENTS.md`, CI), local git commits, and GitHub publication.

## 3. Acceptance Checklist

- [x] Companion CLI (`localflow probe`, `runtimes`, `advise`, `bench`, `serve`, `doctor`) runs cleanly via `uv run`.
- [x] Hardware probe separates detected facts from estimates and supports synthetic lab profiles.
- [x] Runtime adapters discover Ollama, llama.cpp, LM Studio, vLLM safely without mutating host services, plus an explicitly labeled Simulated Runtime.
- [x] Model catalog ships offline sample metadata, verifies Hugging Face metadata only when online & permitted, and enforces license checks before download.
- [x] Fit advisor explains weights, KV cache, overhead, assumptions, and uncertainty without claiming guarantees.
- [x] Download workflow requires explicit destination path, validates verified quantizations, verifies integrity, and supports cancellation without leaving broken artifacts.
- [x] Benchmark lab executes reproducible tasks, records TTFT, TPS, load time, memory, and quality score, separates `real` vs `simulated`, compares side-by-side, and exports JSON/CSV.
- [x] Monitoring shows host RAM/CPU/disk and GPU metrics where supported, and gracefully flags unsupported metrics.
- [x] Local API gateway binds to `127.0.0.1` by default, requires token auth for LAN access, provides dry-run route explanation, routes by explicit rules with fallback, and serves `/v1/models` and `/v1/chat/completions` for compatible clients.
- [x] SQLite persists benchmark metadata and routing history without storing private prompt bodies by default.
- [x] All automated tests (unit, integration, edge-case matrix, frontend tests, build, and browser E2E) pass and are documented accurately.
- [x] Repository includes `README.md`, `LICENSE`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, `CHANGELOG.md`, `docs/architecture.md`, `docs/hardware-support-matrix.md`, `docs/security-privacy.md`, `docs/decisions/`, `.env.example`, `.github/workflows/ci.yml`, and `AGENTS.md`.
- [ ] Clean git history on `main`, secret scan clean, and published to public GitHub repo `localflow-ai` (or any external gate explicitly documented).
