"""Typed Pydantic v2 schemas for LocalFlow AI v1 API and domain services."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

FactSource = Literal["detected", "estimated", "synthetic", "unavailable"]
TaskType = Literal["coding", "chat", "reasoning", "summarization", "vision", "embeddings"]
LatencyPreference = Literal["fastest", "balanced", "highest_quality"]
PrivacyPreference = Literal["strict_local", "lan_allowed", "cloud_optional"]
FitTier = Literal[
    "comfortable_vram",
    "tight_vram",
    "hybrid_offload",
    "cpu_only_slow",
    "incompatible",
]
ConfidenceLevel = Literal["estimated_high", "estimated_medium", "estimated_low"]
RunMode = Literal["real", "simulated"]
KVQuantType = Literal["FP16", "Q8_0", "Q4_0"]
TokenScope = Literal["inference", "read", "admin"]
EvaluatorType = Literal["contains_all", "json_keys", "regex_match", "python_ast"]


class CpuInfo(BaseModel):
    model: str
    architecture: str
    physical_cores: int | None = None
    logical_cores: int
    max_clock_mhz: float | None = None
    simd_features: list[str] = Field(default_factory=list)
    source: FactSource = "detected"


class MemoryInfo(BaseModel):
    total_ram_gb: float
    available_ram_gb: float
    unified_memory: bool = False
    source: FactSource = "detected"


class DiskInfo(BaseModel):
    path: str
    total_gb: float
    free_gb: float
    source: FactSource = "detected"


class GpuDevice(BaseModel):
    index: int
    name: str
    vendor: Literal["nvidia", "amd", "intel", "apple", "unknown"] = "unknown"
    device_type: Literal["discrete", "integrated", "unified", "unknown"] = "unknown"
    vram_total_mb: int | None = None
    vram_free_mb: int | None = None
    vram_source: FactSource = "unavailable"
    driver_version: str | None = None
    compute_capability: str | None = None
    backend_support: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class HardwareProfile(BaseModel):
    profile_id: str
    label: str
    is_synthetic: bool = False
    probed_at: datetime
    os_name: str
    os_version: str
    platform_machine: str
    cpu: CpuInfo
    memory: MemoryInfo
    gpus: list[GpuDevice] = Field(default_factory=list)
    disk: DiskInfo
    accelerators: list[str] = Field(default_factory=list)
    runtime_binaries: dict[str, str | None] = Field(default_factory=dict)
    total_vram_gb: float = 0.0
    vram_accuracy_note: str
    warnings: list[str] = Field(default_factory=list)


class RuntimeCapability(BaseModel):
    chat_completions: bool = True
    streaming: bool = True
    embeddings: bool = False
    structured_outputs: bool = False
    tool_calling: bool = False
    vision: bool = False
    model_pull: bool = False
    live_memory_metrics: bool = False


class DiscoveredModel(BaseModel):
    id: str
    name: str
    size_bytes: int | None = None
    quantization: str | None = None
    family: str | None = None
    context_length: int | None = None
    loaded: bool = False
    vram_used_mb: float | None = None


class RuntimeStatus(BaseModel):
    runtime_id: str
    display_name: str
    adapter_kind: str
    is_simulated: bool = False
    status: Literal["online", "offline", "installed_stopped", "error"]
    endpoint: str
    binary_path: str | None = None
    version: str | None = None
    models: list[DiscoveredModel] = Field(default_factory=list)
    capabilities: RuntimeCapability
    supported_quantizations: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    last_checked: datetime
    error: str | None = None


class QuantizationVariant(BaseModel):
    quant: str
    format: Literal["gguf", "safetensors", "mlx", "ollama"]
    bits_per_weight: float
    estimated_file_gb: float
    supported_runtimes: list[str]
    quality_note: str
    speed_note: str
    sha256: str | None = None
    download_url: str | None = None
    ollama_tag: str | None = None
    extra_urls: list[str] = Field(default_factory=list)
    mmproj_url: str | None = None


class ModelCatalogEntry(BaseModel):
    model_id: str
    name: str
    provider: str
    parameters_b: float
    active_parameters_b: float | None = None
    is_moe: bool = False
    modalities: list[str]
    tasks: list[TaskType]
    max_context: int
    license_id: str
    license_name: str
    license_url: str
    requires_license_acceptance: bool = True
    source_repo: str
    source_url: str
    verified_source: Literal["curated_offline", "huggingface_api", "user_custom"] = "curated_offline"
    is_custom: bool = False
    description: str
    kv_layers: int
    kv_heads: int
    head_dim: int
    variants: list[QuantizationVariant]
    tags: list[str] = Field(default_factory=list)


class FitRequest(BaseModel):
    profile_id: str | None = None
    task: TaskType = "coding"
    context_tokens: int = Field(default=8192, ge=512, le=131072)
    modality: Literal["text", "vision", "embeddings"] = "text"
    latency_preference: LatencyPreference = "balanced"
    privacy_preference: PrivacyPreference = "strict_local"
    kv_quant: KVQuantType = "FP16"


class MemoryBreakdown(BaseModel):
    weights_gb: float
    kv_cache_gb: float
    runtime_overhead_gb: float
    total_estimated_gb: float
    available_accelerator_gb: float
    available_ram_gb: float
    fits_in_vram: bool
    fits_in_system_ram: bool


class FitRecommendation(BaseModel):
    model_id: str
    model_name: str
    recommended_quant: str
    recommended_runtime: str
    fit_tier: FitTier
    overall_score: float
    confidence: ConfidenceLevel
    memory: MemoryBreakdown
    estimated_tps_range: str
    assumptions: list[str]
    uncertainty_warnings: list[str]
    rationale: str
    license_id: str
    requires_license_acceptance: bool


class FitResponse(BaseModel):
    hardware_profile_id: str
    hardware_label: str
    is_synthetic_hardware: bool
    request: FitRequest
    recommendations: list[FitRecommendation]
    methodology_notes: list[str]


class DownloadRequest(BaseModel):
    model_id: str
    quant: str
    runtime_id: str
    destination_dir: str
    accepted_license_id: str | None = None
    simulate: bool = False
    extra_urls: list[str] = Field(default_factory=list)
    mmproj_url: str | None = None


class DownloadJob(BaseModel):
    job_id: str
    model_id: str
    quant: str
    runtime_id: str
    destination_path: str
    status: Literal["queued", "downloading", "verifying", "completed", "cancelled", "failed"]
    progress_pct: float = 0.0
    downloaded_bytes: int = 0
    total_bytes: int = 0
    sha256_expected: str | None = None
    sha256_actual: str | None = None
    integrity_verified: bool = False
    license_accepted: str
    is_simulated: bool = False
    created_at: datetime
    updated_at: datetime
    error: str | None = None
    shard_count: int = 1
    mmproj_downloaded: bool = False


class BenchmarkSuiteInfo(BaseModel):
    suite_id: str
    name: str
    task: TaskType
    description: str
    case_count: int
    evaluation_method: str
    is_custom: bool = False
    evaluator_type: EvaluatorType | None = None


class CustomBenchmarkSuiteCreate(BaseModel):
    suite_id: str = Field(min_length=3, max_length=48, pattern=r"^[a-z0-9_-]+$")
    name: str = Field(min_length=3, max_length=80)
    task: TaskType = "coding"
    description: str = Field(min_length=4, max_length=240)
    prompt: str = Field(min_length=8, max_length=2000)
    evaluator_type: EvaluatorType = "contains_all"
    evaluator_arg: str = Field(default="", max_length=400)


class CustomBenchmarkSuite(CustomBenchmarkSuiteCreate):
    created_at: datetime


class BenchmarkRunRequest(BaseModel):
    runtime_id: str
    model_id: str
    quant: str = "Q4_K_M"
    suite_id: str = "coding_python_algo"
    context_tokens: int = Field(default=4096, ge=512, le=131072)
    hardware_profile_id: str | None = None
    max_tokens: int = Field(default=192, ge=16, le=2048)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)


class BenchmarkCaseResult(BaseModel):
    case_id: str
    prompt_label: str
    ttft_ms: float
    tokens_per_sec: float
    prompt_tokens_per_sec: float | None = None
    load_time_ms: float
    total_duration_ms: float
    prompt_tokens: int
    completion_tokens: int
    quality_score: float
    quality_passed: bool
    quality_notes: str


class BenchmarkRun(BaseModel):
    run_id: str
    created_at: datetime
    run_mode: RunMode
    runtime_id: str
    model_id: str
    quant: str
    suite_id: str
    context_tokens: int
    hardware_profile_id: str
    hardware_label: str
    avg_ttft_ms: float
    avg_tps: float
    avg_prompt_tps: float | None = None
    avg_load_time_ms: float
    peak_ram_mb: float | None = None
    peak_vram_mb: float | None = None
    memory_supported: bool
    quality_score: float
    cases: list[BenchmarkCaseResult]
    notes: list[str] = Field(default_factory=list)


class BenchmarkComparison(BaseModel):
    runs: list[BenchmarkRun]
    fastest_tps_run_id: str | None = None
    lowest_ttft_run_id: str | None = None
    highest_quality_run_id: str | None = None
    contains_mixed_modes: bool = False
    warning: str | None = None


class MetricValue(BaseModel):
    supported: bool
    value: float | None = None
    unit: str
    source: FactSource
    reason: str | None = None


class TelemetrySnapshot(BaseModel):
    captured_at: datetime
    cpu_percent: MetricValue
    ram_used_gb: MetricValue
    ram_total_gb: MetricValue
    disk_free_gb: MetricValue
    gpu_utilization_pct: MetricValue
    vram_used_mb: MetricValue
    vram_total_mb: MetricValue
    gateway_rps: float
    active_runtime_models: list[dict[str, Any]] = Field(default_factory=list)


class RoutingRuleCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    priority: int = Field(default=100, ge=1, le=1000)
    enabled: bool = True
    task: TaskType | Literal["any"] = "any"
    modality: Literal["text", "vision", "embeddings", "any"] = "any"
    max_context: int = Field(default=32768, ge=512, le=262144)
    latency_preference: LatencyPreference | Literal["any"] = "any"
    privacy_mode: PrivacyPreference = "strict_local"
    target_runtime: str
    target_model: str
    fallback_runtime: str | None = None
    fallback_model: str | None = None


class RoutingRule(RoutingRuleCreate):
    rule_id: str
    created_at: datetime


class RouteExplainRequest(BaseModel):
    task: TaskType = "coding"
    modality: Literal["text", "vision", "embeddings"] = "text"
    context_tokens: int = Field(default=4096, ge=1, le=262144)
    latency_preference: LatencyPreference = "balanced"
    privacy_mode: PrivacyPreference = "strict_local"
    requested_model: str | None = None


class RouteExplainStep(BaseModel):
    rule_id: str
    rule_name: str
    matched: bool
    reason: str
    target_runtime: str
    target_model: str
    runtime_online: bool
    used_fallback: bool = False


class RouteExplainResponse(BaseModel):
    selected_rule_id: str | None = None
    selected_rule_name: str | None = None
    selected_runtime: str | None = None
    selected_model: str | None = None
    used_fallback: bool = False
    is_simulated: bool = False
    blocked_reason: str | None = None
    steps: list[RouteExplainStep]


class GatewayTokenCreate(BaseModel):
    label: str = Field(min_length=2, max_length=60)
    scope: TokenScope = "inference"


class GatewayTokenPublic(BaseModel):
    token_id: str
    label: str
    prefix: str
    scope: TokenScope = "inference"
    created_at: datetime
    last_used_at: datetime | None = None


class GatewayTokenCreated(GatewayTokenPublic):
    plaintext_token: str


class GatewayLogEntry(BaseModel):
    log_id: str
    timestamp: datetime
    endpoint: str
    rule_id: str | None = None
    runtime_id: str | None = None
    model_id: str | None = None
    run_mode: RunMode | Literal["blocked"]
    status_code: int
    latency_ms: float
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    privacy_note: str = "prompt_content_not_stored"


class GatewayConfigPublic(BaseModel):
    bind_host: str
    port: int
    is_loopback: bool
    lan_token_required: bool
    auth_token_count: int
    offline_mode: bool
    allow_cloud_providers: bool
    openai_base_url: str


class SettingsUpdateRequest(BaseModel):
    offline_mode: bool | None = None
    allow_cloud_providers: bool | None = None
    active_profile_id: str | None = None


class CustomRuntimeCreate(BaseModel):
    runtime_id: str = Field(min_length=2, max_length=32, pattern=r"^[a-z0-9_-]+$")
    display_name: str = Field(min_length=2, max_length=64)
    endpoint: str = Field(min_length=8, max_length=256)
    supported_quantizations: list[str] = Field(default_factory=lambda: ["Q4_K_M", "Q8_0", "FP16"])


class CustomRuntimeConfig(CustomRuntimeCreate):
    created_at: datetime


class GGUFInspectRequest(BaseModel):
    file_path: str = Field(min_length=1, max_length=512)


class GGUFInspectResponse(BaseModel):
    file_path: str
    file_size_bytes: int
    sha256: str
    magic: str
    version: int
    tensor_count: int
    metadata_kv_count: int
    valid_gguf: bool
    architecture: str | None = None
    model_name: str | None = None
    context_length: int | None = None
    quantization: str | None = None


class TelemetryHistoryPoint(BaseModel):
    captured_at: datetime
    cpu_percent: float
    ram_used_gb: float
    ram_total_gb: float
    gpu_utilization_pct: float | None = None


class GatewayStats(BaseModel):
    total_requests: int
    real_requests: int
    simulated_requests: int
    blocked_requests: int
    error_requests: int
    p50_latency_ms: float
    p95_latency_ms: float
    rate_limit_rpm: int
    by_runtime: dict[str, int] = Field(default_factory=dict)


def _default_tasks() -> list[TaskType]:
    return ["chat", "coding"]


class CustomModelCreate(BaseModel):
    model_id: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9._-]+$")
    name: str = Field(min_length=2, max_length=100)
    provider: str = Field(default="Hugging Face / Custom", min_length=2, max_length=64)
    parameters_b: float = Field(gt=0.05, le=2000.0)
    modalities: list[str] = Field(default_factory=lambda: ["text"])
    tasks: list[TaskType] = Field(default_factory=_default_tasks)
    max_context: int = Field(default=32768, ge=512, le=1048576)
    license_id: str = Field(min_length=2, max_length=64)
    license_name: str = Field(min_length=2, max_length=120)
    license_url: str = Field(min_length=8, max_length=256)
    requires_license_acceptance: bool = False
    source_repo: str = Field(min_length=2, max_length=160)
    description: str = Field(min_length=4, max_length=400)
    kv_layers: int = Field(default=32, ge=1, le=256)
    kv_heads: int = Field(default=8, ge=1, le=128)
    head_dim: int = Field(default=128, ge=16, le=512)
    quant: str = Field(default="Q4_K_M", min_length=2, max_length=32)
    estimated_file_gb: float = Field(gt=0.05, le=2000.0)
    supported_runtimes: list[str] = Field(default_factory=lambda: ["ollama", "llamacpp", "simulated"])
    download_url: str | None = None
    extra_urls: list[str] = Field(default_factory=list)
    mmproj_url: str | None = None
    sha256: str | None = None


class LocalArtifactInfo(BaseModel):
    filename: str
    relative_path: str
    size_bytes: int
    modified_at: datetime
    artifact_kind: Literal["gguf", "sim_manifest", "mmproj", "other"]


class BenchmarkSweepRequest(BaseModel):
    runtime_id: str
    model_id: str
    quant: str = "Q4_K_M"
    suite_id: str = "coding_python_algo"
    contexts: list[int] = Field(default_factory=lambda: [4096, 8192, 16384], min_length=1, max_length=6)
    hardware_profile_id: str | None = None


class GatewayArenaCandidate(BaseModel):
    runtime_id: str
    model_id: str


class GatewayArenaRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=16000)
    candidates: list[GatewayArenaCandidate] = Field(min_length=2, max_length=4)
    max_tokens: int = Field(default=160, ge=16, le=4096)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)


class GatewayArenaResult(BaseModel):
    runtime_id: str
    model_id: str
    run_mode: RunMode | Literal["error"]
    content: str
    ttft_ms: float | None = None
    tokens_per_sec: float | None = None
    total_duration_ms: float | None = None
    error: str | None = None
