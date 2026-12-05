# ADR 0002: Runtime Adapter Abstraction & Simulated Runtime Separation

- **Status**: Accepted
- **Date**: 2026-12-05

## Context
Developers run heterogeneous local servers (Ollama, llama.cpp `llama-server`, LM Studio, vLLM) with diverging REST endpoints, capability support, and telemetry fields. CI environments also require deterministic tests without GPUs or running inference servers.

## Decision
Define an abstract `RuntimeAdapter` interface in `src/localflow/adapters.py` with explicit `RuntimeCapability` declarations (`embeddings`, `streaming`, `structured_outputs`, etc.) and a `SimulatedRuntimeAdapter` that always sets `is_simulated=True` and `run_mode="simulated"`.

## Consequences
- Adding a new runtime requires subclassing `RuntimeAdapter` without changing the Fit Advisor, Benchmark Lab, or Gateway.
- Unsupported capabilities (such as embeddings on `llama-server` in this adapter) fail loudly with `HTTP 501` rather than returning fabricated outputs.
- Simulated benchmarks and outputs are visually and programmatically separated from real hardware runs.
