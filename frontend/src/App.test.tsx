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

describe("LocalFlow Cockpit UI", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        const json = (data: unknown) =>
          new Response(JSON.stringify(data), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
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

  it("renders cockpit overview and runs fit advisor workflow", async () => {
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Local Operations Cockpit")).toBeInTheDocument();
    });
    expect(screen.getByText("OFFLINE MODE")).toBeInTheDocument();
    expect(screen.getByText("Unsupported on host")).toBeInTheDocument();

    const nav = screen.getByRole("navigation", { name: "Primary Navigation" });
    fireEvent.click(within(nav).getByRole("button", { name: /Fit Advisor/i }));
    fireEvent.click(screen.getByRole("button", { name: /Compute Fit/i }));

    await waitFor(() => {
      expect(screen.getByText("Phi-4 Mini Instruct (3.8B)")).toBeInTheDocument();
    });

    fireEvent.click(within(nav).getByRole("button", { name: /Security & Matrix/i }));
    expect(screen.getByText("Live Security & Privacy Checks")).toBeInTheDocument();
  });
});
