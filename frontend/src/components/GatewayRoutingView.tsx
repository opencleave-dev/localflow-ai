import { useState } from "react";
import { Activity, Check, Copy, GitBranch, KeyRound, Play, Plus, Shield, Trash2 } from "lucide-react";
import { api } from "../api";
import type {
  GatewayArenaResult,
  GatewayConfigPublic,
  GatewayLogEntry,
  GatewayStats,
  GatewayTokenPublic,
  LatencyPreference,
  PrivacyPreference,
  RouteExplainResponse,
  RoutingRule,
  RuntimeStatus,
  TaskType,
  TokenScope,
} from "../types";

interface GatewayRoutingViewProps {
  rules: RoutingRule[];
  tokens: GatewayTokenPublic[];
  logs: GatewayLogEntry[];
  config: GatewayConfigPublic | null;
  stats: GatewayStats | null;
  runtimes: RuntimeStatus[];
  requireLocalhostAuth: boolean;
  onRefresh: () => void;
  onToast: (msg: string, tone?: "ok" | "error") => void;
}

export function GatewayRoutingView({
  rules,
  tokens,
  logs,
  config,
  stats,
  runtimes,
  requireLocalhostAuth,
  onRefresh,
  onToast,
}: GatewayRoutingViewProps) {
  const [explainTask, setExplainTask] = useState<TaskType>("coding");
  const [explainContext, setExplainContext] = useState(4096);
  const [explainLatency, setExplainLatency] = useState<LatencyPreference>("balanced");
  const [explainResult, setExplainResult] = useState<RouteExplainResponse | null>(null);

  const [newRuleName, setNewRuleName] = useState("");
  const [newTask, setNewTask] = useState<TaskType | "any">("coding");
  const [newRuntime, setNewRuntime] = useState("ollama");
  const [newModel, setNewModel] = useState("qwen2.5-coder:7b");
  const [newFallbackRuntime, setNewFallbackRuntime] = useState("simulated");
  const [newFallbackModel, setNewFallbackModel] = useState("qwen2.5-coder:7b-q4_k_m");

  const [tokenLabel, setTokenLabel] = useState("local-sdk-client");
  const [tokenScope, setTokenScope] = useState<TokenScope>("inference");
  const [createdToken, setCreatedToken] = useState<string | null>(null);
  const [createdScope, setCreatedScope] = useState<TokenScope>("inference");

  const [testPrompt, setTestPrompt] = useState("Write a Python binary_search function.");
  const [testToken, setTestToken] = useState("");
  const [streamSse, setStreamSse] = useState(true);
  const [streamMeta, setStreamMeta] = useState<string | null>(null);
  const [snippetKind, setSnippetKind] = useState<"python" | "curl">("python");
  const [testReply, setTestReply] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [arenaRuntimeA, setArenaRuntimeA] = useState("simulated");
  const [arenaModelA, setArenaModelA] = useState("qwen2.5-coder:7b-q4_k_m");
  const [arenaRuntimeB, setArenaRuntimeB] = useState("simulated");
  const [arenaModelB, setArenaModelB] = useState("phi-4-mini-3.8b-q4_k_m");
  const [arenaResults, setArenaResults] = useState<GatewayArenaResult[]>([]);
  const [arenaRunning, setArenaRunning] = useState(false);

  const handleRunArena = async () => {
    setArenaRunning(true);
    try {
      const results = await api.compareGatewayArena({
        prompt: testPrompt,
        candidates: [
          { runtime_id: arenaRuntimeA, model_id: arenaModelA.trim() },
          { runtime_id: arenaRuntimeB, model_id: arenaModelB.trim() },
        ],
      });
      setArenaResults(results);
      onToast("Completed side-by-side Gateway Arena comparison.");
      onRefresh();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Arena comparison failed", "error");
    } finally {
      setArenaRunning(false);
    }
  };

  const handleExplain = async () => {
    try {
      const res = await api.explainRoute({
        task: explainTask,
        modality: explainTask === "embeddings" ? "embeddings" : explainTask === "vision" ? "vision" : "text",
        context_tokens: explainContext,
        latency_preference: explainLatency,
        privacy_mode: "strict_local",
      });
      setExplainResult(res);
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Route explain failed", "error");
    }
  };

  const handleCreateRule = async () => {
    if (!newRuleName.trim()) {
      onToast("Enter a rule name first.", "error");
      return;
    }
    try {
      await api.createRoute({
        name: newRuleName.trim(),
        priority: 15,
        enabled: true,
        task: newTask,
        modality: newTask === "embeddings" ? "embeddings" : "text",
        max_context: 16384,
        latency_preference: "any",
        privacy_mode: "strict_local" as PrivacyPreference,
        target_runtime: newRuntime,
        target_model: newModel,
        fallback_runtime: newFallbackRuntime || null,
        fallback_model: newFallbackModel || null,
      });
      setNewRuleName("");
      onToast("Created new local routing rule.");
      onRefresh();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Failed to create rule", "error");
    }
  };

  const handleCreateToken = async () => {
    try {
      const created = await api.createToken(tokenLabel || "local-client", tokenScope);
      setCreatedToken(created.plaintext_token);
      setCreatedScope(created.scope);
      onToast(`Created ${created.scope} bearer token — copy it now (shown only once).`);
      onRefresh();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Failed to create token", "error");
    }
  };

  const handleTestGateway = async () => {
    try {
      const activeToken = testToken.trim() || createdToken || undefined;
      if (streamSse) {
        setTestReply("");
        setStreamMeta("Streaming SSE tokens...");
        let accumulated = "";
        let lastTtft = 0;
        const result = await api.streamGatewayChat(
          { model: "auto", task: explainTask, prompt: testPrompt, token: activeToken },
          (delta, ttftMs) => {
            accumulated += delta;
            lastTtft = ttftMs;
            setTestReply(accumulated);
          }
        );
        const quota =
          result.headers["X-RateLimit-Remaining"] !== undefined &&
          result.headers["X-RateLimit-Limit"] !== undefined
            ? ` · Quota ${result.headers["X-RateLimit-Remaining"]}/${result.headers["X-RateLimit-Limit"]}`
            : "";
        setStreamMeta(
          `TTFT ${lastTtft}ms · Total ${result.totalMs}ms · Runtime=${result.headers["X-LocalFlow-Runtime"] ?? "?"} · Mode=${result.headers["X-LocalFlow-Mode"] ?? "?"}${quota}`
        );
        onToast("Completed live SSE stream from /v1/chat/completions.");
      } else {
        setStreamMeta(null);
        const res = await api.testGatewayChat({
          model: "auto",
          task: explainTask,
          prompt: testPrompt,
          token: activeToken,
        });
        setTestReply(JSON.stringify(res, null, 2));
        onToast("Gateway /v1/chat/completions responded.");
      }
      onRefresh();
    } catch (err) {
      setStreamMeta(null);
      onToast(err instanceof Error ? err.message : "Gateway call failed", "error");
    }
  };

  const baseUrl = config?.openai_base_url ?? "http://127.0.0.1:8787/v1";
  const effectiveToken = testToken.trim() || createdToken || "local-dev-token";
  const sdkSnippet = `from openai import OpenAI

client = OpenAI(
    base_url="${baseUrl}",
    api_key="${effectiveToken}",
)
resp = client.chat.completions.create(
    model="auto",
    messages=[{"role": "user", "content": "Write a Python binary_search function."}],
)
print(resp.choices[0].message.content)`;
  const curlSnippet = `curl -s ${baseUrl}/chat/completions \\
  -H "Content-Type: application/json" \\
  -H "Authorization: Bearer ${effectiveToken}" \\
  -d '{"model":"auto","task":"${explainTask}","messages":[{"role":"user","content":"Write a Python binary_search function."}]}'`;
  const displayedSnippet = snippetKind === "python" ? sdkSnippet : curlSnippet;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-white">Local API Gateway &amp; Task Routing</h1>
        <p className="text-sm text-slate-400 mt-1">
          OpenAI-compatible local gateway bound strictly to localhost by default, with explainable rule evaluation and zero prompt logging.
        </p>
      </div>

      {/* Explain / Dry-Run Simulator + Live Gateway Call */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        <div className="rounded-xl border border-obsidian-700 bg-obsidian-900/90 p-5 space-y-4">
          <h2 className="text-base font-semibold text-white flex items-center gap-2">
            <GitBranch className="w-4 h-4 text-sky-400" />
            Dry-Run / Explain Route Simulator
          </h2>

          <div className="grid grid-cols-3 gap-3">
            <div>
              <label className="block text-xs font-mono text-slate-400 mb-1">Task</label>
              <select
                value={explainTask}
                onChange={(e) => setExplainTask(e.target.value as TaskType)}
                aria-label="Explain Task"
                className="w-full px-2.5 py-2 rounded-lg bg-obsidian-950 border border-obsidian-700 text-xs text-white"
              >
                <option value="coding">coding</option>
                <option value="chat">chat</option>
                <option value="reasoning">reasoning</option>
                <option value="embeddings">embeddings</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-mono text-slate-400 mb-1">Context</label>
              <input
                type="number"
                value={explainContext}
                onChange={(e) => setExplainContext(Number(e.target.value))}
                className="w-full px-2.5 py-2 rounded-lg bg-obsidian-950 border border-obsidian-700 text-xs font-mono text-white"
              />
            </div>
            <div>
              <label className="block text-xs font-mono text-slate-400 mb-1">Latency</label>
              <select
                value={explainLatency}
                onChange={(e) => setExplainLatency(e.target.value as LatencyPreference)}
                className="w-full px-2.5 py-2 rounded-lg bg-obsidian-950 border border-obsidian-700 text-xs text-white"
              >
                <option value="balanced">balanced</option>
                <option value="fastest">fastest</option>
                <option value="highest_quality">highest_quality</option>
              </select>
            </div>
          </div>

          <button
            onClick={handleExplain}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg bg-sky-500/20 hover:bg-sky-500/30 border border-sky-500/40 text-xs font-medium text-sky-300"
          >
            <Play className="w-3.5 h-3.5" /> Explain Route Resolution
          </button>

          {explainResult && (
            <div className="rounded-lg border border-obsidian-700 bg-obsidian-950 p-3.5 space-y-2 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold text-white">
                  Selected: {explainResult.selected_runtime ?? "NONE"} / {explainResult.selected_model ?? "N/A"}
                </span>
                {explainResult.used_fallback && (
                  <span className="px-2 py-0.5 rounded bg-amber-500/15 text-amber-300 font-mono">FALLBACK USED</span>
                )}
              </div>
              <div className="space-y-1.5 pt-1">
                {explainResult.steps.map((step) => (
                  <div
                    key={step.rule_id}
                    className={`rounded border px-2.5 py-1.5 font-mono ${
                      step.matched
                        ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-200"
                        : "border-obsidian-800 bg-obsidian-900/50 text-slate-400"
                    }`}
                  >
                    [{step.matched ? "MATCH" : "SKIP"}] {step.rule_name}: {step.reason}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Gateway Playground + Snippet */}
        <div className="rounded-xl border border-obsidian-700 bg-obsidian-900/90 p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-white">OpenAI-Compatible Gateway Tester</h2>
            <span className="text-xs font-mono text-emerald-300">{baseUrl}</span>
          </div>

          <div className="space-y-2">
            <textarea
              rows={2}
              value={testPrompt}
              onChange={(e) => setTestPrompt(e.target.value)}
              aria-label="Gateway test prompt"
              className="w-full px-3 py-2 rounded-lg bg-obsidian-950 border border-obsidian-700 text-xs font-mono text-white"
            />
            <div className="flex flex-wrap gap-2">
              <input
                type="password"
                value={testToken}
                onChange={(e) => setTestToken(e.target.value)}
                placeholder="Optional Bearer token (lf_...)"
                aria-label="Optional Gateway Bearer Token"
                className="flex-1 min-w-[180px] px-3 py-2 rounded-lg bg-obsidian-950 border border-obsidian-700 text-xs font-mono text-white"
              />
              <label className="inline-flex items-center gap-1.5 text-xs font-mono text-slate-300 px-2">
                <input
                  type="checkbox"
                  checked={streamSse}
                  onChange={(e) => setStreamSse(e.target.checked)}
                />
                Stream SSE
              </label>
              <button
                onClick={handleTestGateway}
                className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold text-xs"
              >
                <Play className="w-3.5 h-3.5" /> Send POST /v1/chat/completions
              </button>
            </div>
          </div>

          {streamMeta && (
            <div className="text-[11px] font-mono text-sky-300 bg-sky-500/10 border border-sky-500/30 rounded px-2.5 py-1.5">
              {streamMeta}
            </div>
          )}

          {testReply !== null && (
            <pre className="rounded-lg border border-obsidian-700 bg-obsidian-950 p-3 text-[11px] font-mono text-emerald-200 overflow-x-auto max-h-44 whitespace-pre-wrap">
              {testReply}
            </pre>
          )}

          <div className="space-y-1.5">
            <div className="flex items-center justify-between text-xs text-slate-400">
              <div className="flex items-center gap-2">
                <span>Client Example:</span>
                <button
                  onClick={() => setSnippetKind("python")}
                  className={`px-2 py-0.5 rounded font-mono ${
                    snippetKind === "python" ? "bg-obsidian-800 text-white" : "text-slate-400"
                  }`}
                >
                  Python SDK
                </button>
                <button
                  onClick={() => setSnippetKind("curl")}
                  className={`px-2 py-0.5 rounded font-mono ${
                    snippetKind === "curl" ? "bg-obsidian-800 text-white" : "text-slate-400"
                  }`}
                >
                  cURL
                </button>
              </div>
              <button
                onClick={() => {
                  navigator.clipboard?.writeText(displayedSnippet);
                  setCopied(true);
                  setTimeout(() => setCopied(false), 1500);
                }}
                className="inline-flex items-center gap-1 text-sky-400 hover:text-sky-300"
              >
                {copied ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                {copied ? "Copied" : "Copy"}
              </button>
            </div>
            <pre className="rounded-lg border border-obsidian-700 bg-obsidian-950 p-3 text-[11px] font-mono text-slate-300 overflow-x-auto">
              {displayedSnippet}
            </pre>
          </div>
        </div>
      </div>

      {/* Side-by-Side Model Arena */}
      <div className="rounded-xl border border-obsidian-700 bg-obsidian-900/90 p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-white">Side-by-Side Model Arena (Zero Prompt Storage)</h2>
            <p className="text-xs text-slate-400">
              Compare latency and response quality across two runtime/model pairs on the same prompt.
            </p>
          </div>
          <button
            type="button"
            onClick={handleRunArena}
            disabled={arenaRunning}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-sky-500/20 hover:bg-sky-500/30 border border-sky-500/40 text-xs font-medium text-sky-300 disabled:opacity-50"
          >
            <Play className="w-3.5 h-3.5" />
            {arenaRunning ? "Comparing..." : "Compare A vs B"}
          </button>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <div className="flex gap-2">
            <select
              value={arenaRuntimeA}
              onChange={(e) => setArenaRuntimeA(e.target.value)}
              aria-label="Arena Runtime A"
              className="px-2.5 py-2 rounded-lg bg-obsidian-950 border border-obsidian-700 text-xs font-mono text-white"
            >
              {runtimes.map((rt) => (
                <option key={rt.runtime_id} value={rt.runtime_id}>
                  A: {rt.display_name}
                </option>
              ))}
            </select>
            <input
              type="text"
              value={arenaModelA}
              onChange={(e) => setArenaModelA(e.target.value)}
              aria-label="Arena Model A"
              className="flex-1 px-3 py-2 rounded-lg bg-obsidian-950 border border-obsidian-700 text-xs font-mono text-white"
            />
          </div>
          <div className="flex gap-2">
            <select
              value={arenaRuntimeB}
              onChange={(e) => setArenaRuntimeB(e.target.value)}
              aria-label="Arena Runtime B"
              className="px-2.5 py-2 rounded-lg bg-obsidian-950 border border-obsidian-700 text-xs font-mono text-white"
            >
              {runtimes.map((rt) => (
                <option key={rt.runtime_id} value={rt.runtime_id}>
                  B: {rt.display_name}
                </option>
              ))}
            </select>
            <input
              type="text"
              value={arenaModelB}
              onChange={(e) => setArenaModelB(e.target.value)}
              aria-label="Arena Model B"
              className="flex-1 px-3 py-2 rounded-lg bg-obsidian-950 border border-obsidian-700 text-xs font-mono text-white"
            />
          </div>
        </div>

        {arenaResults.length > 0 && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {arenaResults.map((res, idx) => {
              const maxTps = Math.max(0, ...arenaResults.map((r) => r.tokens_per_sec ?? 0));
              const isWinner = !res.error && (res.tokens_per_sec ?? 0) > 0 && res.tokens_per_sec === maxTps;
              return (
              <div
                key={`${res.runtime_id}-${res.model_id}-${idx}`}
                className={`rounded-lg border p-3.5 space-y-2 text-xs font-mono ${
                  isWinner ? "border-emerald-500/45 bg-obsidian-950" : "border-obsidian-700 bg-obsidian-950"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-white font-semibold truncate">
                    {res.runtime_id} / {res.model_id}
                  </span>
                  <div className="flex items-center gap-1.5 shrink-0">
                    {isWinner && arenaResults.length > 1 && (
                      <span className="px-1.5 py-0.5 rounded bg-emerald-500/20 text-emerald-300 text-[10px]">
                        FASTEST
                      </span>
                    )}
                    <span className={res.run_mode === "simulated" ? "text-amber-300" : "text-emerald-300"}>
                      {res.run_mode.toUpperCase()}
                    </span>
                  </div>
                </div>
                {res.error ? (
                  <div className="text-rose-300">{res.error}</div>
                ) : (
                  <>
                    <div className="text-slate-400">
                      TTFT {res.ttft_ms} ms · {res.tokens_per_sec} tok/s · Total {res.total_duration_ms} ms
                    </div>
                    <pre className="text-emerald-200 whitespace-pre-wrap max-h-36 overflow-y-auto">
                      {res.content}
                    </pre>
                  </>
                )}
              </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Routing Rules Table + Add Form */}
      <div className="rounded-xl border border-obsidian-700 bg-obsidian-900/90 p-5 space-y-4">
        <h2 className="text-base font-semibold text-white">Routing Rules (Priority Order)</h2>

        <div className="grid grid-cols-1 md:grid-cols-3 lg:grid-cols-7 gap-2.5 items-end">
          <input
            type="text"
            value={newRuleName}
            onChange={(e) => setNewRuleName(e.target.value)}
            placeholder="Rule name..."
            className="px-3 py-2 rounded-lg bg-obsidian-950 border border-obsidian-700 text-xs text-white"
          />
          <select
            value={newTask}
            onChange={(e) => setNewTask(e.target.value as TaskType | "any")}
            className="px-2.5 py-2 rounded-lg bg-obsidian-950 border border-obsidian-700 text-xs text-white"
          >
            <option value="coding">coding</option>
            <option value="chat">chat</option>
            <option value="reasoning">reasoning</option>
            <option value="embeddings">embeddings</option>
            <option value="any">any</option>
          </select>
          <input
            type="text"
            value={newRuntime}
            onChange={(e) => setNewRuntime(e.target.value)}
            placeholder="Primary runtime"
            className="px-3 py-2 rounded-lg bg-obsidian-950 border border-obsidian-700 text-xs font-mono text-white"
          />
          <input
            type="text"
            value={newModel}
            onChange={(e) => setNewModel(e.target.value)}
            placeholder="Primary model"
            className="px-3 py-2 rounded-lg bg-obsidian-950 border border-obsidian-700 text-xs font-mono text-white"
          />
          <input
            type="text"
            value={newFallbackRuntime}
            onChange={(e) => setNewFallbackRuntime(e.target.value)}
            placeholder="Fallback runtime"
            className="px-3 py-2 rounded-lg bg-obsidian-950 border border-obsidian-700 text-xs font-mono text-white"
          />
          <input
            type="text"
            value={newFallbackModel}
            onChange={(e) => setNewFallbackModel(e.target.value)}
            placeholder="Fallback model"
            className="px-3 py-2 rounded-lg bg-obsidian-950 border border-obsidian-700 text-xs font-mono text-white"
          />
          <button
            onClick={handleCreateRule}
            className="inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/40 text-xs text-emerald-300 font-medium"
          >
            <Plus className="w-3.5 h-3.5" /> Add Rule
          </button>
        </div>

        <div className="space-y-2">
          {rules.map((rule) => (
            <div
              key={rule.rule_id}
              className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-obsidian-700 bg-obsidian-950/70 px-3.5 py-2.5 text-xs"
            >
              <div>
                <div className="font-semibold text-white">
                  P{rule.priority} · {rule.name}{" "}
                  <span className="font-mono text-slate-400">({rule.task} / {rule.privacy_mode})</span>
                </div>
                <div className="font-mono text-slate-400 mt-0.5">
                  Primary: {rule.target_runtime}/{rule.target_model}
                  {rule.fallback_runtime ? ` → Fallback: ${rule.fallback_runtime}/${rule.fallback_model}` : ""}
                </div>
              </div>
              <div className="flex items-center gap-2">
                <button
                  onClick={async () => {
                    await api.toggleRoute(rule.rule_id, !rule.enabled);
                    onRefresh();
                  }}
                  className={`px-2.5 py-1 rounded font-mono ${
                    rule.enabled
                      ? "bg-emerald-500/15 text-emerald-300 border border-emerald-500/30"
                      : "bg-obsidian-800 text-slate-400 border border-obsidian-700"
                  }`}
                >
                  {rule.enabled ? "ENABLED" : "DISABLED"}
                </button>
                <button
                  onClick={async () => {
                    await api.deleteRoute(rule.rule_id);
                    onRefresh();
                  }}
                  aria-label={`Delete rule ${rule.name}`}
                  className="p-1.5 rounded text-slate-400 hover:text-rose-300"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Gateway Auth Tokens & Zero-Prompt Logs */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        <div className="rounded-xl border border-obsidian-700 bg-obsidian-900/90 p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-white flex items-center gap-2">
              <KeyRound className="w-4 h-4 text-amber-400" />
              Local / LAN Auth Tokens
            </h2>
            <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={requireLocalhostAuth}
                onChange={async (e) => {
                  try {
                    await api.setLocalhostAuth(e.target.checked);
                    onRefresh();
                  } catch (err) {
                    onToast(err instanceof Error ? err.message : "Could not toggle auth", "error");
                  }
                }}
              />
              Require token on localhost
            </label>
          </div>

          <div className="flex gap-2">
            <input
              type="text"
              value={tokenLabel}
              onChange={(e) => setTokenLabel(e.target.value)}
              placeholder="Token label"
              className="flex-1 px-3 py-2 rounded-lg bg-obsidian-950 border border-obsidian-700 text-xs text-white"
            />
            <select
              value={tokenScope}
              onChange={(e) => setTokenScope(e.target.value as TokenScope)}
              aria-label="Token Scope"
              className="px-2.5 py-2 rounded-lg bg-obsidian-950 border border-obsidian-700 text-xs font-mono text-white"
            >
              <option value="inference">inference</option>
              <option value="read">read</option>
              <option value="admin">admin</option>
            </select>
            <button
              onClick={handleCreateToken}
              className="px-3 py-2 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 border border-amber-500/40 text-xs font-medium text-amber-300"
            >
              Generate Token
            </button>
          </div>

          {createdToken && (
            <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 p-3 text-xs font-mono text-emerald-200 flex flex-wrap items-center justify-between gap-2 break-all">
              <span>
                Save now (shown once): <strong>{createdToken}</strong>
              </span>
              <button
                type="button"
                onClick={() => {
                  setTestToken(createdToken);
                  if (createdScope === "admin") {
                    api.setSessionToken(createdToken);
                    onToast("Loaded admin token into Gateway Tester & admin session.");
                  } else {
                    api.setSessionToken("");
                    onToast(`Loaded ${createdScope} token into Gateway Tester.`);
                  }
                }}
                className="px-2 py-1 rounded bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/40 text-[11px] text-emerald-200 shrink-0"
              >
                Use Token
              </button>
            </div>
          )}

          <p className="text-[11px] text-slate-400">
            Scopes: <span className="font-mono text-slate-200">read</span> (/v1/models) ·{" "}
            <span className="font-mono text-slate-200">inference</span> (+ chat/embeddings) ·{" "}
            <span className="font-mono text-slate-200">admin</span> (+ settings, routes &amp; tokens).
          </p>

          <div className="space-y-2">
            {tokens.map((t) => (
              <div key={t.token_id} className="flex items-center justify-between rounded-lg border border-obsidian-700 bg-obsidian-950 px-3 py-2 text-xs font-mono">
                <div>
                  <span className="text-white">{t.label}</span>{" "}
                  <span className="text-slate-400">({t.prefix}… · {t.scope})</span>
                </div>
                <button
                  onClick={async () => {
                    try {
                      await api.revokeToken(t.token_id);
                      if (testToken.startsWith(t.prefix)) setTestToken("");
                      if (createdToken?.startsWith(t.prefix)) setCreatedToken(null);
                      if (api.getSessionToken().startsWith(t.prefix)) api.setSessionToken("");
                      onToast(`Revoked token '${t.label}'.`);
                      onRefresh();
                    } catch (err) {
                      onToast(err instanceof Error ? err.message : "Failed to revoke token", "error");
                    }
                  }}
                  className="text-rose-300 hover:text-rose-200"
                >
                  Revoke
                </button>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-xl border border-obsidian-700 bg-obsidian-900/90 p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-base font-semibold text-white flex items-center gap-2">
              <Shield className="w-4 h-4 text-emerald-400" />
              Gateway Analytics &amp; Audit Log (Zero Prompt Storage)
            </h2>
            {stats && (
              <span className="text-xs font-mono text-slate-400 flex items-center gap-1">
                <Activity className="w-3.5 h-3.5 text-sky-400" />
                {stats.rate_limit_rpm} RPM cap
              </span>
            )}
          </div>
          {stats && (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs font-mono tabular-nums">
              <div className="rounded border border-obsidian-800 bg-obsidian-950 px-2.5 py-2">
                <div className="text-slate-400 text-[10px]">TOTAL / REAL</div>
                <div className="text-white">
                  {stats.total_requests} / {stats.real_requests}
                </div>
              </div>
              <div className="rounded border border-obsidian-800 bg-obsidian-950 px-2.5 py-2">
                <div className="text-slate-400 text-[10px]">SIMULATED</div>
                <div className="text-amber-300">{stats.simulated_requests}</div>
              </div>
              <div className="rounded border border-obsidian-800 bg-obsidian-950 px-2.5 py-2">
                <div className="text-slate-400 text-[10px]">P50 LATENCY</div>
                <div className="text-emerald-300">{stats.p50_latency_ms} ms</div>
              </div>
              <div className="rounded border border-obsidian-800 bg-obsidian-950 px-2.5 py-2">
                <div className="text-slate-400 text-[10px]">P95 LATENCY</div>
                <div className="text-sky-300">{stats.p95_latency_ms} ms</div>
              </div>
            </div>
          )}
          {logs.length === 0 ? (
            <p className="text-xs text-slate-400">No gateway calls recorded yet.</p>
          ) : (
            <div className="space-y-2 max-h-64 overflow-y-auto">
              {logs.map((log) => (
                <div key={log.log_id} className="rounded-lg border border-obsidian-700 bg-obsidian-950 px-3 py-2 text-xs font-mono flex items-center justify-between gap-2">
                  <div className="truncate">
                    <span className="text-white">{log.endpoint}</span> · {log.runtime_id ?? "blocked"}/
                    {log.model_id ?? "-"} · <span className="text-amber-300">{log.run_mode}</span>
                  </div>
                  <div className="text-slate-400 shrink-0">
                    HTTP {log.status_code} · {log.latency_ms}ms
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
