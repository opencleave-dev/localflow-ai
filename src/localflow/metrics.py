"""Prometheus text exposition formatter (OpenMetrics / 0.0.4) for LocalFlow AI."""

from __future__ import annotations

from localflow.schemas import GatewayStats, RuntimeStatus, TelemetrySnapshot


def _esc(val: str) -> str:
    return val.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def render_prometheus_metrics(
    telemetry: TelemetrySnapshot,
    runtimes: list[RuntimeStatus],
    gateway_stats: GatewayStats,
    benchmark_count: int,
    offline_mode: bool,
) -> str:
    """Render privacy-safe operational metrics without exposing prompt content."""
    lines: list[str] = []

    cpu = telemetry.cpu_percent.value if telemetry.cpu_percent.value is not None else 0.0
    ram_used = telemetry.ram_used_gb.value if telemetry.ram_used_gb.value is not None else 0.0
    ram_total = telemetry.ram_total_gb.value if telemetry.ram_total_gb.value is not None else 0.0

    lines.extend(
        [
            "# HELP localflow_host_cpu_percent Current host CPU utilization percentage",
            "# TYPE localflow_host_cpu_percent gauge",
            f"localflow_host_cpu_percent {cpu}",
            "# HELP localflow_host_ram_used_bytes Host memory currently allocated in bytes",
            "# TYPE localflow_host_ram_used_bytes gauge",
            f"localflow_host_ram_used_bytes {int(ram_used * (1024**3))}",
            "# HELP localflow_host_ram_total_bytes Total physical host memory in bytes",
            "# TYPE localflow_host_ram_total_bytes gauge",
            f"localflow_host_ram_total_bytes {int(ram_total * (1024**3))}",
            "# HELP localflow_offline_mode Whether strict offline privacy mode is enabled (1=on, 0=off)",
            "# TYPE localflow_offline_mode gauge",
            f"localflow_offline_mode {1 if offline_mode else 0}",
            "# HELP localflow_runtime_online Runtime availability status (1=online, 0=offline/stopped)",
            "# TYPE localflow_runtime_online gauge",
        ]
    )
    for rt in runtimes:
        up = 1 if rt.status == "online" else 0
        lines.append(
            f'localflow_runtime_online{{runtime_id="{_esc(rt.runtime_id)}",'
            f'is_simulated="{str(rt.is_simulated).lower()}"}} {up}'
        )

    if telemetry.gpu_utilization_pct.supported and telemetry.gpu_utilization_pct.value is not None:
        lines.extend(
            [
                "# HELP localflow_gpu_utilization_percent Directly detected GPU utilization percentage",
                "# TYPE localflow_gpu_utilization_percent gauge",
                f"localflow_gpu_utilization_percent {telemetry.gpu_utilization_pct.value}",
            ]
        )
    if telemetry.vram_used_mb.supported and telemetry.vram_used_mb.value is not None:
        lines.extend(
            [
                "# HELP localflow_gpu_vram_used_bytes Directly detected GPU VRAM allocated in bytes",
                "# TYPE localflow_gpu_vram_used_bytes gauge",
                f"localflow_gpu_vram_used_bytes {int(telemetry.vram_used_mb.value * (1024**2))}",
            ]
        )

    lines.extend(
        [
            "# HELP localflow_gateway_requests_total Total gateway inference calls by provenance mode",
            "# TYPE localflow_gateway_requests_total counter",
            f'localflow_gateway_requests_total{{mode="real"}} {gateway_stats.real_requests}',
            f'localflow_gateway_requests_total{{mode="simulated"}} {gateway_stats.simulated_requests}',
            f'localflow_gateway_requests_total{{mode="blocked"}} {gateway_stats.blocked_requests}',
            "# HELP localflow_gateway_latency_p50_ms Median gateway latency in milliseconds",
            "# TYPE localflow_gateway_latency_p50_ms gauge",
            f"localflow_gateway_latency_p50_ms {gateway_stats.p50_latency_ms}",
            "# HELP localflow_gateway_latency_p95_ms 95th-percentile gateway latency in milliseconds",
            "# TYPE localflow_gateway_latency_p95_ms gauge",
            f"localflow_gateway_latency_p95_ms {gateway_stats.p95_latency_ms}",
            "# HELP localflow_gateway_rate_limit_rpm Configured inference RPM rate limit",
            "# TYPE localflow_gateway_rate_limit_rpm gauge",
            f"localflow_gateway_rate_limit_rpm {gateway_stats.rate_limit_rpm}",
            "# HELP localflow_benchmarks_total Total persisted benchmark runs",
            "# TYPE localflow_benchmarks_total gauge",
            f"localflow_benchmarks_total {benchmark_count}",
        ]
    )
    return "\n".join(lines) + "\n"
