"""V3 tests: GGUF KV metadata decoding, custom catalog, multi-shard mmproj, sweeps, arena & metrics."""

from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from localflow.api import create_app
from localflow.config import Settings
from localflow.downloads import DownloadManager
from localflow.gguf import inspect_gguf_file
from localflow.schemas import CustomModelCreate, DownloadRequest
from localflow.storage import LocalFlowStore


def _pack_gguf_str(text: str) -> bytes:
    raw = text.encode("utf-8")
    return struct.pack("<Q", len(raw)) + raw


def test_gguf_kv_metadata_decoder(tmp_path: Path) -> None:
    kv_entries = b"".join(
        [
            _pack_gguf_str("general.architecture") + struct.pack("<I", 8) + _pack_gguf_str("qwen2"),
            _pack_gguf_str("general.name") + struct.pack("<I", 8) + _pack_gguf_str("Qwen2.5-Test-7B"),
            _pack_gguf_str("general.file_type") + struct.pack("<II", 4, 15),
            # Small scalar uint32 array (2 elements) should be skipped without blocking context_length
            _pack_gguf_str("general.dummy_ints") + struct.pack("<IIQII", 9, 4, 2, 11, 22),
            _pack_gguf_str("qwen2.context_length") + struct.pack("<II", 4, 32768),
            # Simulated tokenizer array marker to confirm bounded stop before array payload
            _pack_gguf_str("tokenizer.ggml.tokens") + struct.pack("<IIQ", 9, 8, 1),
        ]
    )
    header = struct.pack("<4sIQQ", b"GGUF", 3, 128, 6)
    sample = tmp_path / "qwen-meta.gguf"
    sample.write_bytes(header + kv_entries + b"\x00" * 32)

    info = inspect_gguf_file(str(sample))
    assert info.valid_gguf is True
    assert info.architecture == "qwen2"
    assert info.model_name == "Qwen2.5-Test-7B"
    assert info.quantization == "Q4_K_M"
    assert info.context_length == 32768


def test_custom_catalog_models_advisor_and_disk_artifacts(tmp_path: Path) -> None:
    models_dir = tmp_path / "models"
    models_dir.mkdir(parents=True)
    disk_gguf = models_dir / "local-custom.gguf"
    disk_gguf.write_bytes(struct.pack("<4sIQQ", b"GGUF", 3, 12, 0) + b"\x00" * 16)

    cfg = Settings(data_dir=tmp_path / "data", models_dir=models_dir, offline_mode=True)
    with TestClient(create_app(cfg)) as client:
        # Import custom model into SQLite catalog
        created = client.post(
            "/api/v1/catalog/custom",
            json={
                "model_id": "custom-qwen3-8b",
                "name": "Custom Qwen3 8B",
                "parameters_b": 8.0,
                "estimated_file_gb": 4.9,
                "license_id": "apache-2.0",
                "license_name": "Apache 2.0",
                "license_url": "https://www.apache.org/licenses/LICENSE-2.0",
                "source_repo": "org/custom-qwen3-8b-GGUF",
                "description": "Custom imported test model.",
            },
        )
        assert created.status_code == 201
        assert created.json()["is_custom"] is True

        # Custom model searchable in catalog & ranked in Fit Advisor
        cat = client.get("/api/v1/catalog?q=Custom Qwen3").json()
        assert any(m["model_id"] == "custom-qwen3-8b" for m in cat)

        adv = client.post(
            "/api/v1/advisor/recommend",
            json={"profile_id": "synthetic-rtx4070-12", "task": "coding", "context_tokens": 8192},
        ).json()
        assert any(r["model_id"] == "custom-qwen3-8b" for r in adv["recommendations"])

        # Local disk artifact inventory & safe deletion
        files = client.get("/api/v1/downloads/local-files").json()
        assert len(files) == 1
        assert files[0]["relative_path"] == "local-custom.gguf"
        assert files[0]["artifact_kind"] == "gguf"

        assert client.delete("/api/v1/downloads/local-files?path=../escape.gguf").status_code == 400
        assert client.delete("/api/v1/downloads/local-files?path=local-custom.gguf").status_code == 204
        assert client.get("/api/v1/downloads/local-files").json() == []
        assert client.delete("/api/v1/catalog/custom/custom-qwen3-8b").status_code == 204


@pytest.mark.asyncio
async def test_multi_shard_and_mmproj_download(tmp_path: Path) -> None:
    shard1 = b"GGUF" + b"A" * 64
    shard2 = b"GGUF" + b"B" * 64
    mmproj = b"GGUF" + b"M" * 32
    expected_sha = hashlib.sha256(shard1 + shard2).hexdigest()

    store = LocalFlowStore(tmp_path / "db.sqlite")
    from localflow.catalog import build_custom_catalog_entry

    store.save_custom_model(
        build_custom_catalog_entry(
            CustomModelCreate(
                model_id="sharded-vision-7b",
                name="Sharded Vision 7B",
                parameters_b=7.0,
                modalities=["text", "vision"],
                estimated_file_gb=4.5,
                license_id="mit",
                license_name="MIT",
                license_url="https://opensource.org/licenses/MIT",
                source_repo="org/sharded-vision-7b",
                description="Sharded test model",
                download_url="https://example.invalid/model-00001-of-00002.gguf",
                extra_urls=["https://example.invalid/model-00002-of-00002.gguf"],
                mmproj_url="https://example.invalid/mmproj.gguf",
                sha256=expected_sha,
            )
        )
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("00001-of-00002.gguf"):
            return httpx.Response(200, content=shard1)
        if request.url.path.endswith("00002-of-00002.gguf"):
            return httpx.Response(200, content=shard2)
        if request.url.path.endswith("mmproj.gguf"):
            return httpx.Response(200, content=mmproj)
        return httpx.Response(404)

    dest = tmp_path / "models"
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        mgr = DownloadManager(store, dest, "http://127.0.0.1:11434", http_client=client)
        job = await mgr.start_download(
            DownloadRequest(
                model_id="sharded-vision-7b",
                quant="Q4_K_M",
                runtime_id="llamacpp",
                destination_dir=str(dest),
                simulate=False,
            ),
            offline_mode=False,
            run_inline=True,
        )

    assert job.status == "completed"
    assert job.shard_count == 2
    assert job.mmproj_downloaded is True
    assert job.integrity_verified is True
    assert (dest / "sharded-vision-7b.mmproj.gguf").read_bytes() == mmproj


def test_benchmark_sweep_markdown_gateway_arena_and_metrics(tmp_path: Path) -> None:
    cfg = Settings(data_dir=tmp_path / "data", models_dir=tmp_path / "models")
    with TestClient(create_app(cfg)) as client:
        sweep = client.post(
            "/api/v1/benchmarks/sweep",
            json={
                "runtime_id": "simulated",
                "model_id": "qwen2.5-coder:7b-q4_k_m",
                "quant": "Q4_K_M",
                "suite_id": "coding_python_algo",
                "contexts": [4096, 8192],
            },
        )
        assert sweep.status_code == 201
        runs = sweep.json()
        assert len(runs) == 2
        assert [r["context_tokens"] for r in runs] == [4096, 8192]

        md = client.get("/api/v1/benchmarks/export?format=markdown")
        assert md.status_code == 200
        assert "# LocalFlow AI Benchmark Report" in md.text
        assert "SIMULATED" in md.text

        sentinel = "PRIVATE_ARENA_SECRET_42"
        arena = client.post(
            "/api/v1/gateway/compare",
            json={
                "prompt": f"Write binary_search for {sentinel}",
                "candidates": [
                    {"runtime_id": "simulated", "model_id": "qwen2.5-coder:7b-q4_k_m"},
                    {"runtime_id": "simulated", "model_id": "phi-4-mini-3.8b-q4_k_m"},
                ],
            },
        )
        assert arena.status_code == 200
        pairs = arena.json()
        assert len(pairs) == 2
        assert all(p["run_mode"] == "simulated" for p in pairs)
        assert sentinel not in json.dumps(client.get("/api/v1/gateway/logs").json())

        prom = client.get("/metrics")
        assert prom.status_code == 200
        assert "text/plain" in prom.headers["content-type"]
        assert "localflow_host_cpu_percent" in prom.text
        assert "localflow_benchmarks_total" in prom.text
        assert sentinel not in prom.text


def test_v31_security_and_multishard_failure_cleanup(tmp_path: Path) -> None:
    cfg = Settings(data_dir=tmp_path / "data", models_dir=tmp_path / "models")
    with TestClient(create_app(cfg)) as client:
        # Custom catalog rejects invalid license and non-http URLs
        bad_lic = client.post(
            "/api/v1/catalog/custom",
            json={
                "model_id": "bad-lic-model",
                "name": "Bad License",
                "parameters_b": 3.0,
                "estimated_file_gb": 2.0,
                "license_id": "unknown",
                "license_name": "Unknown",
                "license_url": "https://example.invalid/lic",
                "source_repo": "org/bad",
                "description": "Invalid license check",
            },
        )
        assert bad_lic.status_code == 422

        bad_url = client.post(
            "/api/v1/catalog/custom",
            json={
                "model_id": "bad-url-model",
                "name": "Bad URL",
                "parameters_b": 3.0,
                "estimated_file_gb": 2.0,
                "license_id": "mit",
                "license_name": "MIT",
                "license_url": "https://opensource.org/licenses/MIT",
                "source_repo": "org/badurl",
                "description": "Invalid scheme check",
                "download_url": "file:///etc/passwd",
            },
        )
        assert bad_url.status_code == 400

        # /metrics requires Bearer auth when auth enforcement is turned on
        read_tok = client.post("/api/v1/gateway/tokens", json={"label": "prom", "scope": "read"}).json()[
            "plaintext_token"
        ]
        client.post("/api/v1/gateway/auth-policy?require_auth_on_localhost=true")
        assert client.get("/metrics").status_code == 401
        assert client.get("/metrics", headers={"Authorization": f"Bearer {read_tok}"}).status_code == 200


@pytest.mark.asyncio
async def test_multishard_failure_removes_all_part_files(tmp_path: Path) -> None:
    store = LocalFlowStore(tmp_path / "db.sqlite")
    from localflow.catalog import build_custom_catalog_entry

    store.save_custom_model(
        build_custom_catalog_entry(
            CustomModelCreate(
                model_id="failing-shards",
                name="Failing Shards",
                parameters_b=7.0,
                estimated_file_gb=4.5,
                license_id="mit",
                license_name="MIT",
                license_url="https://opensource.org/licenses/MIT",
                source_repo="org/failing-shards",
                description="Fails on shard 2",
                download_url="https://example.invalid/s1.gguf",
                extra_urls=["https://example.invalid/s2.gguf"],
            )
        )
    )

    def fail_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("s1.gguf"):
            return httpx.Response(200, content=b"GGUF" + b"1" * 32)
        return httpx.Response(500)

    dest = tmp_path / "models"
    async with httpx.AsyncClient(transport=httpx.MockTransport(fail_handler)) as client:
        mgr = DownloadManager(store, dest, "http://127.0.0.1:11434", http_client=client)
        job = await mgr.start_download(
            DownloadRequest(
                model_id="failing-shards",
                quant="Q4_K_M",
                runtime_id="llamacpp",
                destination_dir=str(dest),
                simulate=False,
            ),
            offline_mode=False,
            run_inline=True,
        )

    assert job.status == "failed"
    assert list(dest.glob("*.part")) == []
