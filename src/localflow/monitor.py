"""Host and GPU telemetry monitor with explicit unsupported-metric reporting."""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psutil

from localflow.schemas import HardwareProfile, MetricValue, RuntimeStatus, TelemetrySnapshot


def _query_nvidia_telemetry() -> tuple[float | None, float | None, float | None]:
    nvidia_smi = shutil.which("nvidia-smi")
    if not nvidia_smi:
        return None, None, None
    try:
        res = subprocess.run(  # noqa: S603
            [
                nvidia_smi,
                "--query-gpu=utilization.gpu,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        if res.returncode != 0 or not res.stdout.strip():
            return None, None, None
        util_vals: list[float] = []
        used_vals: list[float] = []
        total_vals: list[float] = []
        for line in res.stdout.strip().splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 3:
                util_vals.append(float(parts[0]))
                used_vals.append(float(parts[1]))
                total_vals.append(float(parts[2]))
        if not util_vals:
            return None, None, None
        return (
            round(sum(util_vals) / len(util_vals), 1),
            round(sum(used_vals), 1),
            round(sum(total_vals), 1),
        )
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None, None, None


def _query_rocm_telemetry() -> tuple[float | None, float | None, float | None]:
    rocm_smi = shutil.which("rocm-smi")
    if not rocm_smi:
        return None, None, None
    try:
        res = subprocess.run(  # noqa: S603
            [rocm_smi, "--showmeminfo", "vram", "--showuse", "--json"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        if res.returncode != 0 or not res.stdout.strip():
            return None, None, None
        parsed = json.loads(res.stdout)
        if not isinstance(parsed, dict):
            return None, None, None
        util_vals: list[float] = []
        used_vals: list[float] = []
        total_vals: list[float] = []
        for card_data in parsed.values():
            if not isinstance(card_data, dict):
                continue
            use_str = card_data.get("GPU use (%)")
            tot_b = card_data.get("VRAM Total Memory (B)")
            used_b = card_data.get("VRAM Total Used Memory (B)")
            if use_str is not None and tot_b is not None and used_b is not None:
                util_vals.append(float(use_str))
                used_vals.append(float(used_b) / (1024**2))
                total_vals.append(float(tot_b) / (1024**2))
        if not util_vals:
            return None, None, None
        return (
            round(sum(util_vals) / len(util_vals), 1),
            round(sum(used_vals), 1),
            round(sum(total_vals), 1),
        )
    except (OSError, subprocess.TimeoutExpired, ValueError, json.JSONDecodeError):
        return None, None, None


def capture_telemetry(
    hardware: HardwareProfile,
    runtimes: list[RuntimeStatus],
    data_dir: Path,
    gateway_rps: float = 0.0,
) -> TelemetrySnapshot:
    vm = psutil.virtual_memory()
    du = psutil.disk_usage(str(data_dir.resolve() if data_dir.exists() else Path.cwd()))
    cpu_pct = psutil.cpu_percent(interval=None)

    gpu_util, vram_used, vram_total = (None, None, None)
    if not hardware.is_synthetic:
        if "cuda" in hardware.accelerators:
            gpu_util, vram_used, vram_total = _query_nvidia_telemetry()
        elif "rocm" in hardware.accelerators:
            gpu_util, vram_used, vram_total = _query_rocm_telemetry()

    if gpu_util is not None and vram_used is not None and vram_total is not None:
        gpu_util_metric = MetricValue(supported=True, value=gpu_util, unit="%", source="detected")
        vram_used_metric = MetricValue(supported=True, value=vram_used, unit="MB", source="detected")
        vram_total_metric = MetricValue(supported=True, value=vram_total, unit="MB", source="detected")
    else:
        reason = (
            "Synthetic hardware profile active; live NVML telemetry disabled."
            if hardware.is_synthetic
            else "No NVIDIA NVML/CUDA telemetry interface detected on host."
        )
        gpu_util_metric = MetricValue(
            supported=False, value=None, unit="%", source="unavailable", reason=reason
        )
        vram_used_metric = MetricValue(
            supported=False, value=None, unit="MB", source="unavailable", reason=reason
        )
        vram_total_metric = MetricValue(
            supported=False, value=None, unit="MB", source="unavailable", reason=reason
        )

    loaded_models: list[dict[str, Any]] = []
    for rt in runtimes:
        if rt.status != "online":
            continue
        for model in rt.models:
            if model.loaded:
                loaded_models.append(
                    {
                        "runtime_id": rt.runtime_id,
                        "is_simulated": rt.is_simulated,
                        "model_id": model.id,
                        "vram_used_mb": model.vram_used_mb,
                    }
                )

    return TelemetrySnapshot(
        captured_at=datetime.now(UTC),
        cpu_percent=MetricValue(supported=True, value=round(cpu_pct, 1), unit="%", source="detected"),
        ram_used_gb=MetricValue(
            supported=True,
            value=round(vm.used / (1024**3), 2),
            unit="GiB",
            source="detected",
        ),
        ram_total_gb=MetricValue(
            supported=True,
            value=round(vm.total / (1024**3), 2),
            unit="GiB",
            source="detected",
        ),
        disk_free_gb=MetricValue(
            supported=True,
            value=round(du.free / (1024**3), 2),
            unit="GiB",
            source="detected",
        ),
        gpu_utilization_pct=gpu_util_metric,
        vram_used_mb=vram_used_metric,
        vram_total_mb=vram_total_metric,
        gateway_rps=round(gateway_rps, 2),
        active_runtime_models=loaded_models,
    )
