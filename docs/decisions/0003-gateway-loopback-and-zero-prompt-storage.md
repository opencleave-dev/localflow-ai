# ADR 0003: Loopback-First Gateway & Zero-Prompt Audit Logging

- **Status**: Accepted
- **Date**: 2026-12-05

## Context
Exposing an unauthenticated OpenAI-compatible local gateway on `0.0.0.0` or storing user prompt payloads in local SQLite introduces security and privacy risks on shared developer laptops or local networks.

## Decision
Bind the gateway strictly to `127.0.0.1` by default, refuse non-loopback startup without at least one hashed Bearer token (`gateway_tokens`), and record only metadata (latency, token counts, selected rule/runtime, HTTP status) in `gateway_audit_logs`.

## Consequences
- Local developer workflows work cleanly out of the box on loopback.
- LAN exposure requires explicit token creation and Bearer auth enforcement.
- Private prompts never touch disk via LocalFlow SQLite history.
