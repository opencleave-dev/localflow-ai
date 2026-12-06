export type FactSource = "detected" | "estimated" | "synthetic" | "unavailable";
export type TaskType = "coding" | "chat" | "reasoning" | "summarization" | "vision" | "embeddings";
export type LatencyPreference = "fastest" | "balanced" | "highest_quality";
export type PrivacyPreference = "strict_local" | "lan_allowed" | "cloud_optional";
export type FitTier =
  | "comfortable_vram"
  | "tight_vram"
  | "hybrid_offload"
  | "cpu_only_slow"
  | "incompatible";
export type KVQuantType = "FP16" | "Q8_0" | "Q4_0";
export type TokenScope = "inference" | "read" | "admin";
export type EvaluatorType = "contains_all" | "json_keys" | "regex_match" | "python_ast";

export interface CpuInfo {
  model: string;
  architecture: string;
  physical_cores: number | null;
  logical_cores: number;
  max_clock_mhz: number | null;
  simd_features: string[];
  source: FactSource;
}

export interface MemoryInfo {
  total_ram_gb: number;
  available_ram_gb: number;
  unified_memory: boolean;
  source: FactSource;
}

export interface DiskInfo {
  path: string;
  total_gb: number;
  free_gb: number;
  source: FactSource;
}

export interface GpuDevice {
  index: number;
  name: string;
  vendor: string;
  device_type: string;
  vram_total_mb: number | null;
  vram_free_mb: number | null;
  vram_source: FactSource;
  driver_version: string | null;
  compute_capability: string | null;
  backend_support: string[];
  notes: string[];
}

export interface HardwareProfile {
  profile_id: string;
  label: string;
  is_synthetic: boolean;
  probed_at: string;
  os_name: string;
  os_version: string;
  platform_machine: string;
  cpu: CpuInfo;
  memory: MemoryInfo;
  gpus: GpuDevice[];
  disk: DiskInfo;
  accelerators: string[];
  runtime_binaries: Record<string, string | null>;
  total_vram_gb: number;
  vram_accuracy_note: string;
  warnings: string[];
}

export interface RuntimeCapability {
  chat_completions: boolean;
  streaming: boolean;
  embeddings: boolean;
  structured_outputs: boolean;
  tool_calling: boolean;
  vision: boolean;
  model_pull: boolean;
  live_memory_metrics: boolean;
}

export interface DiscoveredModel {
  id: string;
  name: string;
  size_bytes: number | null;
  quantization: string | null;
  family: string | null;
  context_length: number | null;
  loaded: boolean;
  vram_used_mb: number | null;
}

export interface RuntimeStatus {
  runtime_id: string;
  display_name: string;
  adapter_kind: string;
  is_simulated: boolean;
  status: "online" | "offline" | "installed_stopped" | "error";
  endpoint: string;
  binary_path: string | null;
  version: string | null;
  models: DiscoveredModel[];
  capabilities: RuntimeCapability;
  supported_quantizations: string[];
  notes: string[];
  last_checked: string;
  error: string | null;
}

export interface QuantizationVariant {
  quant: string;
  format: string;
  bits_per_weight: number;
  estimated_file_gb: number;
  supported_runtimes: string[];
  quality_note: string;
  speed_note: string;
  sha256: string | null;
  download_url: string | null;
  ollama_tag: string | null;
}

export interface ModelCatalogEntry {
  model_id: string;
  name: string;
  provider: string;
  parameters_b: number;
  active_parameters_b: number | null;
  is_moe: boolean;
  modalities: string[];
  tasks: TaskType[];
  max_context: number;
  license_id: string;
  license_name: string;
  license_url: string;
  requires_license_acceptance: boolean;
  source_repo: string;
  source_url: string;
  verified_source: string;
  is_custom?: boolean;
  description: string;
  variants: QuantizationVariant[];
  tags: string[];
}

export interface FitRequest {
  profile_id?: string;
  task: TaskType;
  context_tokens: number;
  modality: "text" | "vision" | "embeddings";
  latency_preference: LatencyPreference;
  privacy_preference: PrivacyPreference;
  kv_quant?: KVQuantType;
}

export interface MemoryBreakdown {
  weights_gb: number;
  kv_cache_gb: number;
  runtime_overhead_gb: number;
  total_estimated_gb: number;
  available_accelerator_gb: number;
  available_ram_gb: number;
  fits_in_vram: boolean;
  fits_in_system_ram: boolean;
}

export interface FitRecommendation {
  model_id: string;
  model_name: string;
  recommended_quant: string;
  recommended_runtime: string;
  fit_tier: FitTier;
  overall_score: number;
  confidence: "estimated_high" | "estimated_medium" | "estimated_low";
  memory: MemoryBreakdown;
  estimated_tps_range: string;
  assumptions: string[];
  uncertainty_warnings: string[];
  rationale: string;
  license_id: string;
  requires_license_acceptance: boolean;
}

export interface FitResponse {
  hardware_profile_id: string;
  hardware_label: string;
  is_synthetic_hardware: boolean;
  recommendations: FitRecommendation[];
  methodology_notes: string[];
}

export interface DownloadJob {
  job_id: string;
  model_id: string;
  quant: string;
  runtime_id: string;
  destination_path: string;
  status: "queued" | "downloading" | "verifying" | "completed" | "cancelled" | "failed";
  progress_pct: number;
  downloaded_bytes: number;
  total_bytes: number;
  sha256_expected: string | null;
  sha256_actual: string | null;
  integrity_verified: boolean;
  license_accepted: string;
  is_simulated: boolean;
  created_at: string;
  updated_at: string;
  error: string | null;
  shard_count?: number;
  mmproj_downloaded?: boolean;
}

export interface BenchmarkSuiteInfo {
  suite_id: string;
  name: string;
  task: TaskType;
  description: string;
  case_count: number;
  evaluation_method: string;
  is_custom?: boolean;
  evaluator_type?: EvaluatorType | null;
}

export interface BenchmarkCaseResult {
  case_id: string;
  prompt_label: string;
  ttft_ms: number;
  tokens_per_sec: number;
  prompt_tokens_per_sec: number | null;
  load_time_ms: number;
  total_duration_ms: number;
  prompt_tokens: number;
  completion_tokens: number;
  quality_score: number;
  quality_passed: boolean;
  quality_notes: string;
}

export interface BenchmarkRun {
  run_id: string;
  created_at: string;
  run_mode: "real" | "simulated";
  runtime_id: string;
  model_id: string;
  quant: string;
  suite_id: string;
  context_tokens: number;
  hardware_profile_id: string;
  hardware_label: string;
  avg_ttft_ms: number;
  avg_tps: number;
  avg_prompt_tps: number | null;
  avg_load_time_ms: number;
  peak_ram_mb: number | null;
  peak_vram_mb: number | null;
  memory_supported: boolean;
  quality_score: number;
  cases: BenchmarkCaseResult[];
  notes: string[];
}

export interface BenchmarkComparison {
  runs: BenchmarkRun[];
  fastest_tps_run_id: string | null;
  lowest_ttft_run_id: string | null;
  highest_quality_run_id: string | null;
  contains_mixed_modes: boolean;
  warning: string | null;
}

export interface MetricValue {
  supported: boolean;
  value: number | null;
  unit: string;
  source: FactSource;
  reason: string | null;
}

export interface TelemetrySnapshot {
  captured_at: string;
  cpu_percent: MetricValue;
  ram_used_gb: MetricValue;
  ram_total_gb: MetricValue;
  disk_free_gb: MetricValue;
  gpu_utilization_pct: MetricValue;
  vram_used_mb: MetricValue;
  vram_total_mb: MetricValue;
  gateway_rps: number;
  active_runtime_models: Array<{
    runtime_id: string;
    is_simulated: boolean;
    model_id: string;
    vram_used_mb: number | null;
  }>;
}

export interface RoutingRule {
  rule_id: string;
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
  created_at: string;
}

export interface RouteExplainStep {
  rule_id: string;
  rule_name: string;
  matched: boolean;
  reason: string;
  target_runtime: string;
  target_model: string;
  runtime_online: boolean;
  used_fallback: boolean;
}

export interface RouteExplainResponse {
  selected_rule_id: string | null;
  selected_rule_name: string | null;
  selected_runtime: string | null;
  selected_model: string | null;
  used_fallback: boolean;
  is_simulated: boolean;
  blocked_reason: string | null;
  steps: RouteExplainStep[];
}

export interface GatewayConfigPublic {
  bind_host: string;
  port: number;
  is_loopback: boolean;
  lan_token_required: boolean;
  auth_token_count: number;
  offline_mode: boolean;
  allow_cloud_providers: boolean;
  openai_base_url: string;
}

export interface GatewayTokenPublic {
  token_id: string;
  label: string;
  prefix: string;
  scope: TokenScope;
  created_at: string;
  last_used_at: string | null;
}

export interface GatewayTokenCreated extends GatewayTokenPublic {
  plaintext_token: string;
}

export interface GatewayLogEntry {
  log_id: string;
  timestamp: string;
  endpoint: string;
  rule_id: string | null;
  runtime_id: string | null;
  model_id: string | null;
  run_mode: "real" | "simulated" | "blocked";
  status_code: number;
  latency_ms: number;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  privacy_note: string;
}

export interface AppSettings {
  offline_mode: boolean;
  allow_cloud_providers: boolean;
  active_profile_id: string;
  require_gateway_auth_on_localhost: boolean;
  models_dir: string;
  is_loopback: boolean;
  host: string;
  port: number;
}

export interface CustomRuntimeConfig {
  runtime_id: string;
  display_name: string;
  endpoint: string;
  supported_quantizations: string[];
  created_at: string;
}

export interface GGUFInspectResponse {
  file_path: string;
  file_size_bytes: number;
  sha256: string;
  magic: string;
  version: number;
  tensor_count: number;
  metadata_kv_count: number;
  valid_gguf: boolean;
  architecture?: string | null;
  model_name?: string | null;
  context_length?: number | null;
  quantization?: string | null;
}

export interface CustomModelCreate {
  model_id: string;
  name: string;
  provider?: string;
  parameters_b: number;
  max_context?: number;
  license_id: string;
  license_name: string;
  license_url: string;
  requires_license_acceptance?: boolean;
  source_repo: string;
  description: string;
  quant?: string;
  estimated_file_gb: number;
  supported_runtimes?: string[];
  download_url?: string | null;
}

export interface LocalArtifactInfo {
  filename: string;
  relative_path: string;
  size_bytes: number;
  modified_at: string;
  artifact_kind: "gguf" | "sim_manifest" | "mmproj" | "other";
}

export interface GatewayArenaCandidate {
  runtime_id: string;
  model_id: string;
}

export interface GatewayArenaResult {
  runtime_id: string;
  model_id: string;
  run_mode: "real" | "simulated" | "error";
  content: string;
  ttft_ms: number | null;
  tokens_per_sec: number | null;
  total_duration_ms: number | null;
  error: string | null;
}

export interface TelemetryHistoryPoint {
  captured_at: string;
  cpu_percent: number;
  ram_used_gb: number;
  ram_total_gb: number;
  gpu_utilization_pct: number | null;
}

export interface GatewayStats {
  total_requests: number;
  real_requests: number;
  simulated_requests: number;
  blocked_requests: number;
  error_requests: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  rate_limit_rpm: number;
  by_runtime: Record<string, number>;
}
