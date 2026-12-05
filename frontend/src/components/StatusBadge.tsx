import type { FactSource, FitTier } from "../types";

export function ProvenanceBadge({ source }: { source: FactSource }) {
  const styles: Record<FactSource, string> = {
    detected: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
    estimated: "bg-amber-500/15 text-amber-300 border-amber-500/30",
    synthetic: "bg-sky-500/15 text-sky-300 border-sky-500/30",
    unavailable: "bg-slate-700/40 text-slate-300 border-slate-600/50",
  };
  const labels: Record<FactSource, string> = {
    detected: "DETECTED FACT",
    estimated: "ESTIMATE",
    synthetic: "SYNTHETIC",
    unavailable: "UNAVAILABLE",
  };
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded border text-[11px] font-mono tracking-wide ${styles[source]}`}
    >
      {labels[source]}
    </span>
  );
}

export function ModeBadge({ isSimulated }: { isSimulated: boolean }) {
  return isSimulated ? (
    <span className="inline-flex items-center px-2 py-0.5 rounded border text-[11px] font-mono bg-amber-500/15 text-amber-300 border-amber-500/35">
      SIMULATED
    </span>
  ) : (
    <span className="inline-flex items-center px-2 py-0.5 rounded border text-[11px] font-mono bg-emerald-500/15 text-emerald-300 border-emerald-500/35">
      REAL HARDWARE
    </span>
  );
}

export function FitTierBadge({ tier }: { tier: FitTier }) {
  const map: Record<FitTier, { label: string; cls: string }> = {
    comfortable_vram: {
      label: "Comfortable VRAM",
      cls: "bg-emerald-500/15 text-emerald-300 border-emerald-500/35",
    },
    tight_vram: {
      label: "Tight VRAM",
      cls: "bg-amber-500/15 text-amber-300 border-amber-500/35",
    },
    hybrid_offload: {
      label: "Hybrid CPU+GPU",
      cls: "bg-sky-500/15 text-sky-300 border-sky-500/35",
    },
    cpu_only_slow: {
      label: "CPU / System RAM",
      cls: "bg-slate-600/30 text-slate-200 border-slate-500/40",
    },
    incompatible: {
      label: "Exceeds Capacity",
      cls: "bg-rose-500/15 text-rose-300 border-rose-500/35",
    },
  };
  const item = map[tier];
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded border text-xs font-medium ${item.cls}`}>
      {item.label}
    </span>
  );
}

export function RuntimeStatusPill({ status }: { status: "online" | "offline" | "installed_stopped" | "error" }) {
  const styles: Record<string, string> = {
    online: "bg-emerald-500/15 text-emerald-300 border-emerald-500/35",
    installed_stopped: "bg-amber-500/15 text-amber-300 border-amber-500/35",
    offline: "bg-slate-800 text-slate-400 border-slate-700",
    error: "bg-rose-500/15 text-rose-300 border-rose-500/35",
  };
  const labels: Record<string, string> = {
    online: "ONLINE",
    installed_stopped: "STOPPED",
    offline: "NOT RUNNING",
    error: "UNREACHABLE",
  };
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded border text-[11px] font-mono ${styles[status]}`}>
      {labels[status]}
    </span>
  );
}
