"""Tests for runtime adapters, unavailability handling, offline mode, and license gates."""

from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from localflow.adapters import (
    CapabilityNotSupportedError,
    LlamaCppAdapter,
    LMStudioAdapter,
    OllamaAdapter,
    RuntimeAdapterError,
    SimulatedRuntimeAdapter,
    VLLMAdapter,
)
from localflow.api import create_app
from localflow.catalog import (
    LicenseValidationError,
    OfflineModeBlockedError,
    fetch_huggingface_models,
    get_catalog_entry,
    validate_license_for_download,
)
from localflow.config import Settings
from localflow.schemas import ModelCatalogEntry, QuantizationVariant


@pytest.mark.asyncio
async def test_ollama_adapter_discovery_and_chat_timings() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": "0.12.6"})
        if request.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": "qwen2.5-coder:7b",
                            "size": 4_700_000_000,
                            "details": {"quantization_level": "Q4_K_M", "family": "qwen2"},
                        }
                    ]
                },
            )
        if request.url.path == "/api/ps":
            return httpx.Response(
                200, json={"models": [{"name": "qwen2.5-coder:7b", "size_vram": 5_000_000_000}]}
            )
        if request.url.path == "/api/chat":
            return httpx.Response(
                200,
                json={
                    "message": {"role": "assistant", "content": "def ok(): return 1"},
                    "done_reason": "stop",
                    "load_duration": 100_000_000,
                    "prompt_eval_count": 20,
                    "prompt_eval_duration": 50_000_000,
                    "eval_count": 40,
                    "eval_duration": 1_000_000_000,
                },
            )
        if request.url.path == "/api/embed":
            return httpx.Response(200, json={"embeddings": [[0.1, 0.2]], "prompt_eval_count": 4})
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = OllamaAdapter("http://127.0.0.1:11434", client=client)
        status = await adapter.probe()
        assert status.status == "online"
        assert status.version == "0.12.6"
        assert status.models[0].loaded is True
        assert status.models[0].vram_used_mb is not None

        chat = await adapter.chat_completion("qwen2.5-coder:7b", [{"role": "user", "content": "hi"}])
        assert chat["timings"]["tokens_per_sec"] == 40.0
        assert chat["timings"]["load_time_ms"] == 100.0

        emb = await adapter.create_embedding("nomic-embed-text", "hello")
        assert len(emb["data"][0]["embedding"]) == 2


@pytest.mark.asyncio
async def test_llamacpp_lmstudio_vllm_and_unavailable_handling() -> None:
    def llama_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        if request.url.path == "/props":
            return httpx.Response(200, json={"build_info": "b4100"})
        if request.url.path == "/v1/models":
            return httpx.Response(
                200, json={"data": [{"id": "qwen2.5-7b.gguf", "meta": {"n_ctx_train": 32768}}]}
            )
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(llama_handler)) as client:
        llama = LlamaCppAdapter("http://127.0.0.1:8080", client=client)
        st = await llama.probe()
        assert st.status == "online"
        assert st.models[0].context_length == 32768
        with pytest.raises(CapabilityNotSupportedError):
            await llama.create_embedding("x", "hello")

    def lms_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/models":
            return httpx.Response(
                200,
                json={
                    "models": [{"key": "phi-4-mini", "display_name": "Phi 4 Mini", "loaded_instances": [1]}]
                },
            )
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(lms_handler)) as client:
        lms = LMStudioAdapter("http://127.0.0.1:1234", client=client)
        st_lms = await lms.probe()
        assert st_lms.status == "online"
        assert st_lms.models[0].loaded is True

    def down_handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused")

    async with httpx.AsyncClient(transport=httpx.MockTransport(down_handler)) as client:
        vllm = VLLMAdapter("http://127.0.0.1:8000", binary_path="/usr/bin/vllm", client=client)
        st_vllm = await vllm.probe()
        assert st_vllm.status == "installed_stopped"

    sim_down = SimulatedRuntimeAdapter(enabled=True, failure_mode="unavailable")
    st_sim = await sim_down.probe()
    assert st_sim.status == "offline"
    with pytest.raises(RuntimeAdapterError):
        await sim_down.chat_completion("x", [{"role": "user", "content": "hi"}])


@pytest.mark.asyncio
async def test_offline_mode_blocks_remote_lookup(tmp_path) -> None:
    with pytest.raises(OfflineModeBlockedError):
        await fetch_huggingface_models("llama", offline_mode=True)

    cfg = Settings(data_dir=tmp_path / "data", models_dir=tmp_path / "models", offline_mode=True)
    app = create_app(cfg)
    with TestClient(app) as client:
        resp = client.get("/api/v1/catalog/live/huggingface?q=qwen")
        assert resp.status_code == 403
        assert "Offline mode" in resp.json()["detail"]


def test_invalid_or_unaccepted_model_license_rejected() -> None:
    llama = get_catalog_entry("llama-3.1-8b-instruct")
    assert llama is not None
    with pytest.raises(LicenseValidationError):
        validate_license_for_download(llama, None)
    with pytest.raises(LicenseValidationError):
        validate_license_for_download(llama, "mit")
    assert validate_license_for_download(llama, "llama3.1") == "llama3.1"

    invalid_entry = ModelCatalogEntry(
        model_id="bad-license-model",
        name="Invalid Model",
        provider="Unknown",
        parameters_b=1.0,
        modalities=["text"],
        tasks=["chat"],
        max_context=4096,
        license_id="unknown",
        license_name="Unknown",
        license_url="https://example.com/license",
        requires_license_acceptance=False,
        source_repo="unknown/bad",
        source_url="https://huggingface.co/unknown/bad",
        description="Missing license",
        kv_layers=8,
        kv_heads=4,
        head_dim=64,
        variants=[
            QuantizationVariant(
                quant="Q4_K_M",
                format="gguf",
                bits_per_weight=4.5,
                estimated_file_gb=1.0,
                supported_runtimes=["simulated"],
                quality_note="test",
                speed_note="test",
            )
        ],
    )
    with pytest.raises(LicenseValidationError):
        validate_license_for_download(invalid_entry, None)
