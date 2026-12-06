import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

const mockHardware = {
  profile_id: "host-live",
  label: "Live Host (Linux · Test CPU)",
  is_synthetic: false,
  probed_at: "2026-12-05T10:00:00Z",
  os_name: "Linux",
  os_version: "6.8",
  platform_machine: "x86_64",
  cpu: {
    model: "Test 12-Core CPU",
    architecture: "x86_64",
    physical_cores: 6,
    logical_cores: 12,
    max_clock_mhz: 4200,
    simd_features: ["avx2"],
    source: "detected",
  },
  memory: { total_ram_gb: 16, available_ram_gb: 11, unified_memory: false, source: "detected" },
  gpus: [],
  disk: { path: "/", total_gb: 500, free_gb: 250, source: "detected" },
  accelerators: ["cpu"],
  runtime_binaries: {},
  total_vram_gb: 0,
  vram_accuracy_note: "No dedicated GPU VRAM detected.",
  warnings: ["No discrete GPU driver detected."],
};

const mockCatalog = [
  {
    model_id: "llama-3.1-8b-instruct",
    name: "Llama 3.1 8B Instruct",
    provider: "Meta",
    parameters_b: 8.03,
    active_parameters_b: 8.03,
    is_moe: false,
    modalities: ["text"],
    tasks: ["chat", "coding"],
    max_context: 131072,
    license_id: "llama3.1",
    license_name: "Llama 3.1 Community License",
    license_url: "https://www.llama.com/llama3_1/license/",
    requires_license_acceptance: true,
    source_repo: "meta-llama/Llama-3.1-8B-Instruct",
    source_url: "https://huggingface.co/meta-llama/Llama-3.1-8B-Instruct",
    verified_source: "curated_offline",
    description: "Gated test model.",
    variants: [
      {
        quant: "Q4_K_M",
        format: "gguf",
        bits_per_weight: 4.85,
        estimated_file_gb: 4.92,
        supported_runtimes: ["ollama", "simulated"],
        quality_note: "Standard",
        speed_note: "Fast",
        sha256: null,
        download_url: null,
        ollama_tag: "llama3.1:8b",
      },
    ],
    tags: ["llama3.1"],
  },
];

describe("LocalFlow Cockpit UI", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const json = (data: unknown, status = 200) =>
          new Response(JSON.stringify(data), {
            status,
            headers: { "Content-Type": "application/json" },
          });
        if (url === "/health") {
          return json({
            status: "ok",
            service: "localflow-ai",
            version: "0.3.1",
            offline_mode: true,
            bind_host: "127.0.0.1",
          });
        }
        if (url === "/metrics") {
          return new Response("# TYPE localflow_host_cpu_percent gauge\nlocalflow_host_cpu_percent 12.0\n", {
            status: 200,
          });
        }
        if (url.includes("/api/v1/downloads/local-files")) return json([]);
        if (url.includes("/api/v1/settings")) {
          return json({
            offline_mode: true,
            allow_cloud_providers: false,
            active_profile_id: "host-live",
            require_gateway_auth_on_localhost: false,
            models_dir: ".localflow/models",
            is_loopback: true,
            host: "127.0.0.1",
            port: 8787,
          });
        }
        if (url.includes("/api/v1/hardware/profiles")) return json([mockHardware]);
        if (url.includes("/api/v1/hardware")) return json(mockHardware);
        if (url.includes("/api/v1/catalog")) return json(mockCatalog);
        if (url.includes("/api/v1/runtimes/custom")) return json([]);
        if (url.includes("/api/v1/runtimes")) {
          return json([
            {
              runtime_id: "simulated",
              display_name: "Simulated Runtime (Lab Mode)",
              adapter_kind: "deterministic_simulator",
              is_simulated: true,
              status: "online",
              endpoint: "localflow://simulated",
              binary_path: null,
              version: "sim-1.0.0",
              models: [],
              capabilities: {
                chat_completions: true,
                streaming: true,
                embeddings: true,
                structured_outputs: true,
                tool_calling: false,
                vision: false,
                model_pull: false,
                live_memory_metrics: true,
              },
              supported_quantizations: ["Q4_K_M"],
              notes: ["SIMULATED MODE"],
              last_checked: "2026-12-05T10:00:00Z",
              error: null,
            },
          ]);
        }
        if (url.includes("/api/v1/telemetry/history")) {
          return json([
            {
              captured_at: "2026-12-05T10:00:00Z",
              cpu_percent: 15,
              ram_used_gb: 5,
              ram_total_gb: 16,
              gpu_utilization_pct: null,
            },
          ]);
        }
        if (url.includes("/api/v1/telemetry")) {
          return json({
            captured_at: "2026-12-05T10:00:00Z",
            cpu_percent: { supported: true, value: 15, unit: "%", source: "detected", reason: null },
            ram_used_gb: { supported: true, value: 5, unit: "GiB", source: "detected", reason: null },
            ram_total_gb: { supported: true, value: 16, unit: "GiB", source: "detected", reason: null },
            disk_free_gb: { supported: true, value: 250, unit: "GiB", source: "detected", reason: null },
            gpu_utilization_pct: { supported: false, value: null, unit: "%", source: "unavailable", reason: "No GPU" },
            vram_used_mb: { supported: false, value: null, unit: "MB", source: "unavailable", reason: "No GPU" },
            vram_total_mb: { supported: false, value: null, unit: "MB", source: "unavailable", reason: "No GPU" },
            gateway_rps: 0,
            active_runtime_models: [],
          });
        }
        if (url.includes("/api/v1/gateway/stats")) {
          return json({
            total_requests: 2,
            real_requests: 0,
            simulated_requests: 2,
            blocked_requests: 0,
            error_requests: 0,
            p50_latency_ms: 42.1,
            p95_latency_ms: 85.4,
            rate_limit_rpm: 120,
            by_runtime: { simulated: 2 },
          });
        }
        if (url.includes("/api/v1/gateway/config")) {
          return json({
            bind_host: "127.0.0.1",
            port: 8787,
            is_loopback: true,
            lan_token_required: true,
            auth_token_count: 0,
            offline_mode: true,
            allow_cloud_providers: false,
            openai_base_url: "http://127.0.0.1:8787/v1",
          });
        }
        if (url.includes("/api/v1/routes/explain")) {
          return json({
            selected_rule_id: "rule_1",
            selected_rule_name: "Local Coding",
            selected_runtime: "simulated",
            selected_model: "qwen2.5-coder:7b-q4_k_m",
            used_fallback: true,
            is_simulated: true,
            blocked_reason: null,
            steps: [
              {
                rule_id: "rule_1",
                rule_name: "Local Coding",
                matched: true,
                reason: "Fell back to simulated.",
                target_runtime: "simulated",
                target_model: "qwen2.5-coder:7b-q4_k_m",
                runtime_online: true,
                used_fallback: true,
              },
            ],
          });
        }
        if (url.includes("/api/v1/downloads") && init?.method === "POST") {
          const parsed = JSON.parse(String(init.body || "{}"));
          if (!parsed.accepted_license_id) {
            return json({ detail: "License acceptance required." }, 422);
          }
          return json({
            job_id: "dl_test",
            model_id: parsed.model_id,
            quant: parsed.quant,
            runtime_id: parsed.runtime_id,
            destination_path: ".localflow/models/test",
            status: "completed",
            progress_pct: 100,
            downloaded_bytes: 65536,
            total_bytes: 65536,
            sha256_expected: "abc",
            sha256_actual: "abc",
            integrity_verified: true,
            license_accepted: parsed.accepted_license_id,
            is_simulated: true,
            created_at: "2026-12-05T10:00:00Z",
            updated_at: "2026-12-05T10:00:00Z",
            error: null,
          }, 201);
        }
        if (url.includes("/api/v1/advisor/recommend")) {
          return json({
            hardware_profile_id: "host-live",
            hardware_label: mockHardware.label,
            is_synthetic_hardware: false,
            methodology_notes: ["Advisory heuristic only."],
            recommendations: [
              {
                model_id: "phi-4-mini-instruct",
                model_name: "Phi-4 Mini Instruct (3.8B)",
                recommended_quant: "Q4_K_M",
                recommended_runtime: "ollama",
                fit_tier: "cpu_only_slow",
                overall_score: 54,
                confidence: "estimated_low",
                memory: {
                  weights_gb: 2.49,
                  kv_cache_gb: 1.0,
                  runtime_overhead_gb: 0.75,
                  total_estimated_gb: 4.24,
                  available_accelerator_gb: 0,
                  available_ram_gb: 11,
                  fits_in_vram: false,
                  fits_in_system_ram: true,
                },
                estimated_tps_range: "~12-18 tok/s",
                assumptions: ["FP16 KV cache"],
                uncertainty_warnings: ["CPU estimate only"],
                rationale: "Fits in RAM.",
                license_id: "mit",
                requires_license_acceptance: false,
              },
            ],
          });
        }
        return json([]);
      })
    );
  });

  it("renders cockpit overview and executes advisor, catalog license gate, and gateway explain", async () => {
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Local Operations Cockpit")).toBeInTheDocument();
    });
    expect(screen.getByText("v0.3.1")).toBeInTheDocument();
    expect(screen.getByText("OFFLINE MODE")).toBeInTheDocument();
    expect(screen.getByText("Unsupported on host")).toBeInTheDocument();
    expect(screen.getByLabelText("CPU Telemetry Sparkline")).toBeInTheDocument();
    expect(screen.getByLabelText("RAM Telemetry Sparkline")).toBeInTheDocument();

    const nav = screen.getByRole("navigation", { name: "Primary Navigation" });
    fireEvent.click(within(nav).getByRole("button", { name: /Fit Advisor/i }));
    expect(screen.getByLabelText("KV-Cache Precision")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Compute Fit/i }));

    await waitFor(() => {
      expect(screen.getByText("Phi-4 Mini Instruct (3.8B)")).toBeInTheDocument();
    });

    fireEvent.click(within(nav).getByRole("button", { name: /Catalog & Downloads/i }));
    await waitFor(() => {
      expect(screen.getByText("LICENSE GATE")).toBeInTheDocument();
    });
    expect(screen.getByText("Inspect Local .gguf File Header")).toBeInTheDocument();
    expect(screen.getByText("LAN mode confines to models_dir")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Import Custom Model/i })).toBeInTheDocument();
    expect(screen.getByText(/Local Disk Artifacts/i)).toBeInTheDocument();
    expect(screen.getByLabelText("Refresh disk artifacts")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Download Q4_K_M/i }));
    await waitFor(() => {
      expect(screen.getByText("License acceptance required.")).toBeInTheDocument();
    });

    fireEvent.click(within(nav).getByRole("button", { name: /Benchmark Lab/i }));
    expect(screen.getByRole("button", { name: /New Custom Suite/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Run Context Sweep/i })).toBeInTheDocument();

    fireEvent.click(within(nav).getByRole("button", { name: /Gateway & Routing/i }));
    expect(screen.getByText("P50 LATENCY")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Compare A vs B/i })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Explain Route Resolution/i }));
    await waitFor(() => {
      expect(screen.getByText(/FALLBACK USED/)).toBeInTheDocument();
    });

    fireEvent.click(within(nav).getByRole("button", { name: /Security & Matrix/i }));
    expect(screen.getByText("Live Security & Privacy Checks")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Inspect \/metrics/i })).toBeInTheDocument();
  });
});
