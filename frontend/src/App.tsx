import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  Box,
  Cpu,
  Gauge,
  GitBranch,
  HardDrive,
  Lock,
  Shield,
  Sparkles,
  Wifi,
  WifiOff,
} from "lucide-react";
import { api } from "./api";
import { AdvisorView } from "./components/AdvisorView";
import { BenchmarkLabView } from "./components/BenchmarkLabView";
import { CatalogDownloadsView } from "./components/CatalogDownloadsView";
import { GatewayRoutingView } from "./components/GatewayRoutingView";
import { HardwareRuntimesView } from "./components/HardwareRuntimesView";
import { OverviewView } from "./components/OverviewView";
import { SecurityMatrixView } from "./components/SecurityMatrixView";
import type {
  AppSettings,
  BenchmarkRun,
  BenchmarkSuiteInfo,
  CustomRuntimeConfig,
  DownloadJob,
  FitRecommendation,
  GatewayConfigPublic,
  GatewayLogEntry,
  GatewayStats,
  GatewayTokenPublic,
  HardwareProfile,
  LocalArtifactInfo,
  ModelCatalogEntry,
  RoutingRule,
  RuntimeStatus,
  TaskType,
  TelemetryHistoryPoint,
  TelemetrySnapshot,
} from "./types";

type NavKey = "overview" | "hardware" | "catalog" | "advisor" | "benchmarks" | "gateway" | "security";

const NAV_ITEMS: Array<{ key: NavKey; label: string; shortcut: string; icon: typeof Activity }> = [
  { key: "overview", label: "Overview", shortcut: "1", icon: Activity },
  { key: "hardware", label: "Hardware & Runtimes", shortcut: "2", icon: HardDrive },
  { key: "catalog", label: "Catalog & Downloads", shortcut: "3", icon: Box },
  { key: "advisor", label: "Fit Advisor", shortcut: "4", icon: Sparkles },
  { key: "benchmarks", label: "Benchmark Lab", shortcut: "5", icon: Gauge },
  { key: "gateway", label: "Gateway & Routing", shortcut: "6", icon: GitBranch },
  { key: "security", label: "Security & Matrix", shortcut: "7", icon: Shield },
];

export function App() {
  const [activeTab, setActiveTab] = useState<NavKey>("overview");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<{ msg: string; tone: "ok" | "error" } | null>(null);

  const [settings, setSettings] = useState<AppSettings | null>(null);
  const [profiles, setProfiles] = useState<HardwareProfile[]>([]);
  const [hardware, setHardware] = useState<HardwareProfile | null>(null);
  const [runtimes, setRuntimes] = useState<RuntimeStatus[]>([]);
  const [catalog, setCatalog] = useState<ModelCatalogEntry[]>([]);
  const [localArtifacts, setLocalArtifacts] = useState<LocalArtifactInfo[]>([]);
  const [downloads, setDownloads] = useState<DownloadJob[]>([]);
  const [suites, setSuites] = useState<BenchmarkSuiteInfo[]>([]);
  const [benchmarks, setBenchmarks] = useState<BenchmarkRun[]>([]);
  const [telemetry, setTelemetry] = useState<TelemetrySnapshot | null>(null);
  const [telemetryHistory, setTelemetryHistory] = useState<TelemetryHistoryPoint[]>([]);
  const [customRuntimes, setCustomRuntimes] = useState<CustomRuntimeConfig[]>([]);
  const [gatewayStats, setGatewayStats] = useState<GatewayStats | null>(null);
  const [appVersion, setAppVersion] = useState("0.3.0");
  const [rules, setRules] = useState<RoutingRule[]>([]);
  const [tokens, setTokens] = useState<GatewayTokenPublic[]>([]);
  const [logs, setLogs] = useState<GatewayLogEntry[]>([]);
  const [gatewayConfig, setGatewayConfig] = useState<GatewayConfigPublic | null>(null);
  const [benchmarkPreset, setBenchmarkPreset] = useState<{
    modelId: string;
    runtimeId: string;
    quant: string;
  } | null>(null);

  const showToast = useCallback((msg: string, tone: "ok" | "error" = "ok") => {
    setToast({ msg, tone });
    window.setTimeout(() => setToast(null), 4000);
  }, []);

  const loadAll = useCallback(async (refreshHost = false) => {
    try {
      const [
        healthInfo,
        s,
        profs,
        rts,
        customRts,
        cat,
        artifacts,
        dls,
        suiteList,
        benchRuns,
        tel,
        telHist,
        routeList,
        tokList,
        logList,
        gwCfg,
        gwStats,
      ] = await Promise.all([
        api.getHealth().catch(() => null),
        api.getSettings(),
        api.listHardwareProfiles(),
        api.listRuntimes(),
        api.listCustomRuntimes(),
        api.listCatalog(),
        api.listLocalArtifacts().catch(() => []),
        api.listDownloads(),
        api.listBenchmarkSuites(),
        api.listBenchmarks(),
        api.getTelemetry(),
        api.getTelemetryHistory(),
        api.listRoutes(),
        api.listTokens(),
        api.listGatewayLogs(),
        api.getGatewayConfig(),
        api.getGatewayStats(),
      ]);
      const activeHw = await api.getHardware(s.active_profile_id, refreshHost);
      if (healthInfo?.version) setAppVersion(healthInfo.version);
      setSettings(s);
      setProfiles(profs);
      setHardware(activeHw);
      setRuntimes(rts);
      setCustomRuntimes(customRts);
      setCatalog(cat);
      setLocalArtifacts(artifacts);
      setDownloads(dls);
      setSuites(suiteList);
      setBenchmarks(benchRuns);
      setTelemetry(tel);
      setTelemetryHistory(telHist);
      setRules(routeList);
      setTokens(tokList);
      setLogs(logList);
      setGatewayConfig(gwCfg);
      setGatewayStats(gwStats);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to connect to LocalFlow backend.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll(false);
  }, [loadAll]);

  // Poll downloads while active jobs are running
  useEffect(() => {
    const hasActive = downloads.some((d) => d.status === "queued" || d.status === "downloading");
    if (!hasActive) return;
    const timer = window.setInterval(async () => {
      const next = await api.listDownloads();
      setDownloads(next);
    }, 350);
    return () => window.clearInterval(timer);
  }, [downloads]);

  // Refresh live telemetry periodically while viewing Cockpit Overview
  useEffect(() => {
    if (activeTab !== "overview" || loading || error) return;
    const timer = window.setInterval(async () => {
      try {
        const [nextTel, nextHist] = await Promise.all([
          api.getTelemetry(),
          api.getTelemetryHistory(),
        ]);
        setTelemetry(nextTel);
        setTelemetryHistory(nextHist);
      } catch {
        // ignore transient poll hiccups; explicit refresh handles error display
      }
    }, 5000);
    return () => window.clearInterval(timer);
  }, [activeTab, loading, error]);

  // Keyboard shortcuts 1..7 when not typing in an input
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      const match = NAV_ITEMS.find((item) => item.shortcut === e.key);
      if (match) setActiveTab(match.key);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const handleProfileChange = async (profileId: string) => {
    try {
      const nextSettings = await api.updateSettings({ active_profile_id: profileId });
      const nextHw = await api.getHardware(profileId);
      setSettings(nextSettings);
      setHardware(nextHw);
      showToast(`Switched active compute profile to ${nextHw.label}.`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Profile switch failed", "error");
    }
  };

  const handleToggleOffline = async () => {
    if (!settings) return;
    try {
      const next = await api.updateSettings({ offline_mode: !settings.offline_mode });
      setSettings(next);
      setGatewayConfig(await api.getGatewayConfig());
      showToast(
        next.offline_mode
          ? "Strict Offline Mode enabled — outbound lookups blocked."
          : "Online registry verification enabled."
      );
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Failed to update offline mode", "error");
    }
  };

  const handleQuickCreateRoute = async (rec: FitRecommendation, task: TaskType, contextTokens: number) => {
    try {
      await api.createRoute({
        name: `Advisor: ${rec.model_name}`,
        priority: 12,
        enabled: true,
        task,
        modality: task === "embeddings" ? "embeddings" : task === "vision" ? "vision" : "text",
        max_context: contextTokens,
        latency_preference: "any",
        privacy_mode: "strict_local",
        target_runtime: rec.recommended_runtime,
        target_model: rec.model_id,
        fallback_runtime: "simulated",
        fallback_model: "qwen2.5-coder:7b-q4_k_m",
      });
      setRules(await api.listRoutes());
      showToast(`Created routing rule for ${rec.model_name}.`);
      setActiveTab("gateway");
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Failed to create rule", "error");
    }
  };

  return (
    <div className="min-h-screen flex flex-col bg-obsidian-950 text-slate-100 cockpit-grid-bg">
      {/* Persistent Top Telemetry Bar */}
      <header className="sticky top-0 z-30 border-b border-obsidian-700 bg-obsidian-900/95 backdrop-blur">
        <div className="max-w-[1440px] mx-auto px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-lg bg-emerald-500/20 border border-emerald-500/40 flex items-center justify-center">
              <Cpu className="w-4 h-4 text-emerald-400" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="font-semibold tracking-tight text-white">LocalFlow AI</span>
                <span className="text-[11px] font-mono px-1.5 py-0.5 rounded bg-obsidian-800 border border-obsidian-700 text-emerald-300">
                  v{appVersion}
                </span>
              </div>
              <p className="text-[11px] text-slate-400 hidden sm:block">
                Run the right open model on the hardware you have.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            {profiles.length > 0 && hardware && (
              <select
                value={hardware.profile_id}
                onChange={(e) => handleProfileChange(e.target.value)}
                aria-label="Active Hardware Profile"
                className="px-2.5 py-1.5 rounded-lg bg-obsidian-950 border border-obsidian-700 text-xs font-mono text-slate-200 max-w-[290px]"
              >
                {profiles.map((p) => (
                  <option key={p.profile_id} value={p.profile_id}>
                    {p.is_synthetic ? "[SIM PROFILE] " : "[HOST] "}
                    {p.label}
                  </option>
                ))}
              </select>
            )}

            <button
              onClick={handleToggleOffline}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-xs font-mono transition ${
                (settings?.offline_mode ?? true)
                  ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                  : "bg-sky-500/15 border-sky-500/35 text-sky-300"
              }`}
            >
              {(settings?.offline_mode ?? true) ? <WifiOff className="w-3.5 h-3.5" /> : <Wifi className="w-3.5 h-3.5" />}
              {(settings?.offline_mode ?? true) ? "OFFLINE MODE" : "ONLINE LOOKUP OK"}
            </button>

            <span className="hidden md:inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-obsidian-950 border border-obsidian-700 text-xs font-mono text-slate-300">
              <Lock className="w-3 h-3 text-emerald-400" />
              {gatewayConfig?.bind_host ?? "127.0.0.1"}:{gatewayConfig?.port ?? 8787}
            </span>
          </div>
        </div>
      </header>

      {/* Toast Notification */}
      {toast && (
        <div
          role="status"
          className={`fixed bottom-5 right-5 z-50 rounded-lg border px-4 py-2.5 text-xs font-medium shadow-xl ${
            toast.tone === "error"
              ? "bg-rose-950/95 border-rose-500/50 text-rose-200"
              : "bg-obsidian-800/95 border-emerald-500/50 text-emerald-200"
          }`}
        >
          {toast.msg}
        </div>
      )}

      {/* Main Layout */}
      <div className="flex-1 max-w-[1440px] w-full mx-auto px-4 py-6 flex flex-col lg:flex-row gap-6">
        <nav aria-label="Primary Navigation" className="lg:w-56 shrink-0">
          <div className="flex flex-wrap lg:flex-col gap-1.5">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const active = activeTab === item.key;
              return (
                <button
                  key={item.key}
                  onClick={() => setActiveTab(item.key)}
                  className={`flex items-center justify-between gap-2.5 px-3 py-2.5 rounded-lg text-xs font-medium whitespace-nowrap transition ${
                    active
                      ? "bg-emerald-500/15 text-emerald-300 border border-emerald-500/40"
                      : "text-slate-300 hover:bg-obsidian-900 border border-transparent"
                  }`}
                >
                  <span className="flex items-center gap-2">
                    <Icon className="w-4 h-4 shrink-0" />
                    {item.label}
                  </span>
                  <kbd className="hidden lg:inline-block px-1.5 py-0.5 text-[10px] font-mono rounded bg-obsidian-950 border border-obsidian-700 text-slate-500">
                    {item.shortcut}
                  </kbd>
                </button>
              );
            })}
          </div>
        </nav>

        <main className="flex-1 min-w-0">
          {loading ? (
            <div className="rounded-xl border border-obsidian-700 bg-obsidian-900/90 p-12 text-center text-sm text-slate-400">
              Probing local hardware and runtime adapters...
            </div>
          ) : error || !hardware ? (
            <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-6 space-y-3">
              <div className="text-base font-semibold text-rose-200">Companion Service Unreachable</div>
              <p className="text-sm text-rose-100/90">{error ?? "Hardware profile unavailable."}</p>
              <p className="text-xs font-mono text-slate-300">Start backend with: uv run localflow serve</p>
              <button
                onClick={() => loadAll(false)}
                className="px-3.5 py-1.5 rounded-lg bg-rose-500/20 border border-rose-500/40 text-xs text-rose-100"
              >
                Retry Connection
              </button>
            </div>
          ) : (
            <>
              {activeTab === "overview" && (
                <OverviewView
                  hardware={hardware}
                  runtimes={runtimes}
                  telemetry={telemetry}
                  telemetryHistory={telemetryHistory}
                  benchmarks={benchmarks}
                  gatewayConfig={gatewayConfig}
                  gatewayStats={gatewayStats}
                  onRefresh={() => loadAll(true)}
                  onNavigate={(tab) => setActiveTab(tab as NavKey)}
                />
              )}
              {activeTab === "hardware" && (
                <HardwareRuntimesView
                  hardware={hardware}
                  runtimes={runtimes}
                  customRuntimes={customRuntimes}
                  onRefresh={() => loadAll(true)}
                  onToast={showToast}
                />
              )}
              {activeTab === "catalog" && (
                <CatalogDownloadsView
                  catalog={catalog}
                  downloads={downloads}
                  localArtifacts={localArtifacts}
                  defaultModelsDir={settings?.models_dir ?? ".localflow/models"}
                  offlineMode={settings?.offline_mode ?? true}
                  onRefreshCatalog={async () => setCatalog(await api.listCatalog())}
                  onRefreshDownloads={async () => {
                    const [nextDl, nextArt] = await Promise.all([
                      api.listDownloads(),
                      api.listLocalArtifacts().catch(() => []),
                    ]);
                    setDownloads(nextDl);
                    setLocalArtifacts(nextArt);
                  }}
                  onToast={showToast}
                />
              )}
              {activeTab === "advisor" && (
                <AdvisorView
                  hardware={hardware}
                  onJumpToBenchmark={(modelId, runtimeId, quant) => {
                    setBenchmarkPreset({ modelId, runtimeId, quant });
                    setActiveTab("benchmarks");
                  }}
                  onQuickCreateRoute={handleQuickCreateRoute}
                  onToast={showToast}
                />
              )}
              {activeTab === "benchmarks" && (
                <BenchmarkLabView
                  hardware={hardware}
                  runtimes={runtimes}
                  suites={suites}
                  runs={benchmarks}
                  preset={benchmarkPreset}
                  onRefreshRuns={async () => {
                    const [runsNext, suitesNext] = await Promise.all([
                      api.listBenchmarks(),
                      api.listBenchmarkSuites(),
                    ]);
                    setBenchmarks(runsNext);
                    setSuites(suitesNext);
                  }}
                  onToast={showToast}
                />
              )}
              {activeTab === "gateway" && (
                <GatewayRoutingView
                  rules={rules}
                  tokens={tokens}
                  logs={logs}
                  config={gatewayConfig}
                  stats={gatewayStats}
                  runtimes={runtimes}
                  requireLocalhostAuth={settings?.require_gateway_auth_on_localhost ?? false}
                  onRefresh={() => loadAll(false)}
                  onToast={showToast}
                />
              )}
              {activeTab === "security" && (
                <SecurityMatrixView settings={settings} gatewayConfig={gatewayConfig} />
              )}
            </>
          )}
        </main>
      </div>
    </div>
  );
}
export default App;
