# ADR 0001: Offline-First Split Architecture

- **Status**: Accepted
- **Date**: 2026-12-05

## Context
Browser APIs (`navigator.hardwareConcurrency`, WebGPU adapter info) cannot reliably read total physical RAM, exact discrete VRAM, driver versions, or local runtime sockets on localhost.

## Decision
Run a Python 3.11+ companion service and CLI (`src/localflow/`) on `127.0.0.1:8787` paired with a React/TypeScript web cockpit (`frontend/`) and SQLite WAL persistence. Ship an embedded offline model catalog and deterministic synthetic hardware profiles so the complete product works without cloud access or a discrete GPU.

## Consequences
- Hardware detection and runtime probing are independently testable in Python without browser dependencies.
- All telemetry provenance (`detected`, `estimated`, `synthetic`, `unavailable`) is enforced cleanly by Pydantic v2 schemas.
