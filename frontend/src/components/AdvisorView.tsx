import { useState } from "react";
import { AlertCircle, ChevronDown, ChevronUp, Cpu, Play, PlusCircle, Sparkles } from "lucide-react";
import { api } from "../api";
import type {
  FitRecommendation,
  FitResponse,
  HardwareProfile,
  KVQuantType,
  LatencyPreference,
  PrivacyPreference,
  TaskType,
} from "../types";
import { FitTierBadge } from "./StatusBadge";

interface AdvisorViewProps {
  hardware: HardwareProfile;
  onJumpToBenchmark: (modelId: string, runtimeId: string, quant: string) => void;
  onQuickCreateRoute: (rec: FitRecommendation, task: TaskType, contextTokens: number) => void;
  onToast: (msg: string, tone?: "ok" | "error") => void;
}

export function AdvisorView({
  hardware,
  onJumpToBenchmark,
  onQuickCreateRoute,
  onToast,
}: AdvisorViewProps) {
  const [task, setTask] = useState<TaskType>("coding");
  const [contextTokens, setContextTokens] = useState(8192);
  const [modality, setModality] = useState<"text" | "vision" | "embeddings">("text");
  const [latency, setLatency] = useState<LatencyPreference>("balanced");
  const [privacy, setPrivacy] = useState<PrivacyPreference>("strict_local");
  const [kvQuant, setKvQuant] = useState<KVQuantType>("FP16");
  const [result, setResult] = useState<FitResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [expandedId, setExpandedId] = useState<string | null>(null);

  const runAdvisor = async () => {
    setLoading(true);
    try {
      const resp = await api.adviseFit({
        profile_id: hardware.profile_id,
        task,
        context_tokens: contextTokens,
        modality,
        latency_preference: latency,
        privacy_preference: privacy,
        kv_quant: kvQuant,
      });
      setResult(resp);
      setExpandedId(resp.recommendations[0]?.model_id ?? null);
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Failed to compute fit recommendations", "error");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-white">Hardware-Aware Fit Advisor</h1>
        <p className="text-sm text-slate-400 mt-1">
          Transparent weights + KV-cache + runtime overhead modeling for <span className="text-slate-200">{hardware.label}</span>.
          Estimates are advisory heuristics—never guarantees.
        </p>
      </div>

      {/* Controls */}
      <div className="rounded-xl border border-obsidian-700 bg-obsidian-900/90 p-5 grid grid-cols-1 md:grid-cols-6 gap-4 items-end">
        <div>
          <label className="block text-xs font-mono text-slate-400 mb-1.5">Task</label>
          <select
            value={task}
            onChange={(e) => {
              const nextTask = e.target.value as TaskType;
              setTask(nextTask);
              if (nextTask === "vision") setModality("vision");
              else if (nextTask === "embeddings") setModality("embeddings");
              else setModality("text");
            }}
            aria-label="Task"
            className="w-full px-3 py-2 rounded-lg bg-obsidian-950 border border-obsidian-700 text-sm text-white"
          >
            <option value="coding">Coding</option>
            <option value="chat">General Chat</option>
            <option value="reasoning">Reasoning</option>
            <option value="summarization">Summarization</option>
            <option value="vision">Vision / OCR</option>
            <option value="embeddings">Embeddings</option>
          </select>
        </div>

        <div>
          <label className="block text-xs font-mono text-slate-400 mb-1.5">
            Context: <span className="text-emerald-300">{contextTokens.toLocaleString()} tok</span>
          </label>
          <input
            type="range"
            min={2048}
            max={65536}
            step={2048}
            value={contextTokens}
            onChange={(e) => setContextTokens(Number(e.target.value))}
            aria-label="Context Length"
            className="w-full accent-emerald-400"
          />
        </div>

        <div>
          <label className="block text-xs font-mono text-slate-400 mb-1.5">Latency Preference</label>
          <select
            value={latency}
            onChange={(e) => setLatency(e.target.value as LatencyPreference)}
            aria-label="Latency Preference"
            className="w-full px-3 py-2 rounded-lg bg-obsidian-950 border border-obsidian-700 text-sm text-white"
          >
            <option value="fastest">Fastest TTFT / TPS</option>
            <option value="balanced">Balanced</option>
            <option value="highest_quality">Highest Quality</option>
          </select>
        </div>

        <div>
          <label className="block text-xs font-mono text-slate-400 mb-1.5">Privacy Boundary</label>
          <select
            value={privacy}
            onChange={(e) => setPrivacy(e.target.value as PrivacyPreference)}
            aria-label="Privacy Boundary"
            className="w-full px-3 py-2 rounded-lg bg-obsidian-950 border border-obsidian-700 text-sm text-white"
          >
            <option value="strict_local">Strict Local Only</option>
            <option value="lan_allowed">Local + Authenticated LAN</option>
          </select>
        </div>

        <div>
          <label className="block text-xs font-mono text-slate-400 mb-1.5">KV-Cache Precision</label>
          <select
            value={kvQuant}
            onChange={(e) => setKvQuant(e.target.value as KVQuantType)}
            aria-label="KV-Cache Precision"
            className="w-full px-3 py-2 rounded-lg bg-obsidian-950 border border-obsidian-700 text-sm font-mono text-white"
          >
            <option value="FP16">FP16 (Default)</option>
            <option value="Q8_0">Q8_0 (-50% KV)</option>
            <option value="Q4_0">Q4_0 (-75% KV)</option>
          </select>
        </div>

        <button
          onClick={runAdvisor}
          disabled={loading}
          className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold text-sm transition disabled:opacity-50"
        >
          <Sparkles className="w-4 h-4" />
          {loading ? "Evaluating..." : "Compute Fit"}
        </button>
      </div>

      {/* Results */}
      {!result ? (
        <div className="rounded-xl border border-dashed border-obsidian-700 p-8 text-center space-y-3">
          <Cpu className="w-8 h-8 text-emerald-400 mx-auto" />
          <div className="text-sm text-slate-300">
            Select your task and context window above, then click <span className="text-emerald-300 font-medium">Compute Fit</span> to rank models with transparent memory breakdowns.
          </div>
        </div>
      ) : (
        <div className="space-y-4">
          <div className="rounded-lg border border-obsidian-700 bg-obsidian-900/60 px-4 py-3 text-xs text-slate-300 space-y-1">
            {result.methodology_notes.map((n) => (
              <div key={n}>• {n}</div>
            ))}
          </div>

          <div className="space-y-3">
            {result.recommendations.map((rec, index) => {
              const expanded = expandedId === rec.model_id;
              const ceiling = Math.max(
                rec.memory.available_accelerator_gb || rec.memory.available_ram_gb,
                rec.memory.total_estimated_gb,
                1
              );
              const wPct = Math.min(100, (rec.memory.weights_gb / ceiling) * 100);
              const kvPct = Math.min(100 - wPct, (rec.memory.kv_cache_gb / ceiling) * 100);
              const ohPct = Math.min(100 - wPct - kvPct, (rec.memory.runtime_overhead_gb / ceiling) * 100);

              return (
                <div
                  key={rec.model_id}
                  className="rounded-xl border border-obsidian-700 bg-obsidian-900/90 p-5 space-y-4"
                >
                  <div className="flex flex-wrap items-start justify-between gap-4">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-xs font-mono text-slate-500">#{index + 1}</span>
                        <h3 className="text-lg font-semibold text-white">{rec.model_name}</h3>
                        <FitTierBadge tier={rec.fit_tier} />
                        <span className="px-2 py-0.5 rounded bg-obsidian-800 border border-obsidian-700 text-[11px] font-mono text-slate-300">
                          {rec.recommended_quant} via {rec.recommended_runtime}
                        </span>
                      </div>
                      <p className="text-xs text-slate-400 mt-1">{rec.rationale}</p>
                    </div>

                    <div className="text-right font-mono tabular-nums">
                      <div className="text-xl font-bold text-emerald-300">{rec.overall_score}/100</div>
                      <div className="text-[11px] text-slate-400">
                        {rec.confidence} · {rec.estimated_tps_range}
                      </div>
                    </div>
                  </div>

                  {/* Stacked Memory Bar */}
                  <div className="space-y-1.5">
                    <div className="flex justify-between text-xs font-mono tabular-nums">
                      <span className="text-slate-400">
                        Weights {rec.memory.weights_gb}G + KV {rec.memory.kv_cache_gb}G + Overhead{" "}
                        {rec.memory.runtime_overhead_gb}G ={" "}
                        <strong className="text-white">{rec.memory.total_estimated_gb} GiB</strong>
                      </span>
                      <span className="text-slate-400">
                        {rec.memory.available_accelerator_gb > 0
                          ? `Accel VRAM ${rec.memory.available_accelerator_gb} GiB`
                          : `Free RAM ${rec.memory.available_ram_gb} GiB`}
                      </span>
                    </div>
                    <div className="h-2.5 w-full rounded-full bg-obsidian-800 overflow-hidden flex">
                      <div className="bg-emerald-400 h-full" style={{ width: `${wPct}%` }} title="Model weights" />
                      <div className="bg-sky-400 h-full" style={{ width: `${kvPct}%` }} title="KV Cache" />
                      <div className="bg-amber-400 h-full" style={{ width: `${ohPct}%` }} title="Runtime overhead" />
                    </div>
                  </div>

                  {rec.uncertainty_warnings.length > 0 && (
                    <div className="rounded-lg border border-amber-500/25 bg-amber-500/10 p-3 flex items-start gap-2 text-xs text-amber-200">
                      <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-amber-400" />
                      <div className="space-y-0.5">
                        {rec.uncertainty_warnings.map((w) => (
                          <div key={w}>{w}</div>
                        ))}
                      </div>
                    </div>
                  )}

                  <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                    <button
                      onClick={() => setExpandedId(expanded ? null : rec.model_id)}
                      className="text-xs text-slate-400 hover:text-white inline-flex items-center gap-1"
                    >
                      {expanded ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                      {expanded ? "Hide calculation assumptions" : "Show calculation assumptions"}
                    </button>

                    <div className="flex flex-wrap gap-2">
                      <button
                        onClick={() => onQuickCreateRoute(rec, task, contextTokens)}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-obsidian-800 hover:bg-obsidian-700 border border-obsidian-700 text-xs text-slate-200"
                      >
                        <PlusCircle className="w-3.5 h-3.5 text-sky-400" />
                        Create Route Rule
                      </button>
                      <button
                        onClick={() =>
                          onJumpToBenchmark(rec.model_id, "simulated", rec.recommended_quant)
                        }
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/40 text-xs text-emerald-300 font-medium"
                      >
                        <Play className="w-3.5 h-3.5" />
                        Benchmark in Lab
                      </button>
                    </div>
                  </div>

                  {expanded && (
                    <ul className="rounded-lg border border-obsidian-700 bg-obsidian-950/70 p-3 text-xs text-slate-300 space-y-1 font-mono">
                      {rec.assumptions.map((a) => (
                        <li key={a}>• {a}</li>
                      ))}
                      <li>• License: {rec.license_id}</li>
                    </ul>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
