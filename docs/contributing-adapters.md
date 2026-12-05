# Implementing a Custom Runtime Adapter

LocalFlow AI isolates every inference backend behind `RuntimeAdapter` in `src/localflow/adapters.py`.

## Adapter Contract

```python
from localflow.adapters import RuntimeAdapter
from localflow.schemas import RuntimeCapability, RuntimeStatus

class MyCustomAdapter(RuntimeAdapter):
    runtime_id = "my_runtime"
    display_name = "My Runtime"
    adapter_kind = "custom_http"
    is_simulated = False
    supported_quantizations = ["Q4_K_M", "Q8_0"]

    async def probe(self) -> RuntimeStatus:
        # Use httpx.AsyncClient(trust_env=False) for loopback URLs!
        ...

    async def chat_completion(
        self,
        model: str,
        messages: list[dict[str, Any]],
        max_tokens: int = 256,
        temperature: float = 0.0,
    ) -> dict[str, Any]:
        ...
```

## Design Rules

1. **Non-invasive probing**: `probe()` must never start, restart, or kill host daemons. Return `status="offline"` or `status="installed_stopped"` on connection errors.
2. **Bypass HTTP proxies for localhost**: Instantiate `httpx.AsyncClient(timeout=..., trust_env=False)` so system `HTTP_PROXY` settings do not hijack `127.0.0.1` health checks.
3. **Accurate capability flags**: Only set `capabilities.embeddings = True` (or `vision`, `tool_calling`, `structured_outputs`) when the backend actually implements that feature; otherwise let `create_embedding` raise `CapabilityNotSupportedError` (`HTTP 501`).
4. **MockTransport tests**: Add unit tests in `tests/test_adapters_and_catalog.py` using `httpx.MockTransport` covering online discovery, timing metric extraction, and connection refusal handling.
