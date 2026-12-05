"""Inference runtime adapter interface and official-API-grounded implementations.

Supports non-invasive discovery and inference for:
- Ollama (localhost:11434)
- llama.cpp server (localhost:8080)
- LM Studio (localhost:1234)
- vLLM OpenAI-compatible server (localhost:8000)
- Simulated Runtime (explicitly labeled is_simulated=True for deterministic testing)
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any, Literal

import httpx

from localflow.config import Settings
from localflow.schemas import DiscoveredModel, RuntimeCapability, RuntimeStatus


class RuntimeAdapterError(Exception):
    """Raised when a runtime cannot fulfill a request safely."""


class CapabilityNotSupportedError(RuntimeAdapterError):
    """Raised when a selected runtime does not support a requested endpoint/capability."""


async def _stream_openai_sse(
    client: httpx.AsyncClient,
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str] | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Shared SSE streaming parser for OpenAI-compatible /v1/chat/completions backends."""
    async with client.stream("POST", url, headers=headers or {}, json=payload) as resp:
        if resp.status_code != 200:
            body = await resp.aread()
            raise RuntimeAdapterError(
                f"Upstream streaming failed ({resp.status_code}): {body.decode('utf-8', 'replace')}"
            )
        async for line in resp.aiter_lines():
            trimmed = line.strip()
            if not trimmed or not trimmed.startswith("data:"):
                continue
            raw_data = trimmed[5:].strip()
            if raw_data == "[DONE]":
                break
            try:
                chunk = json.loads(raw_data)
            except json.JSONDecodeError:
                continue
            choice = (chunk.get("choices") or [{}])[0]
            delta = (choice.get("delta") or {}).get("content")
            if delta:
                yield {"delta": str(delta), "finish_reason": choice.get("finish_reason")}


class RuntimeAdapter(ABC):
    """Extensible interface for local inference runtime discovery and execution."""

    runtime_id: str
    display_name: str
    adapter_kind: str
    is_simulated: bool = False
    supported_quantizations: list[str]

    @abstractmethod
    async def probe(self) -> RuntimeStatus:
        """Discover runtime version, availability, and installed/loaded models without mutating state."""

    @abstractmethod
    async def chat_completion(
        self,
        model: str,
        messages: list[dict[str, Any]],
        max_tokens: int = 256,
        temperature: float = 0.0,
    ) -> dict[str, Any]:
        """Run a non-streaming completion and return normalized text + timing metadata."""

    async def stream_chat_completion(
        self,
        model: str,
        messages: list[dict[str, Any]],
        max_tokens: int = 256,
        temperature: float = 0.0,
    ) -> AsyncIterator[dict[str, Any]]:
        """Default streaming fallback yielding one normalized chunk if runtime doesn't override."""
        result = await self.chat_completion(
            model=model,
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
        )
        content = str(result.get("content", ""))
        yield {
            "delta": content,
            "finish_reason": "stop",
            "usage": result.get("usage", {}),
            "timings": result.get("timings", {}),
        }

    async def _stream_openai_endpoint(
        self,
        client: httpx.AsyncClient,
        close_after: bool,
        url: str,
        model: str,
        messages: list[dict[str, Any]],
        max_tokens: int,
        temperature: float,
        headers: dict[str, str] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        try:
            async for chunk in _stream_openai_sse(
                client=client,
                url=url,
                headers=headers,
                payload={
                    "model": model,
                    "messages": messages,
                    "max_tokens": max_tokens,
                    "temperature": temperature,
                    "stream": True,
                },
            ):
                yield chunk
        except httpx.HTTPError as exc:
            raise RuntimeAdapterError(f"{self.display_name} streaming failed: {exc}") from exc
        finally:
            if close_after:
                await client.aclose()

    async def create_embedding(self, model: str, input_text: str | list[str]) -> dict[str, Any]:
        raise CapabilityNotSupportedError(
            f"Runtime '{self.runtime_id}' does not support embeddings in this adapter."
        )


class OllamaAdapter(RuntimeAdapter):
    """Adapter for Ollama REST API (/api/version, /api/tags, /api/ps, /api/chat, /api/embed)."""

    runtime_id = "ollama"
    display_name = "Ollama"
    adapter_kind = "ollama_rest"
    is_simulated = False
    supported_quantizations = ["Q4_K_M", "Q4_0", "Q5_K_M", "Q8_0", "FP16"]

    def __init__(
        self,
        endpoint: str,
        binary_path: str | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.endpoint = endpoint.rstrip("/")
        self.binary_path = binary_path
        self._client = client

    def _make_client(self, timeout: float = 2.5) -> httpx.AsyncClient:
        return self._client or httpx.AsyncClient(timeout=timeout, trust_env=False)

    async def probe(self) -> RuntimeStatus:
        now = datetime.now(UTC)
        caps = RuntimeCapability(
            chat_completions=True,
            streaming=True,
            embeddings=True,
            structured_outputs=True,
            tool_calling=True,
            vision=True,
            model_pull=True,
            live_memory_metrics=True,
        )
        close_after = self._client is None
        client = self._make_client(timeout=1.5)
        try:
            ver_resp = await client.get(f"{self.endpoint}/api/version")
            if ver_resp.status_code != 200:
                return RuntimeStatus(
                    runtime_id=self.runtime_id,
                    display_name=self.display_name,
                    adapter_kind=self.adapter_kind,
                    is_simulated=False,
                    status="error",
                    endpoint=self.endpoint,
                    binary_path=self.binary_path,
                    capabilities=caps,
                    supported_quantizations=self.supported_quantizations,
                    notes=["Ollama endpoint responded with non-200 status."],
                    last_checked=now,
                    error=f"HTTP {ver_resp.status_code} from /api/version",
                )
            version = str(ver_resp.json().get("version", "unknown"))

            tags_resp = await client.get(f"{self.endpoint}/api/tags")
            ps_resp = await client.get(f"{self.endpoint}/api/ps")

            loaded_map: dict[str, float | None] = {}
            if ps_resp.status_code == 200:
                for running in ps_resp.json().get("models", []):
                    name = str(running.get("name") or running.get("model") or "")
                    vram_bytes = running.get("size_vram")
                    loaded_map[name] = (
                        round(float(vram_bytes) / (1024**2), 1)
                        if isinstance(vram_bytes, (int, float))
                        else None
                    )

            models: list[DiscoveredModel] = []
            if tags_resp.status_code == 200:
                for item in tags_resp.json().get("models", []):
                    name = str(item.get("name") or item.get("model") or "unknown")
                    details = item.get("details") or {}
                    models.append(
                        DiscoveredModel(
                            id=name,
                            name=name,
                            size_bytes=item.get("size"),
                            quantization=details.get("quantization_level"),
                            family=details.get("family"),
                            loaded=name in loaded_map,
                            vram_used_mb=loaded_map.get(name),
                        )
                    )

            return RuntimeStatus(
                runtime_id=self.runtime_id,
                display_name=self.display_name,
                adapter_kind=self.adapter_kind,
                is_simulated=False,
                status="online",
                endpoint=self.endpoint,
                binary_path=self.binary_path,
                version=version,
                models=models,
                capabilities=caps,
                supported_quantizations=self.supported_quantizations,
                notes=["Discovered via Ollama /api/version, /api/tags, and /api/ps."],
                last_checked=now,
            )
        except httpx.HTTPError as exc:
            status_value: Literal["offline", "installed_stopped"] = (
                "installed_stopped" if self.binary_path else "offline"
            )
            return RuntimeStatus(
                runtime_id=self.runtime_id,
                display_name=self.display_name,
                adapter_kind=self.adapter_kind,
                is_simulated=False,
                status=status_value,
                endpoint=self.endpoint,
                binary_path=self.binary_path,
                capabilities=caps,
                supported_quantizations=self.supported_quantizations,
                notes=[
                    "Ollama daemon not reachable at configured endpoint."
                    + (" Binary found on host." if self.binary_path else "")
                ],
                last_checked=now,
                error=str(exc),
            )
        finally:
            if close_after:
                await client.aclose()

    async def chat_completion(
        self,
        model: str,
        messages: list[dict[str, Any]],
        max_tokens: int = 256,
        temperature: float = 0.0,
    ) -> dict[str, Any]:
        close_after = self._client is None
        client = self._make_client(timeout=120.0)
        t0 = time.perf_counter()
        try:
            resp = await client.post(
                f"{self.endpoint}/api/chat",
                json={
                    "model": model,
                    "messages": messages,
                    "stream": False,
                    "options": {"num_predict": max_tokens, "temperature": temperature},
                },
            )
            if resp.status_code != 200:
                raise RuntimeAdapterError(f"Ollama /api/chat failed ({resp.status_code}): {resp.text}")
            data = resp.json()
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            eval_count = int(data.get("eval_count") or 0)
            eval_ns = int(data.get("eval_duration") or 0)
            prompt_count = int(data.get("prompt_eval_count") or 0)
            prompt_ns = int(data.get("prompt_eval_duration") or 0)
            load_ns = int(data.get("load_duration") or 0)

            tps = (eval_count / (eval_ns / 1e9)) if eval_ns > 0 else 0.0
            prompt_tps = (prompt_count / (prompt_ns / 1e9)) if prompt_ns > 0 else None
            load_ms = load_ns / 1e6
            ttft_ms = load_ms + (prompt_ns / 1e6) if (load_ns or prompt_ns) else elapsed_ms * 0.25

            return {
                "content": str((data.get("message") or {}).get("content", "")),
                "finish_reason": str(data.get("done_reason") or "stop"),
                "usage": {
                    "prompt_tokens": prompt_count,
                    "completion_tokens": eval_count,
                    "total_tokens": prompt_count + eval_count,
                },
                "timings": {
                    "ttft_ms": round(ttft_ms, 2),
                    "tokens_per_sec": round(tps, 2),
                    "prompt_tokens_per_sec": round(prompt_tps, 2) if prompt_tps else None,
                    "load_time_ms": round(load_ms, 2),
                    "total_duration_ms": round(elapsed_ms, 2),
                },
            }
        except httpx.HTTPError as exc:
            raise RuntimeAdapterError(f"Ollama request failed: {exc}") from exc
        finally:
            if close_after:
                await client.aclose()

    async def stream_chat_completion(
        self,
        model: str,
        messages: list[dict[str, Any]],
        max_tokens: int = 256,
        temperature: float = 0.0,
    ) -> AsyncIterator[dict[str, Any]]:
        close_after = self._client is None
        client = self._make_client(timeout=120.0)
        try:
            async with client.stream(
                "POST",
                f"{self.endpoint}/api/chat",
                json={
                    "model": model,
                    "messages": messages,
                    "stream": True,
                    "options": {"num_predict": max_tokens, "temperature": temperature},
                },
            ) as resp:
                if resp.status_code != 200:
                    raise RuntimeAdapterError(f"Ollama streaming failed ({resp.status_code})")
                async for line in resp.aiter_lines():
                    if not line.strip():
                        continue
                    data = json.loads(line)
                    piece = str((data.get("message") or {}).get("content", ""))
                    if piece:
                        yield {"delta": piece, "finish_reason": None}
                    if data.get("done"):
                        break
        except httpx.HTTPError as exc:
            raise RuntimeAdapterError(f"Ollama streaming request failed: {exc}") from exc
        finally:
            if close_after:
                await client.aclose()

    async def create_embedding(self, model: str, input_text: str | list[str]) -> dict[str, Any]:
        close_after = self._client is None
        client = self._make_client(timeout=60.0)
        try:
            resp = await client.post(
                f"{self.endpoint}/api/embed",
                json={"model": model, "input": input_text},
            )
            if resp.status_code != 200:
                raise RuntimeAdapterError(f"Ollama /api/embed failed ({resp.status_code}): {resp.text}")
            data = resp.json()
            embeddings = data.get("embeddings") or []
            return {
                "object": "list",
                "model": model,
                "data": [
                    {"object": "embedding", "index": idx, "embedding": vec}
                    for idx, vec in enumerate(embeddings)
                ],
                "usage": {
                    "prompt_tokens": int(data.get("prompt_eval_count") or 0),
                    "total_tokens": int(data.get("prompt_eval_count") or 0),
                },
            }
        except httpx.HTTPError as exc:
            raise RuntimeAdapterError(f"Ollama embeddings request failed: {exc}") from exc
        finally:
            if close_after:
                await client.aclose()


class LlamaCppAdapter(RuntimeAdapter):
    """Adapter for llama.cpp llama-server (/health, /props, /v1/models, /v1/chat/completions)."""

    runtime_id = "llamacpp"
    display_name = "llama.cpp (llama-server)"
    adapter_kind = "llamacpp_http"
    is_simulated = False
    supported_quantizations = ["Q4_K_M", "Q5_K_M", "Q6_K", "Q8_0", "IQ4_XS", "FP16"]

    def __init__(
        self,
        endpoint: str,
        binary_path: str | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.endpoint = endpoint.rstrip("/")
        self.binary_path = binary_path
        self._client = client

    def _make_client(self, timeout: float = 2.5) -> httpx.AsyncClient:
        return self._client or httpx.AsyncClient(timeout=timeout, trust_env=False)

    async def probe(self) -> RuntimeStatus:
        now = datetime.now(UTC)
        caps = RuntimeCapability(
            chat_completions=True,
            streaming=True,
            embeddings=False,
            structured_outputs=True,
            tool_calling=True,
            vision=True,
            model_pull=False,
            live_memory_metrics=False,
        )
        close_after = self._client is None
        client = self._make_client(timeout=1.5)
        try:
            health_resp = await client.get(f"{self.endpoint}/health")
            if health_resp.status_code not in (200, 503):
                return RuntimeStatus(
                    runtime_id=self.runtime_id,
                    display_name=self.display_name,
                    adapter_kind=self.adapter_kind,
                    is_simulated=False,
                    status="error",
                    endpoint=self.endpoint,
                    binary_path=self.binary_path,
                    capabilities=caps,
                    supported_quantizations=self.supported_quantizations,
                    last_checked=now,
                    error=f"Unexpected status {health_resp.status_code} from /health",
                )

            models: list[DiscoveredModel] = []
            version: str | None = None
            props_resp = await client.get(f"{self.endpoint}/props")
            if props_resp.status_code == 200:
                props_data = props_resp.json()
                version = str(props_data.get("build_info") or "llama-server")
            models_resp = await client.get(f"{self.endpoint}/v1/models")
            if models_resp.status_code == 200:
                for item in models_resp.json().get("data", []):
                    meta = item.get("meta") or {}
                    models.append(
                        DiscoveredModel(
                            id=str(item.get("id", "local-model")),
                            name=str(item.get("id", "local-model")),
                            size_bytes=meta.get("size"),
                            context_length=meta.get("n_ctx_train"),
                            loaded=health_resp.status_code == 200,
                        )
                    )

            return RuntimeStatus(
                runtime_id=self.runtime_id,
                display_name=self.display_name,
                adapter_kind=self.adapter_kind,
                is_simulated=False,
                status="online",
                endpoint=self.endpoint,
                binary_path=self.binary_path,
                version=version or "detected",
                models=models,
                capabilities=caps,
                supported_quantizations=self.supported_quantizations,
                notes=["Discovered via llama-server /health, /props, and /v1/models."],
                last_checked=now,
            )
        except httpx.HTTPError as exc:
            return RuntimeStatus(
                runtime_id=self.runtime_id,
                display_name=self.display_name,
                adapter_kind=self.adapter_kind,
                is_simulated=False,
                status="installed_stopped" if self.binary_path else "offline",
                endpoint=self.endpoint,
                binary_path=self.binary_path,
                capabilities=caps,
                supported_quantizations=self.supported_quantizations,
                notes=["llama-server not reachable at configured endpoint."],
                last_checked=now,
                error=str(exc),
            )
        finally:
            if close_after:
                await client.aclose()

    async def chat_completion(
        self,
        model: str,
        messages: list[dict[str, Any]],
        max_tokens: int = 256,
        temperature: float = 0.0,
    ) -> dict[str, Any]:
        close_after = self._client is None
        client = self._make_client(timeout=120.0)
        t0 = time.perf_counter()
        try:
            resp = await client.post(
                f"{self.endpoint}/v1/chat/completions",
                json={
                    "model": model,
                    "messages": messages,
                    "max_tokens": max_tokens,
                    "temperature": temperature,
                    "stream": False,
                },
            )
            if resp.status_code != 200:
                raise RuntimeAdapterError(
                    f"llama-server /v1/chat/completions failed ({resp.status_code}): {resp.text}"
                )
            data = resp.json()
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            choice = (data.get("choices") or [{}])[0]
            usage = data.get("usage") or {}
            timings = data.get("timings") or {}
            comp_tokens = int(usage.get("completion_tokens") or 0)
            prompt_tokens = int(usage.get("prompt_tokens") or 0)
            tps = float(timings.get("predicted_per_second") or 0.0)
            if tps <= 0 and comp_tokens > 0 and elapsed_ms > 0:
                tps = comp_tokens / (elapsed_ms / 1000.0)
            prompt_tps = timings.get("prompt_per_second")
            ttft_ms = float(timings.get("prompt_ms") or elapsed_ms * 0.2)
            return {
                "content": str((choice.get("message") or {}).get("content", "")),
                "finish_reason": str(choice.get("finish_reason") or "stop"),
                "usage": {
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": comp_tokens,
                    "total_tokens": prompt_tokens + comp_tokens,
                },
                "timings": {
                    "ttft_ms": round(ttft_ms, 2),
                    "tokens_per_sec": round(tps, 2),
                    "prompt_tokens_per_sec": round(float(prompt_tps), 2) if prompt_tps else None,
                    "load_time_ms": 0.0,
                    "total_duration_ms": round(elapsed_ms, 2),
                },
            }
        except httpx.HTTPError as exc:
            raise RuntimeAdapterError(f"llama-server request failed: {exc}") from exc
        finally:
            if close_after:
                await client.aclose()

    async def stream_chat_completion(
        self,
        model: str,
        messages: list[dict[str, Any]],
        max_tokens: int = 256,
        temperature: float = 0.0,
    ) -> AsyncIterator[dict[str, Any]]:
        client = self._make_client(timeout=120.0)
        async for chunk in self._stream_openai_endpoint(
            client=client,
            close_after=self._client is None,
            url=f"{self.endpoint}/v1/chat/completions",
            model=model,
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
        ):
            yield chunk


class LMStudioAdapter(RuntimeAdapter):
    """Adapter for LM Studio local server (/api/v1/models, /api/v0/models, /v1/models)."""

    runtime_id = "lmstudio"
    display_name = "LM Studio"
    adapter_kind = "lmstudio_rest"
    is_simulated = False
    supported_quantizations = ["Q4_K_M", "Q5_K_M", "Q8_0", "MLX-4bit", "MLX-8bit"]

    def __init__(
        self,
        endpoint: str,
        binary_path: str | None = None,
        api_token: str | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.endpoint = endpoint.rstrip("/")
        self.binary_path = binary_path
        self.api_token = api_token
        self._client = client

    def _headers(self) -> dict[str, str]:
        if self.api_token:
            return {"Authorization": f"Bearer {self.api_token}"}
        return {}

    def _make_client(self, timeout: float = 2.0) -> httpx.AsyncClient:
        return self._client or httpx.AsyncClient(timeout=timeout, trust_env=False)

    async def probe(self) -> RuntimeStatus:
        now = datetime.now(UTC)
        caps = RuntimeCapability(
            chat_completions=True,
            streaming=True,
            embeddings=True,
            structured_outputs=True,
            tool_calling=True,
            vision=True,
            model_pull=True,
            live_memory_metrics=False,
        )
        close_after = self._client is None
        client = self._make_client(timeout=1.5)
        try:
            # Prefer modern native /api/v1/models, fall back to /api/v0/models then /v1/models
            models: list[DiscoveredModel] = []
            api_family = "none"
            for path in ("/api/v1/models", "/api/v0/models", "/v1/models"):
                resp = await client.get(f"{self.endpoint}{path}", headers=self._headers())
                if resp.status_code == 200:
                    payload = resp.json()
                    items = payload.get("models") or payload.get("data") or []
                    for item in items:
                        mid = str(item.get("key") or item.get("id") or "lmstudio-model")
                        models.append(
                            DiscoveredModel(
                                id=mid,
                                name=str(item.get("display_name") or mid),
                                quantization=item.get("quantization")
                                if isinstance(item.get("quantization"), str)
                                else (item.get("quantization") or {}).get("name"),
                                context_length=item.get("max_context_length"),
                                loaded=bool(item.get("loaded_instances")) or item.get("state") == "loaded",
                            )
                        )
                    api_family = path
                    break
            if api_family == "none":
                return RuntimeStatus(
                    runtime_id=self.runtime_id,
                    display_name=self.display_name,
                    adapter_kind=self.adapter_kind,
                    is_simulated=False,
                    status="error",
                    endpoint=self.endpoint,
                    binary_path=self.binary_path,
                    capabilities=caps,
                    supported_quantizations=self.supported_quantizations,
                    last_checked=now,
                    error="LM Studio did not return 200 on /api/v1/models, /api/v0/models, or /v1/models.",
                )

            return RuntimeStatus(
                runtime_id=self.runtime_id,
                display_name=self.display_name,
                adapter_kind=self.adapter_kind,
                is_simulated=False,
                status="online",
                endpoint=self.endpoint,
                binary_path=self.binary_path,
                version=f"api:{api_family}",
                models=models,
                capabilities=caps,
                supported_quantizations=self.supported_quantizations,
                notes=[f"Discovered via LM Studio {api_family}."],
                last_checked=now,
            )
        except httpx.HTTPError as exc:
            return RuntimeStatus(
                runtime_id=self.runtime_id,
                display_name=self.display_name,
                adapter_kind=self.adapter_kind,
                is_simulated=False,
                status="installed_stopped" if self.binary_path else "offline",
                endpoint=self.endpoint,
                binary_path=self.binary_path,
                capabilities=caps,
                supported_quantizations=self.supported_quantizations,
                notes=["LM Studio server not reachable at configured endpoint."],
                last_checked=now,
                error=str(exc),
            )
        finally:
            if close_after:
                await client.aclose()

    async def chat_completion(
        self,
        model: str,
        messages: list[dict[str, Any]],
        max_tokens: int = 256,
        temperature: float = 0.0,
    ) -> dict[str, Any]:
        close_after = self._client is None
        client = self._make_client(timeout=120.0)
        t0 = time.perf_counter()
        try:
            resp = await client.post(
                f"{self.endpoint}/v1/chat/completions",
                headers=self._headers(),
                json={
                    "model": model,
                    "messages": messages,
                    "max_tokens": max_tokens,
                    "temperature": temperature,
                    "stream": False,
                },
            )
            if resp.status_code != 200:
                raise RuntimeAdapterError(f"LM Studio /v1/chat/completions failed ({resp.status_code})")
            data = resp.json()
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            choice = (data.get("choices") or [{}])[0]
            usage = data.get("usage") or {}
            comp_tokens = int(usage.get("completion_tokens") or 0)
            prompt_tokens = int(usage.get("prompt_tokens") or 0)
            tps = (comp_tokens / (elapsed_ms / 1000.0)) if elapsed_ms > 0 and comp_tokens > 0 else 0.0
            return {
                "content": str((choice.get("message") or {}).get("content", "")),
                "finish_reason": str(choice.get("finish_reason") or "stop"),
                "usage": {
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": comp_tokens,
                    "total_tokens": prompt_tokens + comp_tokens,
                },
                "timings": {
                    "ttft_ms": round(elapsed_ms * 0.25, 2),
                    "tokens_per_sec": round(tps, 2),
                    "prompt_tokens_per_sec": None,
                    "load_time_ms": 0.0,
                    "total_duration_ms": round(elapsed_ms, 2),
                },
            }
        except httpx.HTTPError as exc:
            raise RuntimeAdapterError(f"LM Studio request failed: {exc}") from exc
        finally:
            if close_after:
                await client.aclose()

    async def stream_chat_completion(
        self,
        model: str,
        messages: list[dict[str, Any]],
        max_tokens: int = 256,
        temperature: float = 0.0,
    ) -> AsyncIterator[dict[str, Any]]:
        client = self._make_client(timeout=120.0)
        async for chunk in self._stream_openai_endpoint(
            client=client,
            close_after=self._client is None,
            url=f"{self.endpoint}/v1/chat/completions",
            model=model,
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
            headers=self._headers(),
        ):
            yield chunk


class VLLMAdapter(RuntimeAdapter):
    """Adapter for vLLM OpenAI-compatible server (/health, /version, /v1/models)."""

    runtime_id = "vllm"
    display_name = "vLLM"
    adapter_kind = "vllm_openai"
    is_simulated = False
    supported_quantizations = ["FP16", "BF16", "AWQ-4bit", "GPTQ-4bit", "FP8"]

    def __init__(
        self,
        endpoint: str,
        binary_path: str | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.endpoint = endpoint.rstrip("/")
        self.binary_path = binary_path
        self._client = client

    def _make_client(self, timeout: float = 2.0) -> httpx.AsyncClient:
        return self._client or httpx.AsyncClient(timeout=timeout, trust_env=False)

    async def probe(self) -> RuntimeStatus:
        now = datetime.now(UTC)
        caps = RuntimeCapability(
            chat_completions=True,
            streaming=True,
            embeddings=False,
            structured_outputs=True,
            tool_calling=True,
            vision=True,
            model_pull=False,
            live_memory_metrics=False,
        )
        close_after = self._client is None
        client = self._make_client(timeout=1.5)
        try:
            health_resp = await client.get(f"{self.endpoint}/health")
            if health_resp.status_code != 200:
                return RuntimeStatus(
                    runtime_id=self.runtime_id,
                    display_name=self.display_name,
                    adapter_kind=self.adapter_kind,
                    is_simulated=False,
                    status="error",
                    endpoint=self.endpoint,
                    binary_path=self.binary_path,
                    capabilities=caps,
                    supported_quantizations=self.supported_quantizations,
                    last_checked=now,
                    error=f"vLLM /health returned HTTP {health_resp.status_code}",
                )
            version: str | None = None
            ver_resp = await client.get(f"{self.endpoint}/version")
            if ver_resp.status_code == 200:
                version = str(ver_resp.json().get("version", "unknown"))

            models: list[DiscoveredModel] = []
            models_resp = await client.get(f"{self.endpoint}/v1/models")
            if models_resp.status_code == 200:
                for item in models_resp.json().get("data", []):
                    models.append(
                        DiscoveredModel(
                            id=str(item.get("id", "vllm-model")),
                            name=str(item.get("id", "vllm-model")),
                            loaded=True,
                        )
                    )

            return RuntimeStatus(
                runtime_id=self.runtime_id,
                display_name=self.display_name,
                adapter_kind=self.adapter_kind,
                is_simulated=False,
                status="online",
                endpoint=self.endpoint,
                binary_path=self.binary_path,
                version=version,
                models=models,
                capabilities=caps,
                supported_quantizations=self.supported_quantizations,
                notes=["Discovered via vLLM /health, /version, and /v1/models."],
                last_checked=now,
            )
        except httpx.HTTPError as exc:
            return RuntimeStatus(
                runtime_id=self.runtime_id,
                display_name=self.display_name,
                adapter_kind=self.adapter_kind,
                is_simulated=False,
                status="installed_stopped" if self.binary_path else "offline",
                endpoint=self.endpoint,
                binary_path=self.binary_path,
                capabilities=caps,
                supported_quantizations=self.supported_quantizations,
                notes=["vLLM server not reachable at configured endpoint."],
                last_checked=now,
                error=str(exc),
            )
        finally:
            if close_after:
                await client.aclose()

    async def chat_completion(
        self,
        model: str,
        messages: list[dict[str, Any]],
        max_tokens: int = 256,
        temperature: float = 0.0,
    ) -> dict[str, Any]:
        close_after = self._client is None
        client = self._make_client(timeout=120.0)
        t0 = time.perf_counter()
        try:
            resp = await client.post(
                f"{self.endpoint}/v1/chat/completions",
                json={
                    "model": model,
                    "messages": messages,
                    "max_tokens": max_tokens,
                    "temperature": temperature,
                    "stream": False,
                },
            )
            if resp.status_code != 200:
                raise RuntimeAdapterError(f"vLLM /v1/chat/completions failed ({resp.status_code})")
            data = resp.json()
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            choice = (data.get("choices") or [{}])[0]
            usage = data.get("usage") or {}
            comp_tokens = int(usage.get("completion_tokens") or 0)
            prompt_tokens = int(usage.get("prompt_tokens") or 0)
            tps = (comp_tokens / (elapsed_ms / 1000.0)) if elapsed_ms > 0 and comp_tokens > 0 else 0.0
            return {
                "content": str((choice.get("message") or {}).get("content", "")),
                "finish_reason": str(choice.get("finish_reason") or "stop"),
                "usage": {
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": comp_tokens,
                    "total_tokens": prompt_tokens + comp_tokens,
                },
                "timings": {
                    "ttft_ms": round(elapsed_ms * 0.18, 2),
                    "tokens_per_sec": round(tps, 2),
                    "prompt_tokens_per_sec": None,
                    "load_time_ms": 0.0,
                    "total_duration_ms": round(elapsed_ms, 2),
                },
            }
        except httpx.HTTPError as exc:
            raise RuntimeAdapterError(f"vLLM request failed: {exc}") from exc
        finally:
            if close_after:
                await client.aclose()

    async def stream_chat_completion(
        self,
        model: str,
        messages: list[dict[str, Any]],
        max_tokens: int = 256,
        temperature: float = 0.0,
    ) -> AsyncIterator[dict[str, Any]]:
        client = self._make_client(timeout=120.0)
        async for chunk in self._stream_openai_endpoint(
            client=client,
            close_after=self._client is None,
            url=f"{self.endpoint}/v1/chat/completions",
            model=model,
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
        ):
            yield chunk


class SimulatedRuntimeAdapter(RuntimeAdapter):
    """Deterministic simulated inference runtime for CI, offline demos, and no-GPU workstations.

    ALWAYS reports is_simulated=True so users and tests clearly distinguish simulated
    telemetry from physical hardware inference.
    """

    runtime_id = "simulated"
    display_name = "Simulated Runtime (Lab Mode)"
    adapter_kind = "deterministic_simulator"
    is_simulated = True
    supported_quantizations = ["Q4_K_M", "Q5_K_M", "Q8_0", "FP16"]

    def __init__(self, enabled: bool = True, failure_mode: str | None = None) -> None:
        self.enabled = enabled
        self.failure_mode = failure_mode
        self._models = [
            DiscoveredModel(
                id="qwen2.5-coder:7b-q4_k_m",
                name="Qwen 2.5 Coder 7B (Simulated Q4_K_M)",
                size_bytes=4_720_000_000,
                quantization="Q4_K_M",
                family="qwen2",
                context_length=32768,
                loaded=True,
                vram_used_mb=5120.0,
            ),
            DiscoveredModel(
                id="phi-4-mini-3.8b-q4_k_m",
                name="Phi-4 Mini 3.8B (Simulated Q4_K_M)",
                size_bytes=2_520_000_000,
                quantization="Q4_K_M",
                family="phi3",
                context_length=16384,
                loaded=True,
                vram_used_mb=2950.0,
            ),
            DiscoveredModel(
                id="llama-3.1-8b-instruct-q4_k_m",
                name="Llama 3.1 8B Instruct (Simulated Q4_K_M)",
                size_bytes=4_920_000_000,
                quantization="Q4_K_M",
                family="llama",
                context_length=131072,
                loaded=False,
            ),
            DiscoveredModel(
                id="nomic-embed-text-v1.5",
                name="Nomic Embed Text v1.5 (Simulated)",
                size_bytes=274_000_000,
                quantization="Q8_0",
                family="nomic-bert",
                context_length=8192,
                loaded=True,
                vram_used_mb=420.0,
            ),
        ]

    async def probe(self) -> RuntimeStatus:
        now = datetime.now(UTC)
        caps = RuntimeCapability(
            chat_completions=True,
            streaming=True,
            embeddings=True,
            structured_outputs=True,
            tool_calling=False,
            vision=False,
            model_pull=False,
            live_memory_metrics=True,
        )
        if not self.enabled or self.failure_mode == "unavailable":
            return RuntimeStatus(
                runtime_id=self.runtime_id,
                display_name=self.display_name,
                adapter_kind=self.adapter_kind,
                is_simulated=True,
                status="offline",
                endpoint="localflow://simulated",
                version="sim-1.0.0",
                models=[],
                capabilities=caps,
                supported_quantizations=self.supported_quantizations,
                notes=["Simulated runtime disabled or fault-injected offline."],
                last_checked=now,
                error="Simulated runtime unavailable",
            )
        return RuntimeStatus(
            runtime_id=self.runtime_id,
            display_name=self.display_name,
            adapter_kind=self.adapter_kind,
            is_simulated=True,
            status="online",
            endpoint="localflow://simulated",
            version="sim-1.0.0",
            models=self._models,
            capabilities=caps,
            supported_quantizations=self.supported_quantizations,
            notes=[
                "SIMULATED MODE: Deterministic responses and modeled timing curves. "
                "Not real hardware inference."
            ],
            last_checked=now,
        )

    def _deterministic_reply(self, model: str, messages: list[dict[str, Any]]) -> str:
        last_user = ""
        for msg in reversed(messages):
            if msg.get("role") == "user":
                last_user = str(msg.get("content", ""))
                break
        lower = last_user.lower()
        if "json" in lower or "extract" in lower:
            return '{"status": "ok", "service": "localflow-gateway", "port": 8787, "offline_first": true}'
        if "binary_search" in lower or "python" in lower or "function" in lower:
            return (
                "def binary_search(nums: list[int], target: int) -> int:\n"
                "    lo, hi = 0, len(nums) - 1\n"
                "    while lo <= hi:\n"
                "        mid = (lo + hi) // 2\n"
                "        if nums[mid] == target:\n"
                "            return mid\n"
                "        if nums[mid] < target:\n"
                "            lo = mid + 1\n"
                "        else:\n"
                "            hi = mid - 1\n"
                "    return -1\n"
            )
        if "summarize" in lower or "summary" in lower:
            return (
                "- Hardware probe separates detected facts from estimates.\n"
                "- Fit advisor accounts for weights, KV cache, and runtime overhead.\n"
                "- Local gateway binds to loopback by default with zero prompt logging."
            )
        if "logic" in lower or "all bloops" in lower or "therefore" in lower:
            return (
                "Answer: Yes, based on transitive subset membership, "
                "all items in the subset inherit the guaranteed property. Verified."
            )
        digest = hashlib.sha256(f"{model}:{last_user}".encode()).hexdigest()[:8]
        return (
            f"[Simulated output from {model} · trace={digest}] "
            "LocalFlow simulated runtime executed deterministically with no outbound calls."
        )

    async def chat_completion(
        self,
        model: str,
        messages: list[dict[str, Any]],
        max_tokens: int = 256,
        temperature: float = 0.0,
    ) -> dict[str, Any]:
        if not self.enabled or self.failure_mode == "unavailable":
            raise RuntimeAdapterError("Simulated runtime is unavailable.")
        if self.failure_mode == "oom":
            raise RuntimeAdapterError("Simulated OOM: model memory requirement exceeds available VRAM.")

        content = self._deterministic_reply(model, messages)
        prompt_text = " ".join(str(m.get("content", "")) for m in messages)
        prompt_tokens = max(8, len(prompt_text.split()) * 4 // 3)
        completion_tokens = max(12, min(max_tokens, len(content.split()) * 4 // 3))

        # Model realistic speed profile based on model size cues
        lower_m = model.lower()
        if "3.8b" in lower_m or "mini" in lower_m or "4b" in lower_m:
            tps = 64.5
            ttft_ms = 52.0
        elif "14b" in lower_m or "12b" in lower_m:
            tps = 24.8
            ttft_ms = 135.0
        else:
            tps = 41.2
            ttft_ms = 84.0

        await asyncio.sleep(0.015)
        gen_ms = (completion_tokens / tps) * 1000.0
        return {
            "content": content,
            "finish_reason": "stop",
            "usage": {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
            },
            "timings": {
                "ttft_ms": round(ttft_ms, 2),
                "tokens_per_sec": round(tps, 2),
                "prompt_tokens_per_sec": round(prompt_tokens / 0.04, 2),
                "load_time_ms": 110.0,
                "total_duration_ms": round(ttft_ms + gen_ms, 2),
            },
        }

    async def stream_chat_completion(
        self,
        model: str,
        messages: list[dict[str, Any]],
        max_tokens: int = 256,
        temperature: float = 0.0,
    ) -> AsyncIterator[dict[str, Any]]:
        result = await self.chat_completion(
            model=model,
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
        )
        content = str(result.get("content", ""))
        words = content.split(" ")
        for idx, word in enumerate(words):
            piece = word if idx == len(words) - 1 else f"{word} "
            await asyncio.sleep(0.005)
            yield {
                "delta": piece,
                "finish_reason": None,
                "usage": {},
                "timings": {},
            }

    async def create_embedding(self, model: str, input_text: str | list[str]) -> dict[str, Any]:
        if not self.enabled or self.failure_mode == "unavailable":
            raise RuntimeAdapterError("Simulated runtime is unavailable.")
        items = [input_text] if isinstance(input_text, str) else input_text
        data = []
        for idx, text in enumerate(items):
            digest = hashlib.sha256(text.encode("utf-8")).digest()
            vector = [round((b - 128) / 128.0, 4) for b in digest[:16]]
            data.append({"object": "embedding", "index": idx, "embedding": vector})
        return {
            "object": "list",
            "model": model,
            "data": data,
            "usage": {
                "prompt_tokens": sum(max(1, len(t.split())) for t in items),
                "total_tokens": sum(max(1, len(t.split())) for t in items),
            },
        }


class GenericOpenAIAdapter(RuntimeAdapter):
    """Adapter for Apple mlx_lm.server or custom user-registered OpenAI-compatible local runtimes."""

    supported_quantizations = ["Q4_K_M", "Q5_K_M", "Q8_0", "MLX-4bit", "MLX-8bit", "BF16", "FP16"]

    def __init__(
        self,
        runtime_id: str,
        display_name: str,
        endpoint: str,
        adapter_kind: str = "openai_compatible",
        binary_path: str | None = None,
        api_token: str | None = None,
        supported_quantizations: list[str] | None = None,
        health_path: str = "/health",
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.runtime_id = runtime_id
        self.display_name = display_name
        self.endpoint = endpoint.rstrip("/")
        self.adapter_kind = adapter_kind
        self.binary_path = binary_path
        self.api_token = api_token
        self.health_path = health_path
        if supported_quantizations:
            self.supported_quantizations = supported_quantizations
        self._client = client

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_token}"} if self.api_token else {}

    def _make_client(self, timeout: float = 2.0) -> httpx.AsyncClient:
        return self._client or httpx.AsyncClient(timeout=timeout, trust_env=False)

    async def probe(self) -> RuntimeStatus:
        now = datetime.now(UTC)
        caps = RuntimeCapability(
            chat_completions=True,
            streaming=True,
            embeddings=False,
            structured_outputs=False,
            tool_calling=False,
            vision=False,
            model_pull=False,
            live_memory_metrics=False,
        )
        close_after = self._client is None
        client = self._make_client(timeout=1.5)
        try:
            models_resp = await client.get(f"{self.endpoint}/v1/models", headers=self._headers())
            if models_resp.status_code != 200:
                health_resp = await client.get(f"{self.endpoint}{self.health_path}", headers=self._headers())
                return RuntimeStatus(
                    runtime_id=self.runtime_id,
                    display_name=self.display_name,
                    adapter_kind=self.adapter_kind,
                    is_simulated=False,
                    status="error",
                    endpoint=self.endpoint,
                    binary_path=self.binary_path,
                    capabilities=caps,
                    supported_quantizations=self.supported_quantizations,
                    last_checked=now,
                    error=(
                        f"HTTP {models_resp.status_code} from /v1/models (health={health_resp.status_code})"
                    ),
                )
            models = [
                DiscoveredModel(
                    id=str(item.get("id", "local-model")),
                    name=str(item.get("id", "local-model")),
                    loaded=True,
                )
                for item in models_resp.json().get("data", [])
            ]
            return RuntimeStatus(
                runtime_id=self.runtime_id,
                display_name=self.display_name,
                adapter_kind=self.adapter_kind,
                is_simulated=False,
                status="online",
                endpoint=self.endpoint,
                binary_path=self.binary_path,
                version="openai-v1",
                models=models,
                capabilities=caps,
                supported_quantizations=self.supported_quantizations,
                notes=[f"Discovered via OpenAI-compatible {self.endpoint}/v1/models."],
                last_checked=now,
            )
        except httpx.HTTPError as exc:
            status_val: Literal["offline", "installed_stopped"] = (
                "installed_stopped" if self.binary_path else "offline"
            )
            return RuntimeStatus(
                runtime_id=self.runtime_id,
                display_name=self.display_name,
                adapter_kind=self.adapter_kind,
                is_simulated=False,
                status=status_val,
                endpoint=self.endpoint,
                binary_path=self.binary_path,
                capabilities=caps,
                supported_quantizations=self.supported_quantizations,
                notes=[f"{self.display_name} not reachable at {self.endpoint}."],
                last_checked=now,
                error=str(exc),
            )
        finally:
            if close_after:
                await client.aclose()

    async def chat_completion(
        self,
        model: str,
        messages: list[dict[str, Any]],
        max_tokens: int = 256,
        temperature: float = 0.0,
    ) -> dict[str, Any]:
        close_after = self._client is None
        client = self._make_client(timeout=120.0)
        t0 = time.perf_counter()
        try:
            resp = await client.post(
                f"{self.endpoint}/v1/chat/completions",
                headers=self._headers(),
                json={
                    "model": model,
                    "messages": messages,
                    "max_tokens": max_tokens,
                    "temperature": temperature,
                    "stream": False,
                },
            )
            if resp.status_code != 200:
                raise RuntimeAdapterError(
                    f"{self.display_name} /v1/chat/completions failed ({resp.status_code})"
                )
            data = resp.json()
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            choice = (data.get("choices") or [{}])[0]
            usage = data.get("usage") or {}
            comp_tokens = int(usage.get("completion_tokens") or 0)
            prompt_tokens = int(usage.get("prompt_tokens") or 0)
            tps = (comp_tokens / (elapsed_ms / 1000.0)) if elapsed_ms > 0 and comp_tokens > 0 else 0.0
            return {
                "content": str((choice.get("message") or {}).get("content", "")),
                "finish_reason": str(choice.get("finish_reason") or "stop"),
                "usage": {
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": comp_tokens,
                    "total_tokens": prompt_tokens + comp_tokens,
                },
                "timings": {
                    "ttft_ms": round(elapsed_ms * 0.2, 2),
                    "tokens_per_sec": round(tps, 2),
                    "prompt_tokens_per_sec": None,
                    "load_time_ms": 0.0,
                    "total_duration_ms": round(elapsed_ms, 2),
                },
            }
        except httpx.HTTPError as exc:
            raise RuntimeAdapterError(f"{self.display_name} request failed: {exc}") from exc
        finally:
            if close_after:
                await client.aclose()

    async def stream_chat_completion(
        self,
        model: str,
        messages: list[dict[str, Any]],
        max_tokens: int = 256,
        temperature: float = 0.0,
    ) -> AsyncIterator[dict[str, Any]]:
        client = self._make_client(timeout=120.0)
        async for chunk in self._stream_openai_endpoint(
            client=client,
            close_after=self._client is None,
            url=f"{self.endpoint}/v1/chat/completions",
            model=model,
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
            headers=self._headers(),
        ):
            yield chunk


class MLXServerAdapter(GenericOpenAIAdapter):
    """Adapter for Apple Silicon mlx_lm.server (/health, /v1/models, /v1/chat/completions)."""

    def __init__(
        self,
        endpoint: str,
        binary_path: str | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        super().__init__(
            runtime_id="mlx",
            display_name="Apple MLX (mlx_lm.server)",
            endpoint=endpoint,
            adapter_kind="mlx_openai",
            binary_path=binary_path,
            supported_quantizations=["MLX-4bit", "MLX-8bit", "BF16", "FP16"],
            client=client,
        )


class RuntimeRegistry:
    """Registry managing all configured inference runtime adapters."""

    def __init__(self, settings: Settings, binaries: dict[str, str | None] | None = None) -> None:
        bins = binaries or {}
        self.adapters: dict[str, RuntimeAdapter] = {
            "ollama": OllamaAdapter(settings.ollama_url, binary_path=bins.get("ollama")),
            "llamacpp": LlamaCppAdapter(settings.llamacpp_url, binary_path=bins.get("llama_server")),
            "lmstudio": LMStudioAdapter(
                settings.lmstudio_url,
                binary_path=bins.get("lmstudio"),
                api_token=settings.lmstudio_token,
            ),
            "vllm": VLLMAdapter(settings.vllm_url, binary_path=bins.get("vllm")),
            "mlx": MLXServerAdapter(settings.mlx_url, binary_path=bins.get("mlx_lm")),
            "simulated": SimulatedRuntimeAdapter(enabled=settings.enable_simulated_runtime),
        }

    def register(self, adapter: RuntimeAdapter) -> None:
        self.adapters[adapter.runtime_id] = adapter

    def unregister(self, runtime_id: str) -> bool:
        return self.adapters.pop(runtime_id, None) is not None

    def get(self, runtime_id: str) -> RuntimeAdapter | None:
        return self.adapters.get(runtime_id)

    async def probe_all(self) -> list[RuntimeStatus]:
        results = await asyncio.gather(*(adapter.probe() for adapter in self.adapters.values()))
        return list(results)
