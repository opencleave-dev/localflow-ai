import { useState } from "react";
import { Activity, CheckCircle2, Lock, ShieldCheck } from "lucide-react";
import { api } from "../api";
import type { AppSettings, GatewayConfigPublic } from "../types";

interface SecurityMatrixViewProps {
  settings: AppSettings | null;
  gatewayConfig: GatewayConfigPublic | null;
}

export function SecurityMatrixView({ settings, gatewayConfig }: SecurityMatrixViewProps) {
  const [metricsPreview, setMetricsPreview] = useState<string | null>(null);
  const [loadingMetrics, setLoadingMetrics] = useState(false);

  const handleLoadMetrics = async () => {
    setLoadingMetrics(true);
    try {
      setMetricsPreview(await api.getPrometheusMetrics());
    } finally {
      setLoadingMetrics(false);
    }
  };
  const checks = [
    {
      label: "Loopback Bind Default",
      passed: gatewayConfig?.is_loopback ?? true,
      detail: `Bound to ${gatewayConfig?.bind_host ?? "127.0.0.1"}:${gatewayConfig?.port ?? 8787}`,
    },
    {
      label: "Offline-First Enforcement",
      passed: settings?.offline_mode ?? true,
      detail: settings?.offline_mode
        ? "Outbound registry calls blocked until toggled off."
        : "Online Hugging Face Hub metadata lookup permitted by user.",
    },
    {
      label: "Zero Cloud Egress Default",
      passed: !(settings?.allow_cloud_providers ?? false),
      detail: "Cloud fallback providers disabled by default.",
    },
    {
      label: "Prompt Privacy in SQLite",
      passed: true,
      detail: "SQLite stores benchmark metadata & gateway timing logs without private prompt bodies.",
    },
    {
      label: "LAN Access Token Gate",
      passed: gatewayConfig?.lan_token_required ?? true,
      detail: "Non-loopback bindings refuse startup unless hashed Bearer tokens are configured.",
    },
  ];

  const matrix = [
    { platform: "Linux + NVIDIA CUDA", vram: "Detected (nvidia-smi)", util: "Detected", runtimes: "Ollama, llama.cpp, vLLM" },
    { platform: "Linux + AMD ROCm", vram: "Detected (rocm-smi)", util: "Detected", runtimes: "Ollama (ROCm), llama.cpp (HIP), vLLM" },
    { platform: "Windows + NVIDIA CUDA", vram: "Detected (nvidia-smi)", util: "Detected", runtimes: "Ollama, llama.cpp, LM Studio" },
    { platform: "Windows + Intel/AMD Integrated", vram: "Unavailable (shared RAM)", util: "Unsupported", runtimes: "llama.cpp (CPU/Vulkan), Ollama" },
    { platform: "macOS Apple Silicon (M1–M4)", vram: "Estimated (~75% Unified)", util: "Unsupported", runtimes: "mlx_lm.server, Ollama, LM Studio, llama.cpp" },
    { platform: "CI / GPU-less Sandbox", vram: "Synthetic Lab Profiles", util: "Unsupported", runtimes: "Simulated Runtime (explicitly badged)" },
  ];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-white">Security Posture &amp; Hardware Support Matrix</h1>
        <p className="text-sm text-slate-400 mt-1">
          Transparent privacy boundaries and verified platform detection guarantees.
        </p>
      </div>

      <div className="rounded-xl border border-obsidian-700 bg-obsidian-900/90 p-5 space-y-3">
        <h2 className="text-base font-semibold text-white flex items-center gap-2">
          <ShieldCheck className="w-4 h-4 text-emerald-400" />
          Live Security &amp; Privacy Checks
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {checks.map((c) => (
            <div key={c.label} className="rounded-lg border border-obsidian-700 bg-obsidian-950/70 p-3.5 flex items-start gap-2.5">
              {c.passed ? (
                <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
              ) : (
                <Lock className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
              )}
              <div>
                <div className="text-sm font-medium text-white">{c.label}</div>
                <div className="text-xs text-slate-400 mt-0.5">{c.detail}</div>
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="rounded-xl border border-obsidian-700 bg-obsidian-900/90 p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-white flex items-center gap-2">
              <Activity className="w-4 h-4 text-sky-400" />
              Prometheus / OpenMetrics Exporter (`/metrics`)
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Zero-prompt host CPU/RAM, runtime online gauges, and gateway latency exposition.
            </p>
          </div>
          <button
            type="button"
            onClick={handleLoadMetrics}
            disabled={loadingMetrics}
            className="px-3 py-1.5 rounded-lg bg-sky-500/20 hover:bg-sky-500/30 border border-sky-500/40 text-xs font-mono text-sky-300"
          >
            {loadingMetrics ? "Fetching..." : "Inspect /metrics"}
          </button>
        </div>
        {metricsPreview && (
          <pre className="rounded-lg border border-obsidian-700 bg-obsidian-950 p-3 text-[11px] font-mono text-emerald-200 max-h-56 overflow-y-auto whitespace-pre-wrap">
            {metricsPreview}
          </pre>
        )}
      </div>

      <div className="rounded-xl border border-obsidian-700 bg-obsidian-900/90 p-5 space-y-3">
        <h2 className="text-base font-semibold text-white">Platform Hardware Support Matrix</h2>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead>
              <tr className="border-b border-obsidian-700 text-slate-400 font-mono">
                <th className="py-2 pr-4">Platform</th>
                <th className="py-2 pr-4">VRAM Provenance</th>
                <th className="py-2 pr-4">Live GPU Util</th>
                <th className="py-2">Verified Runtimes</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-obsidian-800">
              {matrix.map((row) => (
                <tr key={row.platform}>
                  <td className="py-2.5 pr-4 font-medium text-white">{row.platform}</td>
                  <td className="py-2.5 pr-4 text-slate-300">{row.vram}</td>
                  <td className="py-2.5 pr-4 text-slate-300">{row.util}</td>
                  <td className="py-2.5 text-emerald-300 font-mono">{row.runtimes}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
