# Security & Privacy Guide

## 1. Localhost-First Network Boundary

- **Default bind**: `LOCALFLOW_HOST=127.0.0.1`, `LOCALFLOW_PORT=8787`.
- **LAN bind guard**: Setting `LOCALFLOW_HOST=0.0.0.0` (or any non-loopback address) refuses application startup unless `LOCALFLOW_LAN_TOKEN_REQUIRED=true` has at least one registered Bearer token (`lf_...`).
- **Token storage**: Tokens are generated using `secrets.token_urlsafe(24)` and stored exclusively as SHA-256 digests (`token_hash`) in SQLite `gateway_tokens`. Plaintext tokens are shown once upon creation.

## 2. Offline-First & Zero Silent Egress

- `LOCALFLOW_OFFLINE_MODE=true` is enabled by default.
- While offline mode is active:
  - Hugging Face Hub metadata lookups (`/api/v1/catalog/live/huggingface`) return `HTTP 403`.
  - Non-simulated remote model downloads are blocked.
- `LOCALFLOW_ALLOW_CLOUD_PROVIDERS=false` is enforced by default, preventing creation of `cloud_optional` routes and keeping `strict_local` workloads strictly on loopback runtimes.
- Local runtime probes set `httpx.AsyncClient(trust_env=False)` so corporate or sandbox `HTTP_PROXY` settings cannot capture or redirect `127.0.0.1` traffic.

## 3. Zero Private Prompt Persistence

- SQLite (`localflow.db`) records:
  - Hardware profile snapshots
  - Reproducible benchmark metrics & public suite scores
  - Routing rules & download job metadata
  - `gateway_audit_logs` containing timestamp, endpoint, rule ID, runtime, model, latency, status code, and token counts—**never** prompt message text or completion bodies.

## 4. Download & License Safety

- Destination directories reject null bytes and relative `..` path traversal segments.
- Models with restricted licenses (such as `llama3.1`, `llama3.3`, `gemma`) require explicit license identifier acknowledgment before download starts.
- Artifacts without a verified open license identifier (`unknown`, `unspecified`, `none`) are blocked.
- Downloads verify SHA-256 digests when expected hashes are available and clean up `.part` files upon cancellation or failure.
