"""Comprehensive V2 tests for ROCm, MLX/custom runtimes, KV quant, GGUF, Range resume, suites, & stats."""

from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from localflow.adapters import GenericOpenAIAdapter, MLXServerAdapter
from localflow.advisor import recommend_models
from localflow.api import create_app
from localflow.catalog import get_catalog_entry
from localflow.config import Settings
from localflow.downloads import DownloadManager
from localflow.gguf import GGUFValidationError, inspect_gguf_file
from localflow.monitor import capture_telemetry
from localflow.probe import get_profile_by_id, probe_host
from localflow.schemas import DownloadRequest, FitRequest
from localflow.storage import LocalFlowStore


def test_probe_and_monitor_amd_rocm_smi(tmp_path: Path, monkeypatch) -> None:
    rocm_payload = json.dumps(
        {
            "card0": {
                "GPU use (%)": "42",
                "VRAM Total Memory (B)": str(24 * 1024 * 1024 * 1024),
                "VRAM Total Used Memory (B)": str(4 * 1024 * 1024 * 1024),
                "Card Series": "AMD Radeon RX 7900 XTX",
                "GFX Version": "gfx1100",
            }
        }
    )

    def fake_runner(cmd: list[str]) -> tuple[int, str]:
        if cmd[0] == "nvidia-smi":
            return 1, ""
        if cmd[0] == "rocm-smi":
            return 0, rocm_payload
        return 1, ""

    profile = probe_host(data_dir=tmp_path, runner=fake_runner)
    assert "rocm" in profile.accelerators
    assert profile.total_vram_gb == 24.0
    assert profile.gpus[0].vendor == "amd"
    assert profile.gpus[0].vram_source == "detected"
    assert profile.gpus[0].compute_capability == "gfx1100"

    monkeypatch.setattr(
        "localflow.monitor.shutil.which", lambda name: "rocm-smi" if name == "rocm-smi" else None
    )

    class FakeRun:
        returncode = 0
        stdout = rocm_payload

    monkeypatch.setattr("localflow.monitor.subprocess.run", lambda *a, **kw: FakeRun())
    snap = capture_telemetry(hardware=profile, runtimes=[], data_dir=tmp_path)
    assert snap.gpu_utilization_pct.supported is True
    assert snap.gpu_utilization_pct.value == 42.0
    assert snap.vram_used_mb.value == 4096.0


@pytest.mark.asyncio
async def test_mlx_and_custom_runtime_adapters_and_crud(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "mlx-community/Qwen2.5-7B-4bit"}]})
        if request.url.path == "/v1/chat/completions":
            sse = (
                'data: {"choices":[{"delta":{"content":"Hello "}}]}\n\n'
                'data: {"choices":[{"delta":{"content":"MLX"}}]}\n\n'
                "data: [DONE]\n\n"
            )
            return httpx.Response(200, text=sse, headers={"Content-Type": "text/event-stream"})
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        mlx = MLXServerAdapter("http://127.0.0.1:8081", client=client)
        status = await mlx.probe()
        assert status.status == "online"
        assert status.models[0].id == "mlx-community/Qwen2.5-7B-4bit"

        chunks = [
            part["delta"]
            async for part in mlx.stream_chat_completion(
                "mlx-community/Qwen2.5-7B-4bit", [{"role": "user", "content": "hi"}]
            )
        ]
        assert "".join(chunks) == "Hello MLX"

        generic = GenericOpenAIAdapter("tabby", "TabbyAPI", "http://127.0.0.1:5000", client=client)
        assert (await generic.probe()).status == "online"

    cfg = Settings(data_dir=tmp_path / "data", models_dir=tmp_path / "models")
    with TestClient(create_app(cfg)) as client:
        reserved = client.post(
            "/api/v1/runtimes/custom",
            json={"runtime_id": "ollama", "display_name": "Bad", "endpoint": "http://127.0.0.1:11434"},
        )
        assert reserved.status_code == 400

        created = client.post(
            "/api/v1/runtimes/custom",
            json={"runtime_id": "tabby", "display_name": "TabbyAPI", "endpoint": "http://127.0.0.1:5000"},
        )
        assert created.status_code == 201
        rts = client.get("/api/v1/runtimes").json()
        assert any(r["runtime_id"] == "tabby" for r in rts)

        assert client.delete("/api/v1/runtimes/custom/tabby").status_code == 204
        assert client.delete("/api/v1/runtimes/custom/tabby").status_code == 404


def test_advisor_kv_cache_quantization_reduces_memory() -> None:
    hw = get_profile_by_id("synthetic-rtx4070-12")
    fp16 = recommend_models(
        hardware=hw,
        req=FitRequest(
            profile_id="synthetic-rtx4070-12", task="coding", context_tokens=32768, kv_quant="FP16"
        ),
    )
    q8 = recommend_models(
        hardware=hw,
        req=FitRequest(
            profile_id="synthetic-rtx4070-12", task="coding", context_tokens=32768, kv_quant="Q8_0"
        ),
    )
    q4 = recommend_models(
        hardware=hw,
        req=FitRequest(
            profile_id="synthetic-rtx4070-12", task="coding", context_tokens=32768, kv_quant="Q4_0"
        ),
    )
    m_fp16 = next(r for r in fp16.recommendations if r.model_id == "llama-3.1-8b-instruct")
    m_q8 = next(r for r in q8.recommendations if r.model_id == "llama-3.1-8b-instruct")
    m_q4 = next(r for r in q4.recommendations if r.model_id == "llama-3.1-8b-instruct")

    assert m_q8.memory.kv_cache_gb < m_fp16.memory.kv_cache_gb * 0.55
    assert m_q4.memory.kv_cache_gb < m_q8.memory.kv_cache_gb * 0.55
    assert any("Quantized KV cache (Q4_0)" in w for w in m_q4.uncertainty_warnings)


def test_gguf_binary_header_inspector(tmp_path: Path) -> None:
    valid_file = tmp_path / "sample.gguf"
    header = struct.pack("<4sIQQ", b"GGUF", 3, 291, 24)
    valid_file.write_bytes(header + b"\x00" * 64)

    info = inspect_gguf_file(str(valid_file))
    assert info.valid_gguf is True
    assert info.magic == "GGUF"
    assert info.version == 3
    assert info.tensor_count == 291
    assert info.metadata_kv_count == 24
    assert info.file_size_bytes == 88

    bad_file = tmp_path / "corrupt.gguf"
    bad_file.write_bytes(b"NOTG" + b"\x00" * 32)
    bad_info = inspect_gguf_file(str(bad_file))
    assert bad_info.valid_gguf is False
    assert bad_info.sha256 == "skipped-invalid-gguf"

    with pytest.raises(GGUFValidationError, match="traversal"):
        inspect_gguf_file(str(tmp_path / ".." / "escape.gguf"))

    models_dir = tmp_path / "models"
    models_dir.mkdir(parents=True)
    with pytest.raises(GGUFValidationError, match="escapes"):
        inspect_gguf_file(str(valid_file), allowed_dir=models_dir)

    cfg = Settings(data_dir=tmp_path / "data", models_dir=models_dir)
    with TestClient(create_app(cfg)) as client:
        resp = client.post("/api/v1/catalog/inspect-gguf", json={"file_path": str(valid_file)})
        assert resp.status_code == 200
        assert resp.json()["valid_gguf"] is True


@pytest.mark.asyncio
async def test_http_206_range_resumable_download(tmp_path: Path, monkeypatch) -> None:
    full_bytes = b"hello world from localflow range resume"
    expected_sha = hashlib.sha256(full_bytes).hexdigest()

    entry = get_catalog_entry("phi-4-mini-instruct")
    assert entry is not None
    entry.variants[0].download_url = "https://example.invalid/phi4.gguf"
    entry.variants[0].sha256 = expected_sha
    monkeypatch.setattr("localflow.downloads.get_catalog_entry", lambda _mid: entry)

    dest_dir = tmp_path / "models"
    dest_dir.mkdir(parents=True)
    part_file = dest_dir / "phi-4-mini-instruct.q4_k_m.gguf.part"
    part_file.write_bytes(full_bytes[:12])

    def range_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("Range") == "bytes=12-"
        remaining = full_bytes[12:]
        return httpx.Response(
            206,
            content=remaining,
            headers={"Content-Length": str(len(remaining))},
        )

    store = LocalFlowStore(tmp_path / "db.sqlite")
    async with httpx.AsyncClient(transport=httpx.MockTransport(range_handler)) as client:
        mgr = DownloadManager(store, dest_dir, "http://127.0.0.1:11434", http_client=client)
        job = await mgr.start_download(
            DownloadRequest(
                model_id="phi-4-mini-instruct",
                quant="Q4_K_M",
                runtime_id="llamacpp",
                destination_dir=str(dest_dir),
                simulate=False,
            ),
            offline_mode=False,
            run_inline=True,
        )
    assert job.status == "completed"
    assert job.integrity_verified is True
    assert job.sha256_actual == expected_sha
    assert Path(job.destination_path).read_bytes() == full_bytes


def test_custom_benchmark_suites_and_gateway_controls(tmp_path: Path) -> None:
    cfg = Settings(
        data_dir=tmp_path / "data",
        models_dir=tmp_path / "models",
        rate_limit_rpm=3,
    )
    with TestClient(create_app(cfg)) as client:
        # Custom suite creation + run + delete
        conflict = client.post(
            "/api/v1/benchmarks/suites",
            json={
                "suite_id": "coding_python_algo",
                "name": "Dup",
                "task": "coding",
                "description": "Conflict test",
                "prompt": "Write code",
                "evaluator_type": "contains_all",
                "evaluator_arg": "def",
            },
        )
        assert conflict.status_code == 400

        created_suite = client.post(
            "/api/v1/benchmarks/suites",
            json={
                "suite_id": "custom_py_ast",
                "name": "Custom AST Check",
                "task": "coding",
                "description": "Custom AST test",
                "prompt": "Write a Python binary_search function.",
                "evaluator_type": "python_ast",
                "evaluator_arg": "binary_search",
            },
        )
        assert created_suite.status_code == 201

        run = client.post(
            "/api/v1/benchmarks/run",
            json={
                "runtime_id": "simulated",
                "model_id": "qwen2.5-coder:7b-q4_k_m",
                "suite_id": "custom_py_ast",
            },
        )
        assert run.status_code == 201
        assert run.json()["quality_score"] == 1.0
        assert client.delete("/api/v1/benchmarks/suites/custom_py_ast").status_code == 204

        # Telemetry history populated
        assert client.get("/api/v1/telemetry").status_code == 200
        hist = client.get("/api/v1/telemetry/history")
        assert hist.status_code == 200
        assert len(hist.json()) >= 1

        # Scoped tokens + rate limit (3 RPM) + gateway stats
        read_tok = client.post("/api/v1/gateway/tokens", json={"label": "reader", "scope": "read"}).json()[
            "plaintext_token"
        ]
        inf_tok = client.post(
            "/api/v1/gateway/tokens", json={"label": "worker", "scope": "inference"}
        ).json()["plaintext_token"]
        client.post("/api/v1/gateway/auth-policy?require_auth_on_localhost=true")

        assert client.get("/v1/models", headers={"Authorization": f"Bearer {read_tok}"}).status_code == 200
        assert (
            client.post(
                "/v1/chat/completions",
                headers={"Authorization": f"Bearer {read_tok}"},
                json={"model": "auto", "messages": [{"role": "user", "content": "hi"}]},
            ).status_code
            == 403
        )

        # Rate limit = 3 RPM: 3 calls succeed (200), 4th returns 429
        for _ in range(3):
            ok = client.post(
                "/v1/chat/completions",
                headers={"Authorization": f"Bearer {inf_tok}"},
                json={"model": "auto", "messages": [{"role": "user", "content": "hi"}]},
            )
            assert ok.status_code == 200

        limited = client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {inf_tok}"},
            json={"model": "auto", "messages": [{"role": "user", "content": "hi"}]},
        )
        assert limited.status_code == 429
        retry_after = int(limited.headers.get("Retry-After", "0"))
        assert 1 <= retry_after <= 60
        assert limited.headers.get("X-RateLimit-Remaining") == "0"

        stats = client.get("/api/v1/gateway/stats").json()
        assert stats["total_requests"] >= 3
        assert stats["simulated_requests"] >= 3
        assert stats["rate_limit_rpm"] == 3
        assert stats["p50_latency_ms"] >= 0.0


def test_v21_security_rbac_ssrf_and_rate_headers(tmp_path: Path) -> None:
    cfg = Settings(
        data_dir=tmp_path / "data",
        models_dir=tmp_path / "models",
        offline_mode=True,
        rate_limit_rpm=5,
    )
    with TestClient(create_app(cfg)) as client:
        # Offline mode blocks non-loopback custom runtime URLs (SSRF/egress guard)
        blocked_rt = client.post(
            "/api/v1/runtimes/custom",
            json={
                "runtime_id": "remote-vllm",
                "display_name": "Remote",
                "endpoint": "https://api.example.com:8000",
            },
        )
        assert blocked_rt.status_code == 403

        # Mint admin & inference tokens, then enforce localhost auth
        adm_tok = client.post("/api/v1/gateway/tokens", json={"label": "adm", "scope": "admin"}).json()[
            "plaintext_token"
        ]
        inf_tok = client.post("/api/v1/gateway/tokens", json={"label": "inf", "scope": "inference"}).json()[
            "plaintext_token"
        ]
        client.post(
            "/api/v1/gateway/auth-policy?require_auth_on_localhost=true",
            headers={"Authorization": f"Bearer {adm_tok}"},
        )

        # Inference token lacks admin permission on control plane
        assert (
            client.patch(
                "/api/v1/settings",
                json={"offline_mode": False},
                headers={"Authorization": f"Bearer {inf_tok}"},
            ).status_code
            == 403
        )
        # Admin token unlocks settings change and now external endpoint is allowed
        assert (
            client.patch(
                "/api/v1/settings",
                json={"offline_mode": False},
                headers={"Authorization": f"Bearer {adm_tok}"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/v1/runtimes/custom",
                json={
                    "runtime_id": "lan-vllm",
                    "display_name": "LAN vLLM",
                    "endpoint": "http://192.168.1.50:8000",
                },
                headers={"Authorization": f"Bearer {adm_tok}"},
            ).status_code
            == 201
        )

        # Rate-limit quota headers returned on /v1/chat/completions
        res = client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {inf_tok}"},
            json={"model": "auto", "messages": [{"role": "user", "content": "hi"}]},
        )
        assert res.status_code == 200
        assert res.headers.get("X-RateLimit-Limit") == "5"
        assert res.headers.get("X-RateLimit-Remaining") == "4"
