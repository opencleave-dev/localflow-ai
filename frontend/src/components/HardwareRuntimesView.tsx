import { Download, RefreshCw, Terminal } from "lucide-react";
import type { HardwareProfile, RuntimeStatus } from "../types";
import { ModeBadge, ProvenanceBadge, RuntimeStatusPill } from "./StatusBadge";

interface HardwareRuntimesViewProps {
  hardware: HardwareProfile;
  runtimes: RuntimeStatus[];
  onRefresh: () => void;
}

export function HardwareRuntimesView({ hardware, runtimes, onRefresh }: HardwareRuntimesViewProps) {
  const exportHardwareJson = () => {
    const blob = new Blob([JSON.stringify(hardware, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `localflow-hardware-${hardware.profile_id}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">Hardware Probe &amp; Runtime Discovery</h1>
          <p className="text-sm text-slate-400 mt-1">
            Detected host capabilities are explicitly distinguished from heuristics and synthetic profiles.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={exportHardwareJson}
            className="inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-obsidian-800 hover:bg-obsidian-700 border border-obsidian-700 text-xs font-medium text-slate-200"
          >
            <Download className="w-3.5 h-3.5" />
            Export Hardware JSON
          </button>
          <button
            onClick={onRefresh}
            className="inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/40 text-xs font-medium text-emerald-300"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Re-run Probe
          </button>
        </div>
      </div>

      {/* Host Specs */}
      <div className="rounded-xl border border-obsidian-700 bg-obsidian-900/90 p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-white">{hardware.label}</h2>
            <p className="text-xs text-slate-400 mt-0.5">{hardware.vram_accuracy_note}</p>
          </div>
          <ProvenanceBadge source={hardware.is_synthetic ? "synthetic" : "detected"} />
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div className="rounded-lg border border-obsidian-700/80 bg-obsidian-950/60 p-3.5 space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-mono text-slate-400">CPU</span>
              <ProvenanceBadge source={hardware.cpu.source} />
            </div>
            <div className="text-sm font-medium text-white">{hardware.cpu.model}</div>
            <div className="text-xs font-mono text-slate-400">
              {hardware.cpu.physical_cores ?? "?"} physical / {hardware.cpu.logical_cores} logical · {hardware.cpu.architecture}
            </div>
          </div>

          <div className="rounded-lg border border-obsidian-700/80 bg-obsidian-950/60 p-3.5 space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-mono text-slate-400">MEMORY</span>
              <ProvenanceBadge source={hardware.memory.source} />
            </div>
            <div className="text-sm font-medium text-white font-mono tabular-nums">
              {hardware.memory.available_ram_gb} GiB free / {hardware.memory.total_ram_gb} GiB total
            </div>
            <div className="text-xs text-slate-400">
              {hardware.memory.unified_memory ? "Unified CPU/GPU memory pool" : "System DRAM"}
            </div>
          </div>

          <div className="rounded-lg border border-obsidian-700/80 bg-obsidian-950/60 p-3.5 space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-mono text-slate-400">STORAGE</span>
              <ProvenanceBadge source={hardware.disk.source} />
            </div>
            <div className="text-sm font-medium text-white font-mono tabular-nums">
              {hardware.disk.free_gb} GiB free / {hardware.disk.total_gb} GiB total
            </div>
            <div className="text-xs font-mono text-slate-400 truncate" title={hardware.disk.path}>
              {hardware.disk.path}
            </div>
          </div>
        </div>

        {/* GPU Table */}
        <div className="space-y-2">
          <h3 className="text-xs font-mono uppercase tracking-wider text-slate-400">GPU &amp; Accelerator Devices</h3>
          {hardware.gpus.length === 0 ? (
            <div className="rounded-lg border border-obsidian-700 bg-obsidian-950/60 p-3 text-sm text-slate-400">
              No discrete or integrated GPU adapters reported. CPU execution path active.
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {hardware.gpus.map((gpu) => (
                <div key={gpu.index} className="rounded-lg border border-obsidian-700 bg-obsidian-950/60 p-3.5 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-medium text-white">
                      GPU {gpu.index}: {gpu.name}
                    </span>
                    <ProvenanceBadge source={gpu.vram_source} />
                  </div>
                  <div className="text-xs font-mono text-slate-300 tabular-nums">
                    Type: {gpu.device_type} · VRAM:{" "}
                    {gpu.vram_total_mb ? `${(gpu.vram_total_mb / 1024).toFixed(1)} GiB (${gpu.vram_total_mb} MB)` : "Unavailable / Shared"}
                    {gpu.driver_version ? ` · Driver ${gpu.driver_version}` : ""}
                  </div>
                  {gpu.notes.map((n) => (
                    <p key={n} className="text-xs text-slate-400">
                      {n}
                    </p>
                  ))}
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Detected Runtime Binaries */}
        <div className="space-y-2">
          <h3 className="text-xs font-mono uppercase tracking-wider text-slate-400">
            Detected Host Runtime Binaries
          </h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5 text-xs font-mono">
            {Object.entries(hardware.runtime_binaries).map(([bin, binPath]) => (
              <div
                key={bin}
                className="rounded-lg border border-obsidian-700 bg-obsidian-950/70 px-3 py-2 space-y-0.5"
              >
                <div className="flex items-center justify-between">
                  <span className="text-slate-300">{bin}</span>
                  <span className={binPath ? "text-emerald-300" : "text-slate-500"}>
                    {binPath ? "FOUND" : "MISSING"}
                  </span>
                </div>
                <div className="text-[11px] text-slate-400 truncate" title={binPath ?? "Not found on PATH"}>
                  {binPath ?? "Not found on PATH"}
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Companion CLI snippet */}
        <div className="rounded-lg border border-obsidian-700 bg-obsidian-950 p-3 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-xs font-mono text-slate-300 overflow-x-auto">
            <Terminal className="w-4 h-4 text-emerald-400 shrink-0" />
            <span>uv run localflow probe --json</span>
          </div>
          <span className="text-[11px] text-slate-400 shrink-0">Companion CLI verification</span>
        </div>
      </div>

      {/* Runtime Adapters */}
      <div className="rounded-xl border border-obsidian-700 bg-obsidian-900/90 p-5 space-y-4">
        <div>
          <h2 className="text-base font-semibold text-white">Runtime Adapters (Non-Invasive Discovery)</h2>
          <p className="text-xs text-slate-400 mt-0.5">
            LocalFlow probes configured loopback endpoints without modifying or launching background daemons automatically.
          </p>
        </div>

        <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
          {runtimes.map((rt) => (
            <div key={rt.runtime_id} className="rounded-xl border border-obsidian-700 bg-obsidian-950/70 p-4 space-y-3">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-base font-semibold text-white">{rt.display_name}</span>
                    <ModeBadge isSimulated={rt.is_simulated} />
                  </div>
                  <div className="text-xs font-mono text-slate-400 mt-0.5">
                    {rt.endpoint} {rt.version ? `· v${rt.version}` : ""}
                  </div>
                </div>
                <RuntimeStatusPill status={rt.status} />
              </div>

              <div className="flex flex-wrap gap-1.5 text-[11px] font-mono">
                {Object.entries(rt.capabilities).map(([cap, enabled]) => (
                  <span
                    key={cap}
                    className={`px-2 py-0.5 rounded border ${
                      enabled
                        ? "bg-emerald-500/10 text-emerald-300 border-emerald-500/25"
                        : "bg-obsidian-900 text-slate-500 border-obsidian-700 line-through"
                    }`}
                  >
                    {cap}
                  </span>
                ))}
              </div>

              <div className="text-xs text-slate-400">
                Supported quantizations:{" "}
                <span className="font-mono text-slate-300">{rt.supported_quantizations.join(", ")}</span>
              </div>

              {rt.models.length > 0 && (
                <div className="rounded-lg border border-obsidian-700/70 bg-obsidian-900/60 p-2.5 space-y-1">
                  <div className="text-[11px] font-mono uppercase text-slate-400">
                    Discovered Models ({rt.models.length})
                  </div>
                  {rt.models.map((m) => (
                    <div key={m.id} className="flex items-center justify-between text-xs font-mono">
                      <span className="text-slate-200 truncate">{m.id}</span>
                      <span className="text-slate-400 shrink-0">
                        {m.loaded ? "LOADED" : "on-disk"} {m.quantization ? `· ${m.quantization}` : ""}
                      </span>
                    </div>
                  ))}
                </div>
              )}

              {rt.notes.map((note) => (
                <p key={note} className="text-xs text-slate-400">
                  {note}
                </p>
              ))}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
