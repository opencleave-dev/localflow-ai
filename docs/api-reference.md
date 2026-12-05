# LocalFlow AI HTTP & OpenAI Gateway API Reference

Base URL (default): `http://127.0.0.1:8787`
Interactive OpenAPI docs: `http://127.0.0.1:8787/docs`

---

## 1. Health & Configuration

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/health` | Service readiness, version, `offline_mode`, and bind host |
| `GET` | `/api/v1/settings` | Inspect offline mode, cloud guard, active hardware profile, and directories |
| `PATCH` | `/api/v1/settings` | Toggle `offline_mode`, `allow_cloud_providers`, or `active_profile_id` |

## 2. Hardware Probe & Runtime Discovery

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/api/v1/hardware` | Active hardware profile (`?profile_id=...&refresh=true`) with provenance badges |
| `GET` | `/api/v1/hardware/profiles` | Live host profile plus deterministic synthetic reference profiles |
| `GET` | `/api/v1/runtimes` | Non-invasive discovery across Ollama, llama.cpp, LM Studio, vLLM, and Simulated Runtime |

## 3. Model Catalog & Downloads

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/api/v1/catalog` | Filter offline catalog (`q`, `task`, `modality`, `license_id`, `runtime_id`) |
| `GET` | `/api/v1/catalog/{model_id}` | Full catalog entry, KV dimensions, license URL, and quantization variants |
| `GET` | `/api/v1/catalog/live/huggingface` | Query Hugging Face Hub `/api/models` (returns `403` when `offline_mode=true`) |
| `GET` | `/api/v1/downloads` | List queued, active, completed, failed, and cancelled download jobs |
| `POST` | `/api/v1/downloads` | Start download with explicit `destination_dir`, verified `quant`, and `accepted_license_id` |
| `POST` | `/api/v1/downloads/{job_id}/cancel` | Cancel active job and clean up temporary `.part` file |

## 4. Fit Advisor & Benchmark Lab

| Method | Path | Description |
| :--- | :--- | :--- |
| `POST` | `/api/v1/advisor/recommend` | Rank catalog models for target hardware, task, context, latency, and privacy |
| `GET` | `/api/v1/benchmarks/suites` | List deterministic prompt suites and evaluation rubrics |
| `GET` | `/api/v1/benchmarks` | List persisted benchmark runs (`?run_mode=real|simulated`) |
| `POST` | `/api/v1/benchmarks/run` | Execute reproducible benchmark suite and store metrics in SQLite |
| `GET` | `/api/v1/benchmarks/compare` | Side-by-side comparison (`?run_ids=id1,id2`) with mixed-mode warning if real+simulated |
| `GET` | `/api/v1/benchmarks/export` | Export benchmark runs as `json` or `csv` (`?format=json|csv`) |
| `GET` | `/api/v1/benchmarks/{run_id}` | Fetch a single benchmark run with per-case rubric breakdown |
| `DELETE` | `/api/v1/benchmarks/{run_id}` | Delete a stored benchmark run from SQLite |

## 5. Telemetry, Routing & OpenAI-Compatible Gateway

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/api/v1/telemetry` | Host CPU/RAM/disk, active runtime models, and NVIDIA GPU metrics (`supported=false` when unavailable) |
| `GET` | `/api/v1/routes` | List priority-ordered routing rules |
| `POST` | `/api/v1/routes` | Create routing rule (`403` if `cloud_optional` while `allow_cloud_providers=false`) |
| `PATCH` | `/api/v1/routes/{rule_id}` | Enable/disable routing rule (`?enabled=true|false`) |
| `DELETE` | `/api/v1/routes/{rule_id}` | Delete routing rule |
| `POST` | `/api/v1/routes/explain` | Dry-run trace explaining rule match, privacy enforcement, and fallback resolution |
| `GET` | `/api/v1/gateway/config` | Public gateway bind host, loopback status, and auth status |
| `POST` | `/api/v1/gateway/tokens` | Generate high-entropy `lf_...` Bearer token (stored as SHA-256 hash) |
| `DELETE` | `/api/v1/gateway/tokens/{token_id}` | Revoke Bearer token |
| `GET` | `/api/v1/gateway/logs` | Metadata-only audit log (`prompt_content_not_stored`) |
| `GET` | `/v1/models` | OpenAI-compatible model listing across online runtimes |
| `POST` | `/v1/chat/completions` | OpenAI-compatible chat completions (JSON + SSE streaming); returns `X-LocalFlow-*` routing headers |
| `POST` | `/v1/embeddings` | OpenAI-compatible embeddings; returns `501` if selected runtime lacks embedding support |

### Gateway Response Headers

Every `/v1/chat/completions` response includes transparent routing headers:
- `X-LocalFlow-Rule`: Matched rule ID (`rule_...` or `explicit`)
- `X-LocalFlow-Runtime`: Executed runtime (`ollama`, `llamacpp`, `lmstudio`, `vllm`, or `simulated`)
- `X-LocalFlow-Mode`: `real` or `simulated`
- `X-LocalFlow-Fallback`: `true` if primary runtime was offline and fallback resolved
