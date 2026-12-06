import type {
  AppSettings,
  BenchmarkComparison,
  BenchmarkRun,
  BenchmarkSuiteInfo,
  CustomModelCreate,
  CustomRuntimeConfig,
  DownloadJob,
  EvaluatorType,
  FitRequest,
  FitResponse,
  GatewayArenaCandidate,
  GatewayArenaResult,
  GatewayConfigPublic,
  GatewayLogEntry,
  GatewayStats,
  GatewayTokenCreated,
  GatewayTokenPublic,
  GGUFInspectResponse,
  HardwareProfile,
  LatencyPreference,
  LocalArtifactInfo,
  ModelCatalogEntry,
  PrivacyPreference,
  RouteExplainResponse,
  RoutingRule,
  RuntimeStatus,
  TaskType,
  TelemetryHistoryPoint,
  TelemetrySnapshot,
  TokenScope,
} from "./types";

let sessionBearerToken = "";

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(sessionBearerToken ? { Authorization: `Bearer ${sessionBearerToken}` } : {}),
      ...(init?.headers ?? {}),
    },
  });
  if (!resp.ok) {
    let message = `HTTP ${resp.status}`;
    try {
      const errBody = await resp.json();
      if (errBody?.detail) {
        message = typeof errBody.detail === "string" ? errBody.detail : JSON.stringify(errBody.detail);
      }
    } catch {
      // keep default HTTP status message
    }
    throw new Error(message);
  }
  if (resp.status === 204) {
    return undefined as T;
  }
  return resp.json() as Promise<T>;
}

export const api = {
  setSessionToken: (token: string) => {
    sessionBearerToken = token.trim();
  },
  getSessionToken: () => sessionBearerToken,
  getHealth: () =>
    request<{ status: string; version: string; offline_mode: boolean; bind_host: string }>("/health"),
  getSettings: () => request<AppSettings>("/api/v1/settings"),
  updateSettings: (body: Partial<{ offline_mode: boolean; allow_cloud_providers: boolean; active_profile_id: string }>) =>
    request<AppSettings>("/api/v1/settings", { method: "PATCH", body: JSON.stringify(body) }),

  getHardware: (profileId?: string, refresh = false) => {
    const params = new URLSearchParams();
    if (profileId) params.set("profile_id", profileId);
    if (refresh) params.set("refresh", "true");
    return request<HardwareProfile>(`/api/v1/hardware?${params.toString()}`);
  },
  listHardwareProfiles: () => request<HardwareProfile[]>("/api/v1/hardware/profiles"),

  listRuntimes: () => request<RuntimeStatus[]>("/api/v1/runtimes"),
  listCustomRuntimes: () => request<CustomRuntimeConfig[]>("/api/v1/runtimes/custom"),
  createCustomRuntime: (body: {
    runtime_id: string;
    display_name: string;
    endpoint: string;
    supported_quantizations?: string[];
  }) =>
    request<CustomRuntimeConfig>("/api/v1/runtimes/custom", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  deleteCustomRuntime: (runtimeId: string) =>
    request<void>(`/api/v1/runtimes/custom/${encodeURIComponent(runtimeId)}`, { method: "DELETE" }),

  listCatalog: (filters?: { q?: string; task?: string; modality?: string; license_id?: string }) => {
    const params = new URLSearchParams();
    if (filters?.q) params.set("q", filters.q);
    if (filters?.task && filters.task !== "any") params.set("task", filters.task);
    if (filters?.modality && filters.modality !== "any") params.set("modality", filters.modality);
    if (filters?.license_id && filters.license_id !== "any") params.set("license_id", filters.license_id);
    return request<ModelCatalogEntry[]>(`/api/v1/catalog?${params.toString()}`);
  },
  lookupHuggingFace: (q: string) =>
    request<{ source: string; items: Array<Record<string, unknown>> }>(
      `/api/v1/catalog/live/huggingface?q=${encodeURIComponent(q)}&limit=6`
    ),
  inspectGguf: (filePath: string) =>
    request<GGUFInspectResponse>("/api/v1/catalog/inspect-gguf", {
      method: "POST",
      body: JSON.stringify({ file_path: filePath }),
    }),
  createCustomModel: (body: CustomModelCreate) =>
    request<ModelCatalogEntry>("/api/v1/catalog/custom", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  deleteCustomModel: (modelId: string) =>
    request<void>(`/api/v1/catalog/custom/${encodeURIComponent(modelId)}`, { method: "DELETE" }),

  listLocalArtifacts: () => request<LocalArtifactInfo[]>("/api/v1/downloads/local-files"),
  deleteLocalArtifact: (relativePath: string) =>
    request<void>(`/api/v1/downloads/local-files?path=${encodeURIComponent(relativePath)}`, {
      method: "DELETE",
    }),

  adviseFit: (body: FitRequest & { profile_id?: string }) =>
    request<FitResponse>("/api/v1/advisor/recommend", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  listDownloads: () => request<DownloadJob[]>("/api/v1/downloads"),
  startDownload: (body: {
    model_id: string;
    quant: string;
    runtime_id: string;
    destination_dir: string;
    accepted_license_id?: string | null;
    simulate: boolean;
  }) => request<DownloadJob>("/api/v1/downloads", { method: "POST", body: JSON.stringify(body) }),
  cancelDownload: (jobId: string) =>
    request<DownloadJob>(`/api/v1/downloads/${encodeURIComponent(jobId)}/cancel`, { method: "POST" }),

  listBenchmarkSuites: () => request<BenchmarkSuiteInfo[]>("/api/v1/benchmarks/suites"),
  createCustomSuite: (body: {
    suite_id: string;
    name: string;
    task: TaskType;
    description: string;
    prompt: string;
    evaluator_type: EvaluatorType;
    evaluator_arg: string;
  }) =>
    request<BenchmarkSuiteInfo>("/api/v1/benchmarks/suites", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  deleteCustomSuite: (suiteId: string) =>
    request<void>(`/api/v1/benchmarks/suites/${encodeURIComponent(suiteId)}`, { method: "DELETE" }),
  listBenchmarks: () => request<BenchmarkRun[]>("/api/v1/benchmarks"),
  runBenchmark: (body: {
    runtime_id: string;
    model_id: string;
    quant: string;
    suite_id: string;
    context_tokens: number;
    hardware_profile_id?: string;
  }) => request<BenchmarkRun>("/api/v1/benchmarks/run", { method: "POST", body: JSON.stringify(body) }),
  compareBenchmarks: (runIds: string[]) =>
    request<BenchmarkComparison>(`/api/v1/benchmarks/compare?run_ids=${encodeURIComponent(runIds.join(","))}`),
  deleteBenchmark: (runId: string) =>
    request<void>(`/api/v1/benchmarks/${encodeURIComponent(runId)}`, { method: "DELETE" }),
  runBenchmarkSweep: (body: {
    runtime_id: string;
    model_id: string;
    quant: string;
    suite_id: string;
    contexts: number[];
    hardware_profile_id?: string;
  }) => request<BenchmarkRun[]>("/api/v1/benchmarks/sweep", { method: "POST", body: JSON.stringify(body) }),

  getTelemetry: () => request<TelemetrySnapshot>("/api/v1/telemetry"),
  getTelemetryHistory: () => request<TelemetryHistoryPoint[]>("/api/v1/telemetry/history"),

  listRoutes: () => request<RoutingRule[]>("/api/v1/routes"),
  createRoute: (body: {
    name: string;
    priority: number;
    enabled: boolean;
    task: TaskType | "any";
    modality: "text" | "vision" | "embeddings" | "any";
    max_context: number;
    latency_preference: LatencyPreference | "any";
    privacy_mode: PrivacyPreference;
    target_runtime: string;
    target_model: string;
    fallback_runtime: string | null;
    fallback_model: string | null;
  }) => request<RoutingRule>("/api/v1/routes", { method: "POST", body: JSON.stringify(body) }),
  toggleRoute: (ruleId: string, enabled: boolean) =>
    request<{ rule_id: string; enabled: boolean }>(
      `/api/v1/routes/${encodeURIComponent(ruleId)}?enabled=${enabled}`,
      { method: "PATCH" }
    ),
  deleteRoute: (ruleId: string) =>
    request<void>(`/api/v1/routes/${encodeURIComponent(ruleId)}`, { method: "DELETE" }),
  explainRoute: (body: {
    task: TaskType;
    modality: "text" | "vision" | "embeddings";
    context_tokens: number;
    latency_preference: LatencyPreference;
    privacy_mode: PrivacyPreference;
  }) => request<RouteExplainResponse>("/api/v1/routes/explain", { method: "POST", body: JSON.stringify(body) }),

  getGatewayConfig: () => request<GatewayConfigPublic>("/api/v1/gateway/config"),
  setLocalhostAuth: (requireAuth: boolean) =>
    request<{ require_auth_on_localhost: boolean }>(
      `/api/v1/gateway/auth-policy?require_auth_on_localhost=${requireAuth}`,
      { method: "POST" }
    ),
  listTokens: () => request<GatewayTokenPublic[]>("/api/v1/gateway/tokens"),
  createToken: (label: string, scope: TokenScope = "inference") =>
    request<GatewayTokenCreated>("/api/v1/gateway/tokens", {
      method: "POST",
      body: JSON.stringify({ label, scope }),
    }),
  revokeToken: (tokenId: string) =>
    request<void>(`/api/v1/gateway/tokens/${encodeURIComponent(tokenId)}`, { method: "DELETE" }),
  listGatewayLogs: () => request<GatewayLogEntry[]>("/api/v1/gateway/logs"),
  getGatewayStats: () => request<GatewayStats>("/api/v1/gateway/stats"),
  compareGatewayArena: (body: {
    prompt: string;
    candidates: GatewayArenaCandidate[];
    max_tokens?: number;
    temperature?: number;
  }) =>
    request<GatewayArenaResult[]>("/api/v1/gateway/compare", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getPrometheusMetrics: async (): Promise<string> => {
    const resp = await fetch("/metrics", {
      headers: sessionBearerToken ? { Authorization: `Bearer ${sessionBearerToken}` } : {},
    });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    return resp.text();
  },

  testGatewayChat: (body: {
    model: string;
    task: TaskType;
    prompt: string;
    token?: string;
  }) =>
    request<Record<string, unknown>>("/v1/chat/completions", {
      method: "POST",
      headers: body.token ? { Authorization: `Bearer ${body.token}` } : {},
      body: JSON.stringify({
        model: body.model,
        task: body.task,
        messages: [{ role: "user", content: body.prompt }],
        max_tokens: 160,
      }),
    }),

  streamGatewayChat: async (
    body: { model: string; task: TaskType; prompt: string; token?: string },
    onDelta: (delta: string, ttftMs: number) => void
  ): Promise<{ totalMs: number; headers: Record<string, string> }> => {
    const t0 = performance.now();
    const resp = await fetch("/v1/chat/completions", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(body.token ? { Authorization: `Bearer ${body.token}` } : {}),
      },
      body: JSON.stringify({
        model: body.model,
        task: body.task,
        messages: [{ role: "user", content: body.prompt }],
        max_tokens: 160,
        stream: true,
      }),
    });
    if (!resp.ok) {
      let msg = `HTTP ${resp.status}`;
      try {
        const err = await resp.json();
        if (err?.detail) msg = String(err.detail);
      } catch {
        // ignore
      }
      throw new Error(msg);
    }
    const headers: Record<string, string> = {};
    for (const h of [
      "X-LocalFlow-Rule",
      "X-LocalFlow-Runtime",
      "X-LocalFlow-Mode",
      "X-LocalFlow-Fallback",
      "X-RateLimit-Limit",
      "X-RateLimit-Remaining",
    ]) {
      const val = resp.headers.get(h);
      if (val) headers[h] = val;
    }
    const reader = resp.body?.getReader();
    if (!reader) throw new Error("Streaming response body is unavailable.");
    const decoder = new TextDecoder();
    let buffer = "";
    let firstTokenMs: number | null = null;
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop() ?? "";
      for (const rawLine of lines) {
        const trimmed = rawLine.trim();
        if (!trimmed.startsWith("data:")) continue;
        const payload = trimmed.slice(5).trim();
        if (payload === "[DONE]") continue;
        try {
          const parsed = JSON.parse(payload) as {
            choices?: Array<{ delta?: { content?: string } }>;
          };
          const delta = parsed.choices?.[0]?.delta?.content;
          if (delta) {
            if (firstTokenMs === null) firstTokenMs = Math.round(performance.now() - t0);
            onDelta(delta, firstTokenMs);
          }
        } catch {
          // ignore malformed partial SSE chunk
        }
      }
    }
    return { totalMs: Math.round(performance.now() - t0), headers };
  },
};
