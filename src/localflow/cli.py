"""LocalFlow AI companion CLI for hardware inspection, advising, benchmarking, and serving."""

from __future__ import annotations

import asyncio
import json

import typer
import uvicorn
from rich.console import Console
from rich.table import Table

from localflow.adapters import RuntimeRegistry
from localflow.advisor import recommend_models
from localflow.api import create_app
from localflow.benchmark import export_runs_to_markdown, run_benchmark_suite, run_benchmark_sweep
from localflow.config import Settings
from localflow.gguf import GGUFValidationError, inspect_gguf_file
from localflow.probe import get_profile_by_id, probe_host
from localflow.schemas import (
    FitRequest,
    KVQuantType,
    LatencyPreference,
    PrivacyPreference,
    TaskType,
    TokenScope,
)
from localflow.storage import LocalFlowStore

app = typer.Typer(
    name="localflow",
    help="LocalFlow AI — Run the right open model on the hardware you have.",
    no_args_is_help=True,
)
token_app = typer.Typer(help="Manage LocalFlow gateway Bearer tokens.")
app.add_typer(token_app, name="token")
console = Console()


@app.command("probe")
def cmd_probe(
    profile: str | None = typer.Option(
        None, "--profile", help="Inspect host or a synthetic profile id (e.g. synthetic-rtx4070-12)."
    ),
    json_output: bool = typer.Option(False, "--json", help="Print machine-readable JSON."),
) -> None:
    """Probe local OS, CPU, RAM, disk, GPUs, and installed inference binaries."""
    cfg = Settings()
    host = probe_host(cfg.data_dir)
    selected = get_profile_by_id(profile, host_profile=host) if profile else host
    if json_output:
        typer.echo(selected.model_dump_json(indent=2))
        return

    table = Table(title=f"LocalFlow Hardware Report — {selected.label}")
    table.add_column("Subsystem", style="cyan")
    table.add_column("Value")
    table.add_column("Provenance", style="magenta")

    table.add_row("OS / Arch", f"{selected.os_name} ({selected.platform_machine})", "detected")
    table.add_row(
        "CPU",
        f"{selected.cpu.model} ({selected.cpu.logical_cores} threads)",
        selected.cpu.source,
    )
    table.add_row(
        "RAM",
        f"{selected.memory.available_ram_gb} / {selected.memory.total_ram_gb} GiB free",
        selected.memory.source,
    )
    table.add_row(
        "Disk",
        f"{selected.disk.free_gb} / {selected.disk.total_gb} GiB free",
        selected.disk.source,
    )
    if selected.gpus:
        for gpu in selected.gpus:
            vram = f"{gpu.vram_total_mb} MB" if gpu.vram_total_mb else "Shared / Unavailable"
            table.add_row(f"GPU {gpu.index}", f"{gpu.name} ({vram})", gpu.vram_source)
    else:
        table.add_row("GPUs", "None detected", "detected")

    console.print(table)
    console.print(f"[dim]{selected.vram_accuracy_note}[/dim]")
    for warning in selected.warnings:
        console.print(f"[yellow]Warning:[/yellow] {warning}")


@app.command("runtimes")
def cmd_runtimes(
    json_output: bool = typer.Option(False, "--json", help="Print machine-readable JSON."),
) -> None:
    """Discover installed and running inference runtimes without mutating them."""
    cfg = Settings()
    host = probe_host(cfg.data_dir)
    registry = RuntimeRegistry(cfg, binaries=host.runtime_binaries)
    statuses = asyncio.run(registry.probe_all())
    if json_output:
        typer.echo(json.dumps([s.model_dump(mode="json") for s in statuses], indent=2))
        return

    table = Table(title="LocalFlow Runtime Discovery")
    table.add_column("Runtime", style="cyan")
    table.add_column("Status")
    table.add_column("Mode")
    table.add_column("Endpoint")
    table.add_column("Models")
    for rt in statuses:
        mode = "[yellow]SIMULATED[/yellow]" if rt.is_simulated else "real"
        table.add_row(
            rt.display_name,
            rt.status,
            mode,
            rt.endpoint,
            str(len(rt.models)),
        )
    console.print(table)


@app.command("advise")
def cmd_advise(
    task: TaskType = typer.Option("coding", "--task"),
    context: int = typer.Option(8192, "--context"),
    latency: LatencyPreference = typer.Option("balanced", "--latency"),
    privacy: PrivacyPreference = typer.Option("strict_local", "--privacy"),
    kv_quant: KVQuantType = typer.Option("FP16", "--kv-quant"),
    profile: str | None = typer.Option(None, "--profile"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Recommend ranked open-weight models for your hardware and task constraints."""
    cfg = Settings()
    host = probe_host(cfg.data_dir)
    hw = get_profile_by_id(profile, host_profile=host) if profile else host
    resp = recommend_models(
        hardware=hw,
        req=FitRequest(
            profile_id=hw.profile_id,
            task=task,
            context_tokens=context,
            latency_preference=latency,
            privacy_preference=privacy,
            kv_quant=kv_quant,
        ),
    )
    if json_output:
        typer.echo(resp.model_dump_json(indent=2))
        return

    table = Table(title=f"Fit Advisor ({hw.label} · {task} @ {context:,} ctx)")
    table.add_column("Model", style="cyan")
    table.add_column("Quant")
    table.add_column("Fit Tier")
    table.add_column("Est. Mem")
    table.add_column("Confidence")
    table.add_column("Score")
    for rec in resp.recommendations[:6]:
        table.add_row(
            rec.model_name,
            rec.recommended_quant,
            rec.fit_tier,
            f"{rec.memory.total_estimated_gb} GiB",
            rec.confidence,
            str(rec.overall_score),
        )
    console.print(table)


@app.command("bench")
def cmd_bench(
    runtime: str = typer.Option("simulated", "--runtime"),
    model: str = typer.Option("qwen2.5-coder:7b-q4_k_m", "--model"),
    suite: str = typer.Option("coding_python_algo", "--suite"),
    profile: str | None = typer.Option(None, "--profile"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Run a reproducible benchmark suite and persist metadata to SQLite."""
    from localflow.schemas import BenchmarkRunRequest

    cfg = Settings()
    cfg.ensure_directories()
    store = LocalFlowStore(cfg.db_path)
    host = probe_host(cfg.data_dir)
    hw = get_profile_by_id(profile, host_profile=host) if profile else host
    registry = RuntimeRegistry(cfg, binaries=host.runtime_binaries)
    adapter = registry.get(runtime)
    if not adapter:
        raise typer.BadParameter(f"Unknown runtime '{runtime}'.")

    run = asyncio.run(
        run_benchmark_suite(
            adapter=adapter,
            req=BenchmarkRunRequest(
                runtime_id=runtime,
                model_id=model,
                suite_id=suite,
                hardware_profile_id=hw.profile_id,
            ),
            hardware=hw,
        )
    )
    store.save_benchmark_run(run)
    if json_output:
        typer.echo(run.model_dump_json(indent=2))
        return
    console.print(
        f"[green]Benchmark {run.run_id}[/green] mode=[bold]{run.run_mode}[/bold] "
        f"TTFT={run.avg_ttft_ms}ms TPS={run.avg_tps} tok/s Quality={run.quality_score}"
    )


@token_app.command("create")
def cmd_token_create(
    label: str = typer.Option("cli-client", "--label"),
    scope: TokenScope = typer.Option("inference", "--scope"),
) -> None:
    """Create a new gateway Bearer token (printed once)."""
    cfg = Settings()
    cfg.ensure_directories()
    store = LocalFlowStore(cfg.db_path)
    created = store.create_gateway_token(label, scope=scope)
    console.print(
        f"[green]Token created[/green] id={created.token_id} prefix={created.prefix} scope={created.scope}"
    )
    console.print(f"Plaintext token (save now, shown once): [bold]{created.plaintext_token}[/bold]")


@app.command("sweep")
def cmd_sweep(
    runtime: str = typer.Option("simulated", "--runtime"),
    model: str = typer.Option("qwen2.5-coder:7b-q4_k_m", "--model"),
    quant: str = typer.Option("Q4_K_M", "--quant"),
    suite: str = typer.Option("coding_python_algo", "--suite"),
    contexts: str = typer.Option("4096,8192,16384", "--contexts"),
    profile: str | None = typer.Option(None, "--profile"),
    markdown: bool = typer.Option(False, "--markdown"),
) -> None:
    """Run a context-scaling benchmark sweep and persist results to SQLite."""
    cfg = Settings()
    cfg.ensure_directories()
    store = LocalFlowStore(cfg.db_path)
    host = probe_host(cfg.data_dir)
    hw = get_profile_by_id(profile, host_profile=host) if profile else host
    registry = RuntimeRegistry(cfg, binaries=host.runtime_binaries)
    adapter = registry.get(runtime)
    if not adapter:
        raise typer.BadParameter(f"Unknown runtime '{runtime}'.")

    ctx_list = [int(c.strip()) for c in contexts.split(",") if c.strip()]
    runs = asyncio.run(
        run_benchmark_sweep(
            adapter=adapter,
            runtime_id=runtime,
            model_id=model,
            quant=quant,
            suite_id=suite,
            contexts=ctx_list,
            hardware=hw,
            custom_suite=store.get_custom_suite(suite),
        )
    )
    for r in runs:
        store.save_benchmark_run(r)
    if markdown:
        typer.echo(export_runs_to_markdown(runs))
        return
    table = Table(title=f"Context Sweep ({model} · {runtime})")
    table.add_column("Context")
    table.add_column("Mode")
    table.add_column("TTFT (ms)")
    table.add_column("TPS")
    table.add_column("Quality")
    for r in runs:
        table.add_row(
            f"{r.context_tokens:,}",
            r.run_mode.upper(),
            str(r.avg_ttft_ms),
            str(r.avg_tps),
            f"{round(r.quality_score * 100):.0f}%",
        )
    console.print(table)


@app.command("inspect-gguf")
def cmd_inspect_gguf(
    file_path: str = typer.Argument(..., help="Path to a local .gguf file to verify."),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Inspect a local GGUF binary header, early KV metadata, and SHA-256."""
    try:
        info = inspect_gguf_file(file_path)
    except GGUFValidationError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    if json_output:
        typer.echo(info.model_dump_json(indent=2))
        return
    meta = (
        f" arch={info.architecture or '-'} name={info.model_name or '-'}"
        f" ctx={info.context_length or '-'} quant={info.quantization or '-'}"
    )
    console.print(
        f"GGUF valid=[bold]{info.valid_gguf}[/bold] magic={info.magic} version={info.version} "
        f"tensors={info.tensor_count} kv={info.metadata_kv_count}{meta} sha256={info.sha256}"
    )


@app.command("doctor")
def cmd_doctor() -> None:
    """Run security, configuration, and environment checks."""
    cfg = Settings()
    cfg.ensure_directories()
    store = LocalFlowStore(cfg.db_path)
    console.print("[bold]LocalFlow AI Doctor[/bold]")
    console.print(f"• Loopback bind safe: {cfg.is_loopback} ({cfg.host}:{cfg.port})")
    console.print(f"• Offline mode enforced: {cfg.offline_mode}")
    console.print(f"• Cloud fallback allowed: {cfg.allow_cloud_providers}")
    console.print(f"• SQLite store path: {cfg.db_path.resolve()}")
    console.print(f"• Gateway tokens registered: {store.count_gateway_tokens()}")


@app.command("serve")
def cmd_serve(
    host: str = typer.Option("127.0.0.1", "--host"),
    port: int = typer.Option(8787, "--port"),
) -> None:
    """Start the LocalFlow AI dashboard API and OpenAI-compatible gateway."""
    cfg = Settings(host=host, port=port)
    fastapi_app = create_app(cfg)
    uvicorn.run(fastapi_app, host=cfg.host, port=cfg.port, log_level=cfg.log_level.lower())


if __name__ == "__main__":
    app()
