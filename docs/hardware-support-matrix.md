# Hardware Support Matrix

LocalFlow AI distinguishes directly measured host facts from heuristics and unsupported platform counters.

| Platform / Accelerator | CPU & RAM Detection | GPU Device Detection | VRAM Provenance | Live GPU Util / VRAM Telemetry | Recommended Runtimes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Linux x86_64 + NVIDIA CUDA (`nvidia-smi`)** | Detected (`/proc/cpuinfo`, `psutil`) | Detected (`nvidia-smi` multi-GPU supported) | **Detected** (exact MB total & free) | **Supported** via `nvidia-smi` | Ollama, llama.cpp (CUDA), vLLM |
| **Linux x86_64 + AMD ROCm (`rocm-smi`)** | Detected (`/proc/cpuinfo`, `psutil`) | Detected (`rocm-smi --json` card series) | **Detected** (exact VRAM bytes total & used) | **Supported** via `rocm-smi` | Ollama (ROCm), llama.cpp (ROCm/HIP), vLLM |
| **Windows 10/11 + NVIDIA CUDA (`nvidia-smi`)** | Detected (`winreg`, `psutil`) | Detected (`nvidia-smi` or WMI fallback) | **Detected** via `nvidia-smi`; **Estimated** via WMI if driver CLI missing | **Supported** when `nvidia-smi` available | Ollama, llama.cpp (CUDA/Vulkan), LM Studio |
| **Windows + Intel Iris Xe / AMD Integrated** | Detected (`winreg`, `psutil`) | Detected (`Win32_VideoController`) | **Unavailable** (integrated GPU shares system RAM; WMI `AdapterRAM` ignored as VRAM) | **Unsupported** (reported honestly as `supported=false`) | llama.cpp (CPU/Vulkan), Ollama |
| **macOS Apple Silicon (M1–M4)** | Detected (`sysctl`, `psutil`) | Detected (unified memory device) | **Estimated** (~75% of unified RAM heuristic) | **Unsupported** (no non-privileged NVML equivalent) | `mlx_lm.server`, Ollama, LM Studio, llama.cpp (Metal) |
| **Linux / Windows CPU-only** | Detected (`psutil`) | None detected | **Unavailable** (`0.0 GiB` accelerator VRAM) | **Unsupported** | llama.cpp (CPU), Ollama (CPU), Simulated Lab |
| **Synthetic Lab Profiles (CI & GPU-less)** | Synthetic | Synthetic (RTX 4070 12G, Dual RTX 3090 48G, RX 7900 XTX 24G, M3 Max 64G, Edge 4G) | **Synthetic** | Disabled (`supported=false`) | Simulated Runtime (explicitly badged) |

## Multi-GPU Notes

- When multiple discrete GPUs are returned by `nvidia-smi`, LocalFlow sums detected VRAM across devices for capacity checks and lowers Fit Advisor confidence to `estimated_medium` while warning about tensor-split / PCIe communication overhead.
