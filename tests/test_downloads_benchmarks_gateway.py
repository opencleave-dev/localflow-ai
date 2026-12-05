"""Tests for downloads, cancellation, benchmarks, gateway auth, and routing fallback."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from localflow.api import create_app
from localflow.config import Settings
from localflow.schemas import DownloadRequest


def _make_app(tmp_path: Path, **overrides):
    cfg = Settings(
        data_dir=tmp_path / "data",
        models_dir=tmp_path / "models",
        offline_mode=True,
        **overrides,
    )
    return create_app(cfg)


@pytest.mark.asyncio
async def test_simulated_download_and_cancellation(tmp_path: Path) -> None:
    app = _make_app(tmp_path)
    state = app.state.localflow
    dest_dir = tmp_path / "dl"

    # 1. Path traversal rejected
    with pytest.raises(Exception, match="traversal"):
        await state.downloads.start_download(
            DownloadRequest(
                model_id="phi-4-mini-instruct",
                quant="Q4_K_M",
                runtime_id="simulated",
                destination_dir=str(dest_dir / ".." / "escape"),
                simulate=True,
            ),
            offline_mode=True,
        )

    # 2. Unsupported quantization for runtime rejected
    with pytest.raises(Exception, match="not verified"):
        await state.downloads.start_download(
            DownloadRequest(
                model_id="qwen2.5-coder-7b-instruct",
                quant="AWQ-4bit",
                runtime_id="ollama",
                destination_dir=str(dest_dir),
                simulate=True,
            ),
            offline_mode=True,
        )

    # 3. Completed simulated download with SHA-256 verification
    completed = await state.downloads.start_download(
        DownloadRequest(
            model_id="phi-4-mini-instruct",
            quant="Q4_K_M",
            runtime_id="simulated",
            destination_dir=str(dest_dir),
            simulate=True,
        ),
        offline_mode=True,
        run_inline=True,
    )
    assert completed.status == "completed"
    assert completed.integrity_verified is True
    assert completed.sha256_actual == completed.sha256_expected
    assert Path(completed.destination_path).exists()

    # 4. Interrupted download cancellation cleans up .part file
    job = await state.downloads.start_download(
        DownloadRequest(
            model_id="qwen2.5-coder-7b-instruct",
            quant="Q4_K_M",
            runtime_id="simulated",
            destination_dir=str(dest_dir),
            simulate=True,
        ),
        offline_mode=True,
        run_inline=False,
    )
    await asyncio.sleep(0.03)
    cancelled = await state.downloads.cancel_job(job.job_id)
    assert cancelled is not None
    assert cancelled.status == "cancelled"
    assert not Path(f"{cancelled.destination_path}.part").exists()


def test_benchmark_run_compare_export_and_privacy(tmp_path: Path) -> None:
    app = _make_app(tmp_path)
    with TestClient(app) as client:
        r1 = client.post(
            "/api/v1/benchmarks/run",
            json={
                "runtime_id": "simulated",
                "model_id": "qwen2.5-coder:7b-q4_k_m",
                "quant": "Q4_K_M",
                "suite_id": "coding_python_algo",
                "hardware_profile_id": "synthetic-rtx4070-12",
            },
        )
        assert r1.status_code == 201
        run1 = r1.json()
        assert run1["run_mode"] == "simulated"
        assert run1["quality_score"] == 1.0

        r2 = client.post(
            "/api/v1/benchmarks/run",
            json={
                "runtime_id": "simulated",
                "model_id": "phi-4-mini-3.8b-q4_k_m",
                "quant": "Q4_K_M",
                "suite_id": "structured_json_extract",
                "hardware_profile_id": "synthetic-rtx4070-12",
            },
        )
        assert r2.status_code == 201
        run2 = r2.json()

        cmp_resp = client.get(f"/api/v1/benchmarks/compare?run_ids={run1['run_id']},{run2['run_id']}")
        assert cmp_resp.status_code == 200
        cmp_data = cmp_resp.json()
        assert cmp_data["fastest_tps_run_id"] == run2["run_id"]
        assert cmp_data["contains_mixed_modes"] is False

        csv_resp = client.get("/api/v1/benchmarks/export?format=csv")
        assert csv_resp.status_code == 200
        assert "run_mode" in csv_resp.text
        assert "simulated" in csv_resp.text


def test_gateway_auth_lan_guard_and_token_enforcement(tmp_path: Path) -> None:
    # LAN bind without any tokens MUST refuse startup
    lan_app = _make_app(tmp_path / "lan", host="0.0.0.0")
    with pytest.raises(RuntimeError, match="Refusing to bind outside localhost"), TestClient(lan_app):
        pass

    # Localhost app with token enforcement enabled
    app = _make_app(tmp_path / "local")
    with TestClient(app) as client:
        tok_resp = client.post("/api/v1/gateway/tokens", json={"label": "ci-test"})
        assert tok_resp.status_code == 201
        token = tok_resp.json()["plaintext_token"]
        assert token.startswith("lf_")

        pol = client.post("/api/v1/gateway/auth-policy?require_auth_on_localhost=true")
        assert pol.status_code == 200

        # Unauthenticated rejected
        unauth = client.get("/v1/models")
        assert unauth.status_code == 401

        # Wrong token rejected
        bad = client.get("/v1/models", headers={"Authorization": "Bearer lf_wrong_token"})
        assert bad.status_code == 401

        # Valid token succeeds
        ok = client.get("/v1/models", headers={"Authorization": f"Bearer {token}"})
        assert ok.status_code == 200
        assert ok.json()["object"] == "list"


def test_routing_fallback_explain_streaming_and_zero_prompt_storage(tmp_path: Path) -> None:
    app = _make_app(tmp_path)
    with TestClient(app) as client:
        # Explain route when primary 'ollama' is offline -> falls back to 'simulated'
        explain_resp = client.post(
            "/api/v1/routes/explain",
            json={
                "task": "coding",
                "modality": "text",
                "context_tokens": 4096,
                "latency_preference": "balanced",
                "privacy_mode": "strict_local",
            },
        )
        assert explain_resp.status_code == 200
        explain = explain_resp.json()
        assert explain["selected_runtime"] == "simulated"
        assert explain["used_fallback"] is True
        assert explain["is_simulated"] is True

        # Actual /v1/chat/completions with secret sentinel in user prompt
        secret_sentinel = "PRIVATE_USER_SECRET_STRING_9941"
        chat_resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "auto",
                "task": "coding",
                "messages": [{"role": "user", "content": f"Write binary_search for {secret_sentinel}"}],
            },
        )
        assert chat_resp.status_code == 200
        assert chat_resp.headers["X-LocalFlow-Fallback"] == "true"
        assert chat_resp.headers["X-LocalFlow-Mode"] == "simulated"
        body = chat_resp.json()
        assert body["choices"][0]["message"]["role"] == "assistant"
        assert body["localflow"]["used_fallback"] is True

        # Streaming SSE check
        stream_resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "auto",
                "task": "chat",
                "stream": True,
                "messages": [{"role": "user", "content": "Hello stream"}],
            },
        )
        assert stream_resp.status_code == 200
        assert "data: [DONE]" in stream_resp.text

        # Unsupported capability on llamacpp embeddings returns explicit 501
        emb_501 = client.post(
            "/v1/embeddings",
            json={"model": "llamacpp/local-model", "input": "test"},
        )
        assert emb_501.status_code == 501

        # Verify SQLite logs contain metadata ONLY and NEVER the prompt body
        logs_resp = client.get("/api/v1/gateway/logs")
        assert logs_resp.status_code == 200
        logs_json = json.dumps(logs_resp.json())
        assert "prompt_content_not_stored" in logs_json
        assert secret_sentinel not in logs_json
