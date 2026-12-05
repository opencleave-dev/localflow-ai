import type {
  AppSettings,
  BenchmarkComparison,
  BenchmarkRun,
  BenchmarkSuiteInfo,
  DownloadJob,
  FitRequest,
  FitResponse,
  GatewayConfigPublic,
  GatewayLogEntry,
  GatewayTokenCreated,
  GatewayTokenPublic,
  HardwareProfile,
  LatencyPreference,
  ModelCatalogEntry,
  PrivacyPreference,
  RouteExplainResponse,
  RoutingRule,
  RuntimeStatus,
  TaskType,
  TelemetrySnapshot,
} from "./types";

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    ...init,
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

  getTelemetry: () => request<TelemetrySnapshot>("/api/v1/telemetry"),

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
  createToken: (label: string) =>
    request<GatewayTokenCreated>("/api/v1/gateway/tokens", {
      method: "POST",
      body: JSON.stringify({ label }),
    }),
  revokeToken: (tokenId: string) =>
    request<void>(`/api/v1/gateway/tokens/${encodeURIComponent(tokenId)}`, { method: "DELETE" }),
  listGatewayLogs: () => request<GatewayLogEntry[]>("/api/v1/gateway/logs"),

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
};
