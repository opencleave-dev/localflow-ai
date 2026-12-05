import { Activity, AlertTriangle, ArrowRight, Cpu, HardDrive, Network, RefreshCw, ShieldCheck } from "lucide-react";
import type {
  BenchmarkRun,
  GatewayConfigPublic,
  GatewayStats,
  HardwareProfile,
  RuntimeStatus,
  TelemetryHistoryPoint,
  TelemetrySnapshot,
} from "../types";
import { ModeBadge, ProvenanceBadge, RuntimeStatusPill } from "./StatusBadge";

interface OverviewViewProps {
  hardware: HardwareProfile;
  runtimes: RuntimeStatus[];
  telemetry: TelemetrySnapshot | null;
  telemetryHistory: TelemetryHistoryPoint[];
  benchmarks: BenchmarkRun[];
  gatewayConfig: GatewayConfigPublic | null;
  gatewayStats: GatewayStats | null;
  onRefresh: () => void;
  onNavigate: (tab: string) => void;
}

function buildSparklinePoints(values: number[], width: number, height: number, maxVal = 100): string {
  if (values.length === 0) return "";
  if (values.length === 1) {
    const y = Math.round(height - (Math.min(maxVal, values[0]) / maxVal) * (height - 4) - 2);
    return `0,${y} ${width},${y}`;
  }
  return values
    .map((val, idx) => {
      const x = Math.round((idx / (values.length - 1)) * width);
      const y = Math.round(height - (Math.min(maxVal, Math.max(0, val)) / maxVal) * (height - 4) - 2);
      return `${x},${y}`;
    })
    .join(" ");
}

export function OverviewView({
  hardware,
  runtimes,
  telemetry,
  telemetryHistory,
  benchmarks,
  gatewayConfig,
  gatewayStats,
  onRefresh,
  onNavigate,
}: OverviewViewProps) {
  const onlineRuntimes = runtimes.filter((r) => r.status === "online");
  const realOnline = onlineRuntimes.filter((r) => !r.is_simulated);
  const ramPct =
    telemetry?.ram_used_gb.value && telemetry?.ram_total_gb.value
      ? Math.min(100, Math.round((telemetry.ram_used_gb.value / telemetry.ram_total_gb.value) * 100))
      : 0;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">Local Operations Cockpit</h1>
          <p className="text-sm text-slate-400 mt-1">
            Reproducible hardware fit, runtime telemetry, and private local model routing.
          </p>
        </div>
        <button
          onClick={onRefresh}
          className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg bg-obsidian-800 hover:bg-obsidian-700 border border-obsidian-700 text-sm text-slate-200 transition"
        >
          <RefreshCw className="w-4 h-4 text-emerald-400" />
          Re-probe Host &amp; Runtimes
        </button>
      </div>

      {hardware.warnings.length > 0 && (
        <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-4 flex items-start gap-3">
          <AlertTriangle className="w-5 h-5 text-amber-400 shrink-0 mt-0.5" />
          <div className="text-sm text-amber-100 space-y-1">
            <div className="font-medium text-amber-200">Hardware Probe Advisory</div>
            {hardware.warnings.map((w) => (
              <p key={w} className="text-amber-100/90">
                {w}
              </p>
            ))}
          </div>
        </div>
      )}

      {/* Top KPI Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
        <div className="rounded-xl border border-obsidian-700 bg-obsidian-900/90 p-4 space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-mono uppercase tracking-wider text-slate-400">Compute Target</span>
            <ProvenanceBadge source={hardware.is_synthetic ? "synthetic" : hardware.cpu.source} />
          </div>
          <div>
            <div className="text-lg font-semibold text-white truncate" title={hardware.cpu.model}>
              {hardware.cpu.model}
            </div>
            <div className="text-xs text-slate-400 mt-1 font-mono tabular-nums">
              {hardware.cpu.logical_cores} threads · {hardware.memory.total_ram_gb} GiB RAM ·{" "}
              {hardware.total_vram_gb > 0 ? `${hardware.total_vram_gb} GiB VRAM` : "Shared/CPU"}
            </div>
          </div>
          <button
            onClick={() => onNavigate("hardware")}
            className="text-xs text-emerald-400 hover:text-emerald-300 inline-flex items-center gap-1"
          >
            Inspect probe provenance <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>

        <div className="rounded-xl border border-obsidian-700 bg-obsidian-900/90 p-4 space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-mono uppercase tracking-wider text-slate-400">Live Telemetry</span>
            <Activity className="w-4 h-4 text-sky-400" />
          </div>
          <div className="space-y-2">
            <div className="flex justify-between text-xs font-mono tabular-nums">
              <span className="text-slate-400">Host RAM</span>
              <span className="text-slate-200">
                {telemetry?.ram_used_gb.value ?? "-"} / {telemetry?.ram_total_gb.value ?? "-"} GiB ({ramPct}%)
              </span>
            </div>
            <div className="h-1.5 w-full bg-obsidian-800 rounded-full overflow-hidden">
              <div className="h-full bg-sky-400 transition-all" style={{ width: `${ramPct}%` }} />
            </div>
            <div className="flex justify-between text-xs font-mono tabular-nums pt-1">
              <span className="text-slate-400">GPU Util / VRAM</span>
              <span className={telemetry?.gpu_utilization_pct.supported ? "text-emerald-300" : "text-slate-500"}>
                {telemetry?.gpu_utilization_pct.supported
                  ? `${telemetry.gpu_utilization_pct.value}% · ${telemetry.vram_used_mb.value} MB`
                  : "Unsupported on host"}
              </span>
            </div>
            {telemetryHistory.length > 0 && (
              <div className="pt-1 grid grid-cols-2 gap-2">
                <div>
                  <div className="flex justify-between text-[10px] font-mono text-slate-400 mb-0.5">
                    <span>CPU% ({telemetry?.cpu_percent.value ?? 0}%)</span>
                    <span>{telemetryHistory.length}s</span>
                  </div>
                  <svg
                    viewBox="0 0 90 26"
                    aria-label="CPU Telemetry Sparkline"
                    className="w-full h-6 rounded bg-obsidian-950/70 border border-obsidian-800"
                  >
                    <polyline
                      fill="none"
                      stroke="#38BDF8"
                      strokeWidth="1.6"
                      points={buildSparklinePoints(
                        telemetryHistory.map((p) => p.cpu_percent),
                        90,
                        26,
                        100
                      )}
                    />
                  </svg>
                </div>
                <div>
                  <div className="flex justify-between text-[10px] font-mono text-slate-400 mb-0.5">
                    <span>RAM% ({ramPct}%)</span>
                    <span>trend</span>
                  </div>
                  <svg
                    viewBox="0 0 90 26"
                    aria-label="RAM Telemetry Sparkline"
                    className="w-full h-6 rounded bg-obsidian-950/70 border border-obsidian-800"
                  >
                    <polyline
                      fill="none"
                      stroke="#10B981"
                      strokeWidth="1.6"
                      points={buildSparklinePoints(
                        telemetryHistory.map((p) =>
                          p.ram_total_gb > 0 ? Math.min(100, (p.ram_used_gb / p.ram_total_gb) * 100) : 0
                        ),
                        90,
                        26,
                        100
                      )}
                    />
                  </svg>
                </div>
              </div>
            )}
          </div>
        </div>

        <div className="rounded-xl border border-obsidian-700 bg-obsidian-900/90 p-4 space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-mono uppercase tracking-wider text-slate-400">Inference Runtimes</span>
            <Cpu className="w-4 h-4 text-emerald-400" />
          </div>
          <div>
            <div className="text-2xl font-semibold text-white font-mono tabular-nums">
              {realOnline.length} <span className="text-sm font-normal text-slate-400">local real</span>{" "}
              <span className="text-sm font-normal text-amber-300">
                + {onlineRuntimes.length - realOnline.length} sim
              </span>
            </div>
            <p className="text-xs text-slate-400 mt-1">
              {realOnline.length > 0
                ? `Active: ${realOnline.map((r) => r.display_name).join(", ")}`
                : "No local daemon running; Simulated Lab Runtime ready."}
            </p>
          </div>
          <button
            onClick={() => onNavigate("advisor")}
            className="text-xs text-emerald-400 hover:text-emerald-300 inline-flex items-center gap-1"
          >
            Open Fit Advisor <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>

        <div className="rounded-xl border border-obsidian-700 bg-obsidian-900/90 p-4 space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-mono uppercase tracking-wider text-slate-400">Gateway &amp; Privacy</span>
            <ShieldCheck className="w-4 h-4 text-emerald-400" />
          </div>
          <div>
            <div className="text-sm font-mono text-white truncate">
              {gatewayConfig?.openai_base_url ?? "http://127.0.0.1:8787/v1"}
            </div>
            <div className="flex flex-wrap gap-1.5 mt-2">
              <span className="px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-300 text-[11px] font-mono">
                {gatewayConfig?.is_loopback ? "LOCALHOST ONLY" : "LAN + AUTH"}
              </span>
              <span className="px-2 py-0.5 rounded bg-obsidian-800 text-slate-300 text-[11px] font-mono">
                {gatewayConfig?.offline_mode ? "OFFLINE ENFORCED" : "REGISTRY ONLINE"}
              </span>
              {gatewayStats && (
                <span className="px-2 py-0.5 rounded bg-sky-500/15 text-sky-300 text-[11px] font-mono tabular-nums">
                  {gatewayStats.total_requests} req · p50 {gatewayStats.p50_latency_ms}ms
                </span>
              )}
            </div>
          </div>
          <button
            onClick={() => onNavigate("gateway")}
            className="text-xs text-emerald-400 hover:text-emerald-300 inline-flex items-center gap-1"
          >
            Test OpenAI Gateway <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* Main Split: Runtimes & Recent Benchmarks */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="rounded-xl border border-obsidian-700 bg-obsidian-900/90 p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-white flex items-center gap-2">
              <HardDrive className="w-4 h-4 text-emerald-400" />
              Discovered Runtime Adapters
            </h2>
            <button onClick={() => onNavigate("hardware")} className="text-xs text-slate-400 hover:text-white">
              Inspect all
            </button>
          </div>
          <div className="space-y-2.5">
            {runtimes.map((rt) => (
              <div
                key={rt.runtime_id}
                className="flex items-center justify-between gap-3 rounded-lg border border-obsidian-700/80 bg-obsidian-950/60 px-3.5 py-2.5"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-medium text-white truncate">{rt.display_name}</span>
                    <ModeBadge isSimulated={rt.is_simulated} />
                  </div>
                  <div className="text-xs font-mono text-slate-400 truncate mt-0.5">
                    {rt.endpoint} · {rt.models.length} model(s)
                  </div>
                </div>
                <RuntimeStatusPill status={rt.status} />
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-xl border border-obsidian-700 bg-obsidian-900/90 p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-white flex items-center gap-2">
              <Network className="w-4 h-4 text-sky-400" />
              Recent Benchmark Runs
            </h2>
            <button onClick={() => onNavigate("benchmarks")} className="text-xs text-slate-400 hover:text-white">
              Open Benchmark Lab
            </button>
          </div>
          {benchmarks.length === 0 ? (
            <div className="rounded-lg border border-dashed border-obsidian-700 p-6 text-center space-y-3">
              <p className="text-sm text-slate-400">
                No benchmark measurements saved yet. Run a reproducible suite on a local runtime or Simulated Lab mode.
              </p>
              <button
                onClick={() => onNavigate("benchmarks")}
                className="px-3.5 py-1.5 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/40 text-emerald-300 text-xs font-medium"
              >
                Launch First Benchmark
              </button>
            </div>
          ) : (
            <div className="space-y-2.5">
              {benchmarks.slice(0, 5).map((run) => (
                <div
                  key={run.run_id}
                  className="flex items-center justify-between gap-3 rounded-lg border border-obsidian-700/80 bg-obsidian-950/60 px-3.5 py-2.5"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-medium text-white truncate">{run.model_id}</span>
                      <ModeBadge isSimulated={run.run_mode === "simulated"} />
                    </div>
                    <div className="text-xs text-slate-400 mt-0.5">
                      {run.runtime_id} · {run.suite_id}
                    </div>
                  </div>
                  <div className="text-right font-mono tabular-nums shrink-0">
                    <div className="text-sm text-emerald-300 font-medium">{run.avg_tps} tok/s</div>
                    <div className="text-[11px] text-slate-400">
                      TTFT {run.avg_ttft_ms}ms · Q {Math.round(run.quality_score * 100)}%
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Quick Acceptance Journey Guide */}
      <div className="rounded-xl border border-obsidian-700 bg-obsidian-900/80 p-5">
        <div className="flex flex-wrap items-center justify-between gap-4 mb-3">
          <div>
            <h2 className="text-sm font-semibold text-white uppercase tracking-wider font-mono">
              Recommended End-to-End Workflow
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Verify hardware facts → evaluate fit → measure reproducible benchmarks → route &amp; call the local API.
            </p>
          </div>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
          {[
            { step: "1. Verify Hardware", tab: "hardware", desc: "Inspect detected RAM/GPU vs synthetic profiles" },
            { step: "2. Run Fit Advisor", tab: "advisor", desc: "Estimate weights + KV cache for your task" },
            { step: "3. Benchmark & Compare", tab: "benchmarks", desc: "Measure TTFT, TPS & quality side-by-side" },
            { step: "4. Configure Gateway", tab: "gateway", desc: "Explain routes & call localhost OpenAI API" },
          ].map((item) => (
            <button
              key={item.tab}
              onClick={() => onNavigate(item.tab)}
              className="text-left rounded-lg border border-obsidian-700 hover:border-emerald-500/40 bg-obsidian-950/60 p-3 transition"
            >
              <div className="font-semibold text-emerald-300">{item.step}</div>
              <div className="text-slate-400 mt-1">{item.desc}</div>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
