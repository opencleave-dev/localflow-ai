"""Full-stack FastAPI contract, settings persistence, and built-SPA serving integration tests."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from localflow.api import create_app
from localflow.config import Settings


def test_full_acceptance_journey_via_http_api(tmp_path: Path) -> None:
    # Build minimal SPA index.html to verify unified static asset mounting
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<html><body>LocalFlow AI</body></html>", encoding="utf-8")

    cfg = Settings(
        data_dir=tmp_path / "data",
        models_dir=tmp_path / "models",
        offline_mode=True,
    )
    app = create_app(cfg, static_dir=dist_dir)

    with TestClient(app) as client:
        # 1. Health & static SPA root
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["offline_mode"] is True

        spa = client.get("/")
        assert spa.status_code == 200
        assert "LocalFlow AI" in spa.text

        # 2. Hardware probe & profile switching
        profiles = client.get("/api/v1/hardware/profiles")
        assert profiles.status_code == 200
        assert len(profiles.json()) >= 5

        patched = client.patch(
            "/api/v1/settings",
            json={"active_profile_id": "synthetic-rtx4070-12"},
        )
        assert patched.status_code == 200
        assert patched.json()["active_profile_id"] == "synthetic-rtx4070-12"

        # 3. Fit Advisor returns bounded 0..100 scores
        adv = client.post(
            "/api/v1/advisor/recommend",
            json={
                "profile_id": "synthetic-rtx4070-12",
                "task": "coding",
                "context_tokens": 8192,
                "modality": "text",
                "latency_preference": "balanced",
                "privacy_preference": "strict_local",
            },
        )
        assert adv.status_code == 200
        recs = adv.json()["recommendations"]
        assert len(recs) > 0
        assert all(0 <= r["overall_score"] <= 100 for r in recs)

        # 4. Run benchmark on Simulated Runtime & check telemetry unsupported flags
        bench = client.post(
            "/api/v1/benchmarks/run",
            json={
                "runtime_id": "simulated",
                "model_id": "qwen2.5-coder:7b-q4_k_m",
                "quant": "Q4_K_M",
                "suite_id": "reasoning_logic",
                "hardware_profile_id": "synthetic-rtx4070-12",
            },
        )
        assert bench.status_code == 201
        assert bench.json()["run_mode"] == "simulated"

        telemetry = client.get("/api/v1/telemetry")
        assert telemetry.status_code == 200
        assert telemetry.json()["gpu_utilization_pct"]["supported"] is False

        # 5. Cloud route creation blocked while allow_cloud_providers=false
        cloud_block = client.post(
            "/api/v1/routes",
            json={
                "name": "Blocked Cloud Route",
                "priority": 50,
                "enabled": True,
                "task": "chat",
                "modality": "text",
                "max_context": 8192,
                "latency_preference": "balanced",
                "privacy_mode": "cloud_optional",
                "target_runtime": "simulated",
                "target_model": "x",
            },
        )
        assert cloud_block.status_code == 403

        # 6. OpenAPI schema & unknown resource error handling
        openapi = client.get("/openapi.json")
        assert openapi.status_code == 200
        assert "/v1/chat/completions" in openapi.json()["paths"]
        assert client.get("/api/v1/catalog/nonexistent-model").status_code == 404

        # 7. Benchmark get/delete CRUD & export order check
        run_id = bench.json()["run_id"]
        assert client.get(f"/api/v1/benchmarks/{run_id}").status_code == 200
        assert client.get("/api/v1/benchmarks/export?format=csv").status_code == 200
        assert client.delete(f"/api/v1/benchmarks/{run_id}").status_code == 204
        assert client.get(f"/api/v1/benchmarks/{run_id}").status_code == 404

        # 8. Gateway strict input validation, direct discovered-model matching, & multi-chunk SSE
        bad_json = client.post(
            "/v1/chat/completions",
            content="{not-json",
            headers={"Content-Type": "application/json"},
        )
        assert bad_json.status_code == 400

        bad_task = client.post(
            "/v1/chat/completions",
            json={"model": "auto", "task": "invalid_task", "messages": [{"role": "user", "content": "hi"}]},
        )
        assert bad_task.status_code == 422

        direct_model = client.post(
            "/v1/chat/completions",
            json={
                "model": "phi-4-mini-3.8b-q4_k_m",
                "messages": [{"role": "user", "content": "hello"}],
            },
        )
        assert direct_model.status_code == 200
        assert direct_model.headers["X-LocalFlow-Rule"] == "explicit"
        assert direct_model.headers["X-LocalFlow-Fallback"] == "false"

        sse = client.post(
            "/v1/chat/completions",
            json={
                "model": "phi-4-mini-3.8b-q4_k_m",
                "stream": True,
                "messages": [{"role": "user", "content": "Write binary_search"}],
            },
        )
        assert sse.status_code == 200
        chunks = [line for line in sse.text.splitlines() if line.startswith("data: ")]
        assert len(chunks) >= 4
        assert chunks[-1] == "data: [DONE]"
