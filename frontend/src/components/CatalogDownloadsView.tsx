import { useState } from "react";
import { CheckCircle2, Copy, Download, FileCode2, Globe, HardDrive, Lock, Plus, RefreshCw, Search, ShieldAlert, Trash2, XCircle } from "lucide-react";
import { api } from "../api";
import type { DownloadJob, GGUFInspectResponse, LocalArtifactInfo, ModelCatalogEntry } from "../types";

interface CatalogDownloadsViewProps {
  catalog: ModelCatalogEntry[];
  downloads: DownloadJob[];
  localArtifacts: LocalArtifactInfo[];
  defaultModelsDir: string;
  offlineMode: boolean;
  onRefreshCatalog: () => void;
  onRefreshDownloads: () => void;
  onToast: (msg: string, tone?: "ok" | "error") => void;
}

export function CatalogDownloadsView({
  catalog,
  downloads,
  localArtifacts,
  defaultModelsDir,
  offlineMode,
  onRefreshCatalog,
  onRefreshDownloads,
  onToast,
}: CatalogDownloadsViewProps) {
  const [search, setSearch] = useState("");
  const [taskFilter, setTaskFilter] = useState("any");
  const [selectedModel, setSelectedModel] = useState<ModelCatalogEntry | null>(catalog[0] ?? null);
  const [selectedQuant, setSelectedQuant] = useState<string>(catalog[0]?.variants[0]?.quant ?? "Q4_K_M");
  const [selectedRuntime, setSelectedRuntime] = useState<string>(
    catalog[0]?.variants[0]?.supported_runtimes[0] ?? "simulated"
  );
  const [destDir, setDestDir] = useState(defaultModelsDir || ".localflow/models");
  const [licenseAccepted, setLicenseAccepted] = useState(false);
  const [simulateDownload, setSimulateDownload] = useState(true);
  const [hfResults, setHfResults] = useState<Array<Record<string, unknown>>>([]);
  const [hfLoading, setHfLoading] = useState(false);
  const [ggufPath, setGgufPath] = useState("");
  const [ggufInfo, setGgufInfo] = useState<GGUFInspectResponse | null>(null);
  const [showImportModel, setShowImportModel] = useState(false);
  const [customModelId, setCustomModelId] = useState("");
  const [customModelName, setCustomModelName] = useState("");
  const [customRepo, setCustomRepo] = useState("");
  const [customParamsB, setCustomParamsB] = useState("7");
  const [customFileGb, setCustomFileGb] = useState("4.5");
  const [customLicenseId, setCustomLicenseId] = useState("apache-2.0");

  const handleImportModel = async () => {
    try {
      const saved = await api.createCustomModel({
        model_id: customModelId.trim(),
        name: customModelName.trim(),
        parameters_b: Number(customParamsB) || 7.0,
        estimated_file_gb: Number(customFileGb) || 4.5,
        license_id: customLicenseId.trim() || "apache-2.0",
        license_name: customLicenseId.trim() || "Open License",
        license_url: "https://opensource.org/licenses/MIT",
        source_repo: customRepo.trim() || `${customModelId.trim()}/gguf`,
        description: `User-imported model (${customRepo.trim() || "local"})`,
      });
      setCustomModelId("");
      setCustomModelName("");
      setCustomRepo("");
      setShowImportModel(false);
      onToast(`Registered custom model '${saved.name}' in catalog & Fit Advisor.`);
      onRefreshCatalog();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Failed to import custom model", "error");
    }
  };

  const handleInspectPath = async (pathOverride?: string) => {
    const target = (pathOverride ?? ggufPath).trim();
    if (!target) {
      onToast("Enter a local .gguf file path to inspect.", "error");
      return;
    }
    if (pathOverride) setGgufPath(pathOverride);
    try {
      const info = await api.inspectGguf(target);
      setGgufInfo(info);
      onToast(info.valid_gguf ? `Valid GGUF v${info.version} header verified.` : "File does not contain GGUF magic header.", info.valid_gguf ? "ok" : "error");
    } catch (err) {
      onToast(err instanceof Error ? err.message : "GGUF inspection failed", "error");
    }
  };

  const handleInspectGguf = () => handleInspectPath();

  const filtered = catalog.filter((entry) => {
    const q = search.trim().toLowerCase();
    const matchesSearch =
      !q ||
      entry.name.toLowerCase().includes(q) ||
      entry.provider.toLowerCase().includes(q) ||
      entry.license_id.toLowerCase().includes(q) ||
      entry.tags.some((t) => t.toLowerCase().includes(q));
    const matchesTask = taskFilter === "any" || entry.tasks.includes(taskFilter as ModelCatalogEntry["tasks"][number]);
    return matchesSearch && matchesTask;
  });

  const handleSelectModel = (entry: ModelCatalogEntry) => {
    setSelectedModel(entry);
    const firstVariant = entry.variants[0];
    if (firstVariant) {
      setSelectedQuant(firstVariant.quant);
      setSelectedRuntime(firstVariant.supported_runtimes[0] ?? "simulated");
    }
    setLicenseAccepted(!entry.requires_license_acceptance);
  };

  const activeVariant =
    selectedModel?.variants.find((v) => v.quant === selectedQuant) ?? selectedModel?.variants[0];

  const handleStartDownload = async () => {
    if (!selectedModel || !activeVariant) return;
    try {
      await api.startDownload({
        model_id: selectedModel.model_id,
        quant: activeVariant.quant,
        runtime_id: selectedRuntime,
        destination_dir: destDir,
        accepted_license_id:
          !selectedModel.requires_license_acceptance || licenseAccepted ? selectedModel.license_id : null,
        simulate: simulateDownload,
      });
      onToast(`Started ${simulateDownload ? "simulated" : "real"} download for ${selectedModel.name}.`);
      onRefreshDownloads();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Download failed", "error");
    }
  };

  const handleCancel = async (jobId: string) => {
    try {
      await api.cancelDownload(jobId);
      onToast("Cancelled download and removed partial temporary artifact.");
      onRefreshDownloads();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Cancel failed", "error");
    }
  };

  const handleHfSearch = async () => {
    setHfLoading(true);
    try {
      const res = await api.lookupHuggingFace(search || "qwen2.5");
      setHfResults(res.items);
      onToast(`Loaded ${res.items.length} live Hugging Face GGUF entries.`);
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Hugging Face lookup blocked", "error");
    } finally {
      setHfLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">Model Catalog &amp; Safe Downloads</h1>
          <p className="text-sm text-slate-400 mt-1">
            Browse verified open-weight metadata offline, inspect licenses before pull, and verify quantization trade-offs.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => setShowImportModel((p) => !p)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-sky-500/20 hover:bg-sky-500/30 border border-sky-500/40 text-xs font-medium text-sky-300"
          >
            <Plus className="w-3.5 h-3.5" />
            {showImportModel ? "Hide Import Form" : "Import Custom Model"}
          </button>
          <button
            onClick={handleHfSearch}
            disabled={hfLoading}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg bg-obsidian-800 hover:bg-obsidian-700 border border-obsidian-700 text-xs font-medium text-slate-200 disabled:opacity-50"
          >
            {offlineMode ? <Lock className="w-3.5 h-3.5 text-amber-400" /> : <Globe className="w-3.5 h-3.5 text-sky-400" />}
            {hfLoading ? "Querying Hub..." : offlineMode ? "Live HF Lookup (Blocked in Offline Mode)" : "Verify on Hugging Face Hub"}
          </button>
        </div>
      </div>

      {showImportModel && (
        <div className="rounded-xl border border-sky-500/40 bg-obsidian-900/95 p-4 space-y-3">
          <div className="text-sm font-semibold text-white">Register Custom / Local GGUF Model in Catalog</div>
          <div className="grid grid-cols-1 md:grid-cols-3 lg:grid-cols-6 gap-2.5">
            <input
              type="text"
              value={customModelId}
              onChange={(e) => setCustomModelId(e.target.value)}
              placeholder="model-id (e.g. qwen3-8b)"
              aria-label="Custom Model ID"
              className="px-3 py-2 rounded-lg bg-obsidian-950 border border-obsidian-700 text-xs font-mono text-white"
            />
            <input
              type="text"
              value={customModelName}
              onChange={(e) => setCustomModelName(e.target.value)}
              placeholder="Display name"
              aria-label="Custom Model Name"
              className="px-3 py-2 rounded-lg bg-obsidian-950 border border-obsidian-700 text-xs text-white"
            />
            <input
              type="text"
              value={customRepo}
              onChange={(e) => setCustomRepo(e.target.value)}
              placeholder="owner/repo-GGUF"
              aria-label="Custom Source Repo"
              className="px-3 py-2 rounded-lg bg-obsidian-950 border border-obsidian-700 text-xs font-mono text-white"
            />
            <input
              type="number"
              step="0.1"
              value={customParamsB}
              onChange={(e) => setCustomParamsB(e.target.value)}
              placeholder="Params B"
              aria-label="Custom Model Parameters B"
              className="px-3 py-2 rounded-lg bg-obsidian-950 border border-obsidian-700 text-xs font-mono text-white"
            />
            <input
              type="number"
              step="0.1"
              value={customFileGb}
              onChange={(e) => setCustomFileGb(e.target.value)}
              placeholder="Size GiB"
              aria-label="Custom Model Size GiB"
              className="px-3 py-2 rounded-lg bg-obsidian-950 border border-obsidian-700 text-xs font-mono text-white"
            />
            <button
              onClick={handleImportModel}
              className="px-3 py-2 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold text-xs"
            >
              Save Model
            </button>
          </div>
          <div className="flex items-center gap-2 text-xs text-slate-400">
            <label className="font-mono">License ID:</label>
            <input
              type="text"
              value={customLicenseId}
              onChange={(e) => setCustomLicenseId(e.target.value)}
              className="px-2 py-1 rounded bg-obsidian-950 border border-obsidian-700 text-xs font-mono text-white w-36"
            />
            <span>Custom models integrate directly with Fit Advisor &amp; Download workflow.</span>
          </div>
        </div>
      )}

      {/* Filters */}
      <div className="flex flex-wrap gap-3">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter by model, provider, tag, or license..."
            className="w-full pl-9 pr-3 py-2 rounded-lg bg-obsidian-900 border border-obsidian-700 text-sm text-white placeholder-slate-500 focus:outline-none focus:border-emerald-500"
          />
        </div>
        <select
          value={taskFilter}
          onChange={(e) => setTaskFilter(e.target.value)}
          aria-label="Filter catalog by task"
          className="px-3 py-2 rounded-lg bg-obsidian-900 border border-obsidian-700 text-sm text-slate-200"
        >
          <option value="any">All Tasks</option>
          <option value="coding">Coding</option>
          <option value="chat">Chat</option>
          <option value="reasoning">Reasoning</option>
          <option value="vision">Vision</option>
          <option value="embeddings">Embeddings</option>
        </select>
      </div>

      {hfResults.length > 0 && (
        <div className="rounded-xl border border-sky-500/35 bg-sky-500/10 p-4 space-y-2">
          <div className="text-xs font-mono uppercase text-sky-300">Live Hugging Face Hub Metadata</div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-xs">
            {hfResults.map((item) => {
              const repoId = String(item.repo_id || "");
              const safeId = repoId.toLowerCase().replace(/[^a-z0-9._-]+/g, "-").replace(/^-|-$/g, "").slice(0, 48);
              return (
                <div key={repoId} className="rounded bg-obsidian-950/70 p-2.5 border border-obsidian-700 flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <div className="font-mono text-white truncate">{repoId}</div>
                    <div className="text-slate-400 mt-0.5">
                      License: {String(item.license)} · Downloads: {Number(item.downloads ?? 0).toLocaleString()}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      setCustomModelId(safeId);
                      setCustomModelName(repoId.split("/").pop() || safeId);
                      setCustomRepo(repoId);
                      if (item.license && String(item.license) !== "unspecified") {
                        setCustomLicenseId(String(item.license));
                      }
                      setShowImportModel(true);
                      onToast(`Loaded '${repoId}' into Custom Model Import form.`);
                    }}
                    className="px-2 py-1 rounded bg-sky-500/20 hover:bg-sky-500/30 border border-sky-500/40 text-[11px] font-mono text-sky-300 shrink-0"
                  >
                    Pre-fill Import
                  </button>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Catalog Split: List + Download Workbench */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
        <div className="xl:col-span-7 space-y-3">
          {filtered.map((entry) => {
            const isSelected = selectedModel?.model_id === entry.model_id;
            return (
              <button
                key={entry.model_id}
                onClick={() => handleSelectModel(entry)}
                className={`w-full text-left rounded-xl border p-4 transition ${
                  isSelected
                    ? "border-emerald-500/60 bg-obsidian-850"
                    : "border-obsidian-700 bg-obsidian-900/80 hover:border-obsidian-600"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="text-base font-semibold text-white">{entry.name}</div>
                    <div className="text-xs text-slate-400">
                      {entry.provider} · {entry.parameters_b}B params · max {(entry.max_context / 1024).toFixed(0)}K ctx
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <span className="px-2 py-0.5 rounded bg-obsidian-800 border border-obsidian-700 text-[11px] font-mono text-slate-300">
                      {entry.license_id}
                    </span>
                    {entry.requires_license_acceptance && (
                      <span className="px-2 py-0.5 rounded bg-amber-500/15 border border-amber-500/35 text-[11px] font-mono text-amber-300">
                        LICENSE GATE
                      </span>
                    )}
                    {entry.is_custom && (
                      <button
                        type="button"
                        onClick={async (e) => {
                          e.stopPropagation();
                          try {
                            await api.deleteCustomModel(entry.model_id);
                            onToast(`Removed custom model '${entry.model_id}'.`);
                            onRefreshCatalog();
                          } catch (err) {
                            onToast(err instanceof Error ? err.message : "Delete failed", "error");
                          }
                        }}
                        aria-label={`Remove custom model ${entry.model_id}`}
                        className="p-1 rounded hover:bg-rose-500/20 text-rose-300"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                </div>
                <p className="text-xs text-slate-300 mt-2">{entry.description}</p>
                <div className="flex flex-wrap gap-1.5 mt-2.5 text-[11px] font-mono text-slate-400">
                  {entry.modalities.map((m) => (
                    <span key={m} className="px-2 py-0.5 rounded bg-obsidian-950 border border-obsidian-700">
                      {m}
                    </span>
                  ))}
                  {entry.variants.map((v) => (
                    <span key={v.quant} className="px-2 py-0.5 rounded bg-obsidian-950 border border-obsidian-700 text-emerald-300">
                      {v.quant} ({v.estimated_file_gb} GiB)
                    </span>
                  ))}
                </div>
              </button>
            );
          })}
        </div>

        <div className="xl:col-span-5 space-y-4">
          {selectedModel && (
            <div className="rounded-xl border border-obsidian-700 bg-obsidian-900/90 p-5 space-y-4">
              <div>
                <div className="text-xs font-mono uppercase tracking-wider text-emerald-400">
                  Explicit Download &amp; Quantization Workflow
                </div>
                <h2 className="text-lg font-semibold text-white mt-1">{selectedModel.name}</h2>
                <a
                  href={selectedModel.source_url}
                  target="_blank"
                  rel="noreferrer"
                  className="text-xs text-sky-400 hover:underline font-mono"
                >
                  {selectedModel.source_repo}
                </a>
              </div>

              <div className="space-y-2">
                <label className="block text-xs font-mono text-slate-400">Verified Quantization Option</label>
                <div className="space-y-2">
                  {selectedModel.variants.map((v) => (
                    <label
                      key={v.quant}
                      className={`flex items-start gap-2.5 rounded-lg border p-3 cursor-pointer transition ${
                        selectedQuant === v.quant
                          ? "border-emerald-500/60 bg-emerald-500/10"
                          : "border-obsidian-700 bg-obsidian-950/60"
                      }`}
                    >
                      <input
                        type="radio"
                        name="quant-choice"
                        checked={selectedQuant === v.quant}
                        onChange={() => {
                          setSelectedQuant(v.quant);
                          if (!v.supported_runtimes.includes(selectedRuntime)) {
                            setSelectedRuntime(v.supported_runtimes[0] ?? "simulated");
                          }
                        }}
                        className="mt-1"
                      />
                      <div className="text-xs space-y-0.5">
                        <div className="font-mono font-semibold text-white">
                          {v.quant} · {v.estimated_file_gb} GiB · {v.format.toUpperCase()}
                        </div>
                        <div className="text-slate-300">{v.quality_note}</div>
                        <div className="text-slate-400">
                          {v.speed_note} · Runtimes: {v.supported_runtimes.join(", ")}
                        </div>
                      </div>
                    </label>
                  ))}
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-mono text-slate-400 mb-1">Target Runtime</label>
                  <select
                    value={selectedRuntime}
                    onChange={(e) => setSelectedRuntime(e.target.value)}
                    aria-label="Target Runtime"
                    className="w-full px-3 py-2 rounded-lg bg-obsidian-950 border border-obsidian-700 text-xs font-mono text-white"
                  >
                    {(activeVariant?.supported_runtimes ?? ["simulated"]).map((rt) => (
                      <option key={rt} value={rt}>
                        {rt}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-mono text-slate-400 mb-1">Explicit Storage Path</label>
                  <input
                    type="text"
                    value={destDir}
                    onChange={(e) => setDestDir(e.target.value)}
                    aria-label="Explicit Storage Path"
                    className="w-full px-3 py-2 rounded-lg bg-obsidian-950 border border-obsidian-700 text-xs font-mono text-white"
                  />
                </div>
              </div>

              {/* License Inspection & Enforcement */}
              <div className="rounded-lg border border-obsidian-700 bg-obsidian-950 p-3 space-y-2 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-slate-200 flex items-center gap-1.5">
                    <ShieldAlert className="w-3.5 h-3.5 text-amber-400" />
                    License: {selectedModel.license_name}
                  </span>
                  <a
                    href={selectedModel.license_url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-sky-400 hover:underline"
                  >
                    Read license
                  </a>
                </div>
                {selectedModel.requires_license_acceptance && (
                  <label className="flex items-center gap-2 text-amber-200 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={licenseAccepted}
                      onChange={(e) => setLicenseAccepted(e.target.checked)}
                    />
                    <span>I accept the {selectedModel.license_id} model license terms</span>
                  </label>
                )}
              </div>

              <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={simulateDownload}
                  onChange={(e) => setSimulateDownload(e.target.checked)}
                />
                <span>Run simulated manifest download (tests chunked SHA-256 verification without GB transfer)</span>
              </label>

              <button
                onClick={handleStartDownload}
                className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold text-sm transition"
              >
                <Download className="w-4 h-4" />
                Download {activeVariant?.quant} ({simulateDownload ? "Simulated" : `${activeVariant?.estimated_file_gb} GiB`})
              </button>
            </div>
          )}

          {/* Local GGUF Binary Inspector */}
          <div className="rounded-xl border border-obsidian-700 bg-obsidian-900/90 p-4 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-white flex items-center gap-2">
                <FileCode2 className="w-4 h-4 text-sky-400" />
                Inspect Local .gguf File Header
              </h3>
              <span className="text-[10px] font-mono text-slate-500">LAN mode confines to models_dir</span>
            </div>
            <div className="flex gap-2">
              <input
                type="text"
                value={ggufPath}
                onChange={(e) => setGgufPath(e.target.value)}
                placeholder=".localflow/models/model.gguf"
                aria-label="Local GGUF File Path"
                className="flex-1 px-3 py-2 rounded-lg bg-obsidian-950 border border-obsidian-700 text-xs font-mono text-white"
              />
              <button
                onClick={handleInspectGguf}
                className="px-3 py-2 rounded-lg bg-sky-500/20 hover:bg-sky-500/30 border border-sky-500/40 text-xs font-medium text-sky-300"
              >
                Inspect GGUF
              </button>
            </div>
            {ggufInfo && (
              <div className="rounded-lg border border-obsidian-700 bg-obsidian-950 p-3 text-[11px] font-mono space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <span className={ggufInfo.valid_gguf ? "text-emerald-300" : "text-rose-300"}>
                    {ggufInfo.valid_gguf
                      ? `VALID GGUF v${ggufInfo.version} (${ggufInfo.tensor_count} tensors, ${ggufInfo.metadata_kv_count} KV pairs)`
                      : `INVALID MAGIC '${ggufInfo.magic}' (hashing skipped)`}
                  </span>
                  {ggufInfo.valid_gguf && (
                    <button
                      type="button"
                      onClick={() => {
                        void navigator.clipboard.writeText(ggufInfo.sha256);
                        onToast("Copied GGUF SHA-256 digest.");
                      }}
                      className="inline-flex items-center gap-1 text-[10px] text-slate-400 hover:text-white"
                    >
                      <Copy className="w-3 h-3" /> Copy SHA-256
                    </button>
                  )}
                </div>
                <div className="text-slate-400 break-all">
                  Size: {ggufInfo.file_size_bytes.toLocaleString()} B · SHA-256: {ggufInfo.sha256}
                </div>
                {(ggufInfo.architecture || ggufInfo.model_name || ggufInfo.context_length || ggufInfo.quantization) && (
                  <div className="text-sky-300 flex flex-wrap gap-2 pt-0.5">
                    {ggufInfo.architecture && <span>Arch: {ggufInfo.architecture}</span>}
                    {ggufInfo.quantization && <span>Quant: {ggufInfo.quantization}</span>}
                    {ggufInfo.model_name && <span>Name: {ggufInfo.model_name}</span>}
                    {ggufInfo.context_length && <span>Ctx: {ggufInfo.context_length.toLocaleString()}</span>}
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Disk Artifacts Inventory */}
          <div className="rounded-xl border border-obsidian-700 bg-obsidian-900/90 p-4 space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-white flex items-center gap-2">
                <HardDrive className="w-4 h-4 text-emerald-400" />
                Local Disk Artifacts ({localArtifacts.length})
              </h3>
              <button
                type="button"
                onClick={onRefreshDownloads}
                aria-label="Refresh disk artifacts"
                className="inline-flex items-center gap-1 text-[11px] font-mono text-slate-400 hover:text-white"
              >
                <RefreshCw className="w-3 h-3" /> Refresh
              </button>
            </div>
            {localArtifacts.length === 0 ? (
              <p className="text-xs text-slate-400">No files detected inside {defaultModelsDir}.</p>
            ) : (
              <div className="space-y-1.5 max-h-48 overflow-y-auto">
                {localArtifacts.map((art) => (
                  <div
                    key={art.relative_path}
                    className="flex items-center justify-between gap-2 rounded-lg border border-obsidian-700 bg-obsidian-950 px-3 py-2 text-xs font-mono"
                  >
                    <div className="min-w-0 truncate">
                      <span className="text-white">{art.relative_path}</span>{" "}
                      <span className="text-slate-400">({art.size_bytes.toLocaleString()} B · {art.artifact_kind})</span>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      {art.artifact_kind === "gguf" && (
                        <button
                          type="button"
                          onClick={() => void handleInspectPath(`${defaultModelsDir}/${art.relative_path}`)}
                          className="text-sky-300 hover:text-sky-200"
                        >
                          Inspect
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={async () => {
                          try {
                            await api.deleteLocalArtifact(art.relative_path);
                            onToast(`Deleted disk artifact '${art.relative_path}'.`);
                            onRefreshDownloads();
                          } catch (err) {
                            onToast(err instanceof Error ? err.message : "Delete failed", "error");
                          }
                        }}
                        className="text-rose-300 hover:text-rose-200"
                      >
                        Delete
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Download Queue */}
          <div className="rounded-xl border border-obsidian-700 bg-obsidian-900/90 p-4 space-y-3">
            <h3 className="text-sm font-semibold text-white">Download &amp; Integrity Queue</h3>
            {downloads.length === 0 ? (
              <p className="text-xs text-slate-400">No download jobs yet. Models are never downloaded automatically.</p>
            ) : (
              <div className="space-y-2.5">
                {downloads.map((job) => (
                  <div key={job.job_id} className="rounded-lg border border-obsidian-700 bg-obsidian-950/80 p-3 space-y-2">
                    <div className="flex items-center justify-between gap-2 text-xs">
                      <span className="font-mono text-white truncate">
                        {job.model_id} · {job.quant}
                      </span>
                      <span className="font-mono uppercase text-slate-300">{job.status}</span>
                    </div>
                    <div className="h-1.5 w-full bg-obsidian-800 rounded-full overflow-hidden">
                      <div
                        className={`h-full transition-all ${
                          job.status === "cancelled" || job.status === "failed" ? "bg-rose-400" : "bg-emerald-400"
                        }`}
                        style={{ width: `${job.progress_pct}%` }}
                      />
                    </div>
                    <div className="flex items-center justify-between text-[11px] font-mono text-slate-400">
                      <span>{job.progress_pct}% · {job.is_simulated ? "SIMULATED" : "REAL"}</span>
                      <div className="flex items-center gap-2">
                        {job.integrity_verified && (
                          <span className="text-emerald-300 inline-flex items-center gap-1">
                            <CheckCircle2 className="w-3 h-3" /> SHA-256 OK
                          </span>
                        )}
                        {(job.status === "downloading" || job.status === "queued") && (
                          <button
                            onClick={() => handleCancel(job.job_id)}
                            className="text-rose-300 hover:text-rose-200 inline-flex items-center gap-1"
                          >
                            <XCircle className="w-3 h-3" /> Cancel
                          </button>
                        )}
                      </div>
                    </div>
                    {job.error && <p className="text-[11px] text-rose-300">{job.error}</p>}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
