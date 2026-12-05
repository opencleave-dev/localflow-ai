"""Tests for hardware probing (missing drivers, integrated GPU, multi-GPU) and Fit Advisor."""

from __future__ import annotations

import json
from pathlib import Path

from localflow.advisor import estimate_kv_cache_gb, recommend_models
from localflow.catalog import get_catalog_entry
from localflow.probe import get_profile_by_id, probe_host
from localflow.schemas import FitRequest


def test_probe_missing_nvidia_driver_falls_back_with_warning(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("localflow.probe.platform.system", lambda: "Windows")
    monkeypatch.setattr("localflow.probe.platform.machine", lambda: "AMD64")

    def fake_runner(cmd: list[str]) -> tuple[int, str]:
        if cmd[0] == "nvidia-smi":
            return 1, ""
        if cmd[0] == "powershell" and "Win32_Processor" in " ".join(cmd):
            return 0, "Test x86 Processor"
        if cmd[0] == "powershell" and "Win32_VideoController" in " ".join(cmd):
            payload = [{"Name": "NVIDIA GeForce RTX 4070", "AdapterRAM": 4293918720, "DriverVersion": "31.0"}]
            return 0, json.dumps(payload)
        return 1, ""

    profile = probe_host(data_dir=tmp_path, runner=fake_runner)
    assert profile.is_synthetic is False
    assert "cuda" not in profile.accelerators
    assert len(profile.gpus) == 1
    assert profile.gpus[0].vram_source == "estimated"
    assert any("nvidia-smi is unavailable" in w for w in profile.warnings)


def test_probe_integrated_gpu_marks_vram_unavailable(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("localflow.probe.platform.system", lambda: "Windows")

    def fake_runner(cmd: list[str]) -> tuple[int, str]:
        if cmd[0] == "nvidia-smi":
            return 1, ""
        if cmd[0] == "powershell" and "Win32_Processor" in " ".join(cmd):
            return 0, "13th Gen Intel(R) Core(TM) i5-1334U"
        if cmd[0] == "powershell" and "Win32_VideoController" in " ".join(cmd):
            payload = {
                "Name": "Intel(R) Iris(R) Xe Graphics",
                "AdapterRAM": 2147479552,
                "DriverVersion": "32.0.101.7088",
            }
            return 0, json.dumps(payload)
        return 1, ""

    profile = probe_host(data_dir=tmp_path, runner=fake_runner)
    assert profile.gpus[0].device_type == "integrated"
    assert profile.gpus[0].vram_source == "unavailable"
    assert profile.gpus[0].vram_total_mb is None
    assert profile.total_vram_gb == 0.0
    assert any("Integrated GPU detected" in w for w in profile.warnings)


def test_probe_multiple_gpus_nvidia_smi(tmp_path: Path) -> None:
    def fake_runner(cmd: list[str]) -> tuple[int, str]:
        if cmd[0] == "nvidia-smi":
            return (
                0,
                "0, NVIDIA GeForce RTX 3090, 24576, 24000, 550.120, 8.6\n"
                "1, NVIDIA GeForce RTX 3090, 24576, 23900, 550.120, 8.6\n",
            )
        return 1, ""

    profile = probe_host(data_dir=tmp_path, runner=fake_runner)
    assert len(profile.gpus) == 2
    assert profile.total_vram_gb == 48.0
    assert all(gpu.vram_source == "detected" for gpu in profile.gpus)
    assert "cuda" in profile.accelerators


def test_advisor_flags_insufficient_memory_on_edge_node() -> None:
    edge_hw = get_profile_by_id("synthetic-edge-4gb")
    response = recommend_models(
        hardware=edge_hw,
        req=FitRequest(profile_id="synthetic-edge-4gb", task="reasoning", context_tokens=16384),
    )
    by_id = {rec.model_id: rec for rec in response.recommendations}
    assert by_id["llama-3.3-70b-instruct"].fit_tier == "incompatible"
    assert by_id["qwen2.5-14b-instruct"].fit_tier == "incompatible"
    assert len(by_id["llama-3.3-70b-instruct"].uncertainty_warnings) > 0
    assert by_id["phi-4-mini-instruct"].fit_tier in {"tight_vram", "hybrid_offload", "comfortable_vram"}


def test_advisor_multi_gpu_fits_70b_and_warns_overhead() -> None:
    dual_hw = get_profile_by_id("synthetic-dual-rtx3090-48")
    response = recommend_models(
        hardware=dual_hw,
        req=FitRequest(profile_id="synthetic-dual-rtx3090-48", task="reasoning", context_tokens=4096),
    )
    by_id = {rec.model_id: rec for rec in response.recommendations}
    assert all(0.0 <= rec.overall_score <= 100.0 for rec in response.recommendations)
    rec_70b = by_id["llama-3.3-70b-instruct"]
    assert rec_70b.fit_tier in {"comfortable_vram", "tight_vram", "hybrid_offload"}
    assert any("Multi-GPU" in w for w in rec_70b.uncertainty_warnings)

    entry_8b = get_catalog_entry("llama-3.1-8b-instruct")
    assert entry_8b is not None
    kv_8k = estimate_kv_cache_gb(entry_8b, 8192)
    kv_32k = estimate_kv_cache_gb(entry_8b, 32768)
    assert kv_32k > kv_8k * 3.5
