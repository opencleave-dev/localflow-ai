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
| `GET` | `/api/v1/runtimes` | Non-invasive discovery across Ollama, llama.cpp, LM Studio, vLLM, MLX, custom OpenAI, and Simulated Runtime |
| `GET` | `/api/v1/runtimes/custom` | List SQLite-persisted custom local OpenAI-compatible runtime endpoints |
| `POST` | `/api/v1/runtimes/custom` | Register a custom local OpenAI-compatible runtime (`201 Created`) |
| `DELETE` | `/api/v1/runtimes/custom/{runtime_id}` | Unregister and remove a custom runtime from SQLite |

## 3. Model Catalog & Downloads

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/api/v1/catalog` | Filter offline + SQLite custom catalog (`q`, `task`, `modality`, `license_id`, `runtime_id`) |
| `POST` | `/api/v1/catalog/custom` | Register a custom GGUF / Hugging Face model in SQLite (`admin` auth when enabled, `201`) |
| `DELETE` | `/api/v1/catalog/custom/{model_id}` | Remove a user-registered custom model from SQLite (`204`) |
| `GET` | `/api/v1/catalog/{model_id}` | Full catalog entry, KV dimensions, license URL, and quantization variants |
| `GET` | `/api/v1/catalog/live/huggingface` | Query Hugging Face Hub `/api/models` (returns `403` when `offline_mode=true`) |
| `POST` | `/api/v1/catalog/inspect-gguf` | Inspect local `.gguf` binary header, early KV metadata (`architecture`, `name`, `context_length`), and SHA-256 (LAN mode confines to `models_dir`) |
| `GET` | `/api/v1/downloads` | List queued, active, completed, failed, and cancelled download jobs |
| `POST` | `/api/v1/downloads` | Start download with explicit `destination_dir`, verified `quant`, `accepted_license_id`, optional `extra_urls` shards & `mmproj_url` |
| `GET` | `/api/v1/downloads/local-files` | Scan `models_dir` for `.gguf`, `.mmproj.gguf`, and `.sim-manifest.json` disk artifacts |
| `DELETE` | `/api/v1/downloads/local-files` | Delete local disk artifact strictly confined to `models_dir` (`?path=...`) |
| `POST` | `/api/v1/downloads/{job_id}/cancel` | Cancel active job and clean up temporary `.part` file |

## 4. Fit Advisor & Benchmark Lab

| Method | Path | Description |
| :--- | :--- | :--- |
| `POST` | `/api/v1/advisor/recommend` | Rank catalog models for hardware, task, context, `kv_quant` (`FP16`/`Q8_0`/`Q4_0`), latency, and privacy |
| `GET` | `/api/v1/benchmarks/suites` | List built-in and custom SQLite-persisted deterministic prompt suites |
| `POST` | `/api/v1/benchmarks/suites` | Create a custom deterministic suite (`contains_all`, `json_keys`, `regex_match`, `python_ast`) |
| `DELETE` | `/api/v1/benchmarks/suites/{suite_id}` | Delete a custom suite from SQLite (`400` if built-in, `404` if missing) |
| `GET` | `/api/v1/benchmarks` | List persisted benchmark runs (`?run_mode=real|simulated`) |
| `POST` | `/api/v1/benchmarks/run` | Execute reproducible benchmark suite and store metrics in SQLite |
| `POST` | `/api/v1/benchmarks/sweep` | Execute context-scaling benchmark sweep across multiple `contexts` in one batch (`201`) |
| `GET` | `/api/v1/benchmarks/compare` | Side-by-side comparison (`?run_ids=id1,id2`) with mixed-mode warning if real+simulated |
| `GET` | `/api/v1/benchmarks/export` | Export benchmark runs as `json`, `csv`, or `markdown` (`?format=json|csv|markdown`) |
| `GET` | `/api/v1/benchmarks/{run_id}` | Fetch a single benchmark run with per-case rubric breakdown |
| `DELETE` | `/api/v1/benchmarks/{run_id}` | Delete a stored benchmark run from SQLite |

## 5. Telemetry, Routing & OpenAI-Compatible Gateway

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/api/v1/telemetry` | Host CPU/RAM/disk, active runtime models, and NVIDIA/ROCm GPU metrics (`supported=false` when unavailable) |
| `GET` | `/api/v1/telemetry/history` | In-memory 30-sample ring buffer of CPU/RAM/RPS telemetry snapshots for sparkline rendering |
| `GET` | `/api/v1/routes` | List priority-ordered routing rules |
| `POST` | `/api/v1/routes` | Create routing rule (`403` if `cloud_optional` while `allow_cloud_providers=false`) |
| `PATCH` | `/api/v1/routes/{rule_id}` | Enable/disable routing rule (`?enabled=true|false`) |
| `DELETE` | `/api/v1/routes/{rule_id}` | Delete routing rule |
| `POST` | `/api/v1/routes/explain` | Dry-run trace explaining rule match, privacy enforcement, and fallback resolution |
| `GET` | `/api/v1/gateway/config` | Public gateway bind host, loopback status, and auth status |
| `GET` | `/api/v1/gateway/stats` | Aggregated request totals (real vs simulated), `p50`/`p95` latency, and configured `rate_limit_rpm` |
| `POST` | `/api/v1/gateway/compare` | Side-by-side Model Arena comparing 2–4 `(runtime_id, model_id)` candidates on one prompt (zero prompt storage) |
| `POST` | `/api/v1/gateway/tokens` | Generate high-entropy `lf_...` Bearer token with `scope` (`inference`, `read`, `admin`) |
| `DELETE` | `/api/v1/gateway/tokens/{token_id}` | Revoke Bearer token |
| `GET` | `/api/v1/gateway/logs` | Metadata-only audit log (`prompt_content_not_stored`) |
| `GET` | `/metrics` | Prometheus OpenMetrics (`text/plain; version=0.0.4`) operational metrics without prompt leakage |
| `GET` | `/v1/models` | OpenAI-compatible model listing across online runtimes (`read` scope allowed) |
| `POST` | `/v1/chat/completions` | OpenAI-compatible chat completions (JSON + SSE streaming); enforces inference scope & RPM rate limit (`429`) |
| `POST` | `/v1/embeddings` | OpenAI-compatible embeddings; returns `501` if selected runtime lacks embedding support |

### Gateway Response Headers

Every `/v1/chat/completions` response includes transparent routing and quota headers:
- `X-LocalFlow-Rule`: Matched rule ID (`rule_...` or `explicit`)
- `X-LocalFlow-Runtime`: Executed runtime (`ollama`, `llamacpp`, `lmstudio`, `vllm`, `mlx`, custom, or `simulated`)
- `X-LocalFlow-Mode`: `real` or `simulated`
- `X-LocalFlow-Fallback`: `true` if primary runtime was offline and fallback resolved
- `X-RateLimit-Limit` / `X-RateLimit-Remaining`: Active sliding-window RPM limit and remaining inference requests
