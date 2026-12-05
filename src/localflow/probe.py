"""Hardware probe and synthetic lab hardware profiles for LocalFlow AI.

Clearly separates directly detected host facts from estimated values and synthetic
reference profiles so developers never confuse estimates with guarantees.
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import psutil

from localflow.schemas import (
    CpuInfo,
    DiskInfo,
    GpuDevice,
    HardwareProfile,
    MemoryInfo,
)

CommandRunner = Callable[[list[str]], tuple[int, str]]


def _default_runner(cmd: list[str]) -> tuple[int, str]:
    try:
        completed = subprocess.run(  # noqa: S603
            cmd,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        return completed.returncode, completed.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""


def _parse_nvidia_smi(output: str) -> list[GpuDevice]:
    gpus: list[GpuDevice] = []
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 5:
            continue
        try:
            idx = int(parts[0])
            name = parts[1]
            vram_total = int(float(parts[2]))
            vram_free = int(float(parts[3]))
            driver = parts[4] or None
            compute_cap = parts[5] if len(parts) > 5 and parts[5] else None
        except ValueError:
            continue
        gpus.append(
            GpuDevice(
                index=idx,
                name=name,
                vendor="nvidia",
                device_type="discrete",
                vram_total_mb=vram_total,
                vram_free_mb=vram_free,
                vram_source="detected",
                driver_version=driver,
                compute_capability=compute_cap,
                backend_support=["cuda", "vulkan"],
                notes=["Detected via nvidia-smi NVML query."],
            )
        )
    return gpus


def _parse_rocm_smi(output: str) -> list[GpuDevice]:
    if not output:
        return []
    try:
        parsed = json.loads(output)
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, dict):
        return []
    gpus: list[GpuDevice] = []
    for idx, (card_key, card_data) in enumerate(sorted(parsed.items())):
        if not isinstance(card_data, dict):
            continue
        series = str(card_data.get("Card Series") or "").strip()
        model = str(card_data.get("Card Model") or "").strip()
        name = series if series and series != "N/A" else f"AMD ROCm GPU ({model or card_key})"
        gfx = str(card_data.get("GFX Version") or "").strip() or None
        raw_total = card_data.get("VRAM Total Memory (B)")
        raw_used = card_data.get("VRAM Total Used Memory (B)")
        vram_total_mb: int | None = None
        vram_free_mb: int | None = None
        vram_source: str = "unavailable"
        try:
            if raw_total is not None:
                vram_total_mb = int(int(str(raw_total)) // (1024 * 1024))
                vram_source = "detected"
                if raw_used is not None:
                    used_mb = int(int(str(raw_used)) // (1024 * 1024))
                    vram_free_mb = max(0, vram_total_mb - used_mb)
        except ValueError:
            pass
        gpus.append(
            GpuDevice(
                index=idx,
                name=name,
                vendor="amd",
                device_type="discrete",
                vram_total_mb=vram_total_mb,
                vram_free_mb=vram_free_mb,
                vram_source=vram_source,  # type: ignore[arg-type]
                compute_capability=gfx,
                backend_support=["rocm", "vulkan"],
                notes=["Detected via AMD rocm-smi query."],
            )
        )
    return gpus


def _parse_windows_video_controllers(output: str) -> list[GpuDevice]:
    if not output:
        return []
    try:
        parsed = json.loads(output)
    except json.JSONDecodeError:
        return []
    items = parsed if isinstance(parsed, list) else [parsed]
    gpus: list[GpuDevice] = []
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        name = str(item.get("Name") or "Unknown GPU").strip()
        driver = str(item.get("DriverVersion") or "").strip() or None
        raw_ram = item.get("AdapterRAM")
        lower_name = name.lower()

        vendor: str = "unknown"
        if "nvidia" in lower_name:
            vendor = "nvidia"
        elif "amd" in lower_name or "radeon" in lower_name:
            vendor = "amd"
        elif "intel" in lower_name:
            vendor = "intel"

        is_integrated = any(
            token in lower_name
            for token in ("iris", "uhd graphics", "hd graphics", "radeon graphics", "vega")
        )
        device_type = "integrated" if is_integrated else ("discrete" if vendor != "unknown" else "unknown")

        vram_total_mb: int | None = None
        vram_source = "unavailable"
        notes: list[str] = ["Detected via Windows CIM Win32_VideoController."]

        if is_integrated:
            notes.append("Integrated GPU shares system RAM; Windows WMI AdapterRAM is not dedicated VRAM.")
        elif isinstance(raw_ram, (int, float)) and raw_ram > 0:
            mb = int(raw_ram // (1024 * 1024))
            # WMI AdapterRAM is a 32-bit unsigned int capped below 4096 MB on many cards.
            if mb >= 4095:
                notes.append(
                    "WMI AdapterRAM caps near 4 GiB; install vendor driver CLI "
                    "(nvidia-smi/rocm-smi) for exact VRAM."
                )
                vram_total_mb = mb
                vram_source = "estimated"
            else:
                vram_total_mb = mb
                vram_source = "estimated"
                notes.append("VRAM figure comes from WMI AdapterRAM; driver query preferred.")

        backend_support: list[str] = []
        if vendor == "nvidia":
            backend_support = ["vulkan", "directml"]
            notes.append("nvidia-smi not found; CUDA availability unverified.")
        elif vendor == "amd":
            backend_support = ["vulkan", "directml"]
        elif vendor == "intel":
            backend_support = ["directml", "openvino", "vulkan"]

        gpus.append(
            GpuDevice(
                index=idx,
                name=name,
                vendor=vendor,  # type: ignore[arg-type]
                device_type=device_type,  # type: ignore[arg-type]
                vram_total_mb=vram_total_mb,
                vram_free_mb=None,
                vram_source=vram_source,  # type: ignore[arg-type]
                driver_version=driver,
                backend_support=backend_support,
                notes=notes,
            )
        )
    return gpus


def _detect_runtime_binaries() -> dict[str, str | None]:
    candidates: dict[str, list[str]] = {
        "ollama": ["ollama"],
        "llama_server": ["llama-server", "llama-server.exe"],
        "llama_cli": ["llama-cli", "llama-cli.exe"],
        "lmstudio": ["lms"],
        "vllm": ["vllm"],
        "mlx_lm": ["mlx_lm.server"],
    }
    found: dict[str, str | None] = {}
    local_app_data = os.environ.get("LOCALAPPDATA", "")
    extra_paths = {
        "ollama": [
            Path(local_app_data) / "Programs" / "Ollama" / "ollama.exe" if local_app_data else None,
            Path("/usr/local/bin/ollama"),
        ],
    }
    for key, names in candidates.items():
        located: str | None = None
        for name in names:
            which_path = shutil.which(name)
            if which_path:
                located = which_path
                break
        if not located:
            for candidate_path in extra_paths.get(key, []):
                if candidate_path and candidate_path.exists():
                    located = str(candidate_path)
                    break
        found[key] = located
    return found


def _detect_cpu_model(sys_name: str, runner: CommandRunner) -> str:
    if sys_name == "Windows":
        if sys.platform == "win32":
            try:
                import winreg

                with winreg.OpenKey(
                    winreg.HKEY_LOCAL_MACHINE,
                    r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
                ) as key:
                    val, _ = winreg.QueryValueEx(key, "ProcessorNameString")
                    if isinstance(val, str) and val.strip():
                        return val.strip()
            except OSError:
                pass
        code, out = runner(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "(Get-CimInstance Win32_Processor | Select-Object -First 1 -ExpandProperty Name)",
            ]
        )
        if code == 0 and out:
            return out.splitlines()[0].strip()
    elif sys_name == "Darwin":
        code, out = runner(["sysctl", "-n", "machdep.cpu.brand_string"])
        if code == 0 and out:
            return out.strip()
    elif sys_name == "Linux":
        proc_cpu = Path("/proc/cpuinfo")
        if proc_cpu.exists():
            for line in proc_cpu.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.lower().startswith("model name"):
                    _, _, value = line.partition(":")
                    if value.strip():
                        return value.strip()
    return platform.processor() or f"{platform.machine()} CPU"


def probe_host(
    data_dir: Path | None = None,
    runner: CommandRunner | None = None,
) -> HardwareProfile:
    """Inspect host OS, CPU, RAM, disk, GPUs, and runtime binaries safely."""
    exec_cmd = runner or _default_runner
    sys_name = platform.system()
    machine = platform.machine()
    warnings: list[str] = []

    vm = psutil.virtual_memory()
    total_ram_gb = round(vm.total / (1024**3), 2)
    available_ram_gb = round(vm.available / (1024**3), 2)

    disk_target = str((data_dir or Path.cwd()).resolve())
    try:
        du = psutil.disk_usage(disk_target)
    except OSError:
        du = psutil.disk_usage(str(Path.home()))
        disk_target = str(Path.home())

    cpu_freq = psutil.cpu_freq()
    cpu_info = CpuInfo(
        model=_detect_cpu_model(sys_name, exec_cmd),
        architecture=machine,
        physical_cores=psutil.cpu_count(logical=False),
        logical_cores=psutil.cpu_count(logical=True) or 1,
        max_clock_mhz=round(cpu_freq.max, 1) if cpu_freq and cpu_freq.max else None,
        simd_features=["avx2"] if machine.lower() in {"amd64", "x86_64"} else ["neon"],
        source="detected",
    )

    gpus: list[GpuDevice] = []
    accelerators: list[str] = ["cpu"]
    unified_memory = False
    vram_accuracy_note = "No dedicated GPU VRAM detected; inference relies on system RAM and CPU/iGPU."

    # 1. Try NVIDIA SMI first for verified CUDA facts
    nv_code, nv_out = exec_cmd(
        [
            "nvidia-smi",
            "--query-gpu=index,name,memory.total,memory.free,driver_version,compute_cap",
            "--format=csv,noheader,nounits",
        ]
    )
    if nv_code == 0 and nv_out:
        gpus = _parse_nvidia_smi(nv_out)
        if gpus:
            accelerators.append("cuda")
            vram_accuracy_note = "NVIDIA VRAM reported directly by nvidia-smi."

    # 1b. Try AMD ROCm SMI for verified discrete Radeon/Instinct VRAM
    if not gpus:
        rocm_code, rocm_out = exec_cmd(["rocm-smi", "--showmeminfo", "vram", "--showuse", "--json"])
        if rocm_code == 0 and rocm_out:
            gpus = _parse_rocm_smi(rocm_out)
            if gpus:
                accelerators.append("rocm")
                vram_accuracy_note = "AMD VRAM reported directly by rocm-smi."

    # 2. Apple Silicon unified memory
    if not gpus and sys_name == "Darwin" and machine.lower() in {"arm64", "aarch64"}:
        unified_memory = True
        estimated_metal_mb = int(total_ram_gb * 0.75 * 1024)
        gpus.append(
            GpuDevice(
                index=0,
                name=f"Apple Silicon Integrated GPU ({cpu_info.model})",
                vendor="apple",
                device_type="unified",
                vram_total_mb=estimated_metal_mb,
                vram_free_mb=None,
                vram_source="estimated",
                backend_support=["metal"],
                notes=[
                    "Apple Silicon shares unified memory between CPU and GPU; "
                    "~75% heuristic budget shown as estimate."
                ],
            )
        )
        accelerators.append("metal")
        vram_accuracy_note = (
            "Apple Silicon GPU budget is estimated (~75% of unified RAM), not a hard hardware partition."
        )

    # 3. Windows CIM fallback when nvidia-smi isn't available
    if not gpus and sys_name == "Windows":
        wmi_code, wmi_out = exec_cmd(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                (
                    "Get-CimInstance Win32_VideoController | "
                    "Select-Object Name,AdapterRAM,DriverVersion | ConvertTo-Json -Compress"
                ),
            ]
        )
        if wmi_code == 0 and wmi_out:
            gpus = _parse_windows_video_controllers(wmi_out)
            for gpu in gpus:
                for backend in gpu.backend_support:
                    if backend not in accelerators:
                        accelerators.append(backend)
            if any(g.device_type == "integrated" for g in gpus):
                warnings.append(
                    "Integrated GPU detected: model weights compete directly with OS and application RAM."
                )
                vram_accuracy_note = (
                    "Integrated GPU detected without dedicated VRAM; "
                    "memory availability depends on system RAM."
                )
            elif any(g.vendor == "nvidia" for g in gpus):
                warnings.append(
                    "NVIDIA GPU detected via WMI, but nvidia-smi is unavailable. CUDA drivers may be missing."
                )
                vram_accuracy_note = (
                    "GPU VRAM estimated via Windows WMI because nvidia-smi driver utility was unavailable."
                )

    if not gpus:
        warnings.append(
            "No discrete GPU driver detected; CPU execution and simulated lab profiles remain available."
        )

    total_vram_mb = sum(
        gpu.vram_total_mb
        for gpu in gpus
        if gpu.vram_total_mb is not None and gpu.device_type in {"discrete", "unified"}
    )

    return HardwareProfile(
        profile_id="host-live",
        label=f"Live Host ({sys_name} · {cpu_info.model})",
        is_synthetic=False,
        probed_at=datetime.now(UTC),
        os_name=sys_name,
        os_version=platform.version(),
        platform_machine=machine,
        cpu=cpu_info,
        memory=MemoryInfo(
            total_ram_gb=total_ram_gb,
            available_ram_gb=available_ram_gb,
            unified_memory=unified_memory,
            source="detected",
        ),
        gpus=gpus,
        disk=DiskInfo(
            path=disk_target,
            total_gb=round(du.total / (1024**3), 2),
            free_gb=round(du.free / (1024**3), 2),
            source="detected",
        ),
        accelerators=accelerators,
        runtime_binaries=_detect_runtime_binaries(),
        total_vram_gb=round(total_vram_mb / 1024, 2),
        vram_accuracy_note=vram_accuracy_note,
        warnings=warnings,
    )


def get_synthetic_profiles() -> list[HardwareProfile]:
    """Return deterministic synthetic profiles for testing and GPU-less environments."""
    now = datetime.now(UTC)
    return [
        HardwareProfile(
            profile_id="synthetic-rtx4070-12",
            label="Synthetic · Windows Workstation (RTX 4070 12 GB)",
            is_synthetic=True,
            probed_at=now,
            os_name="Windows",
            os_version="10.0.22631 (Synthetic)",
            platform_machine="AMD64",
            cpu=CpuInfo(
                model="Intel Core i7-14700K",
                architecture="AMD64",
                physical_cores=20,
                logical_cores=28,
                max_clock_mhz=5600.0,
                simd_features=["avx2"],
                source="synthetic",
            ),
            memory=MemoryInfo(
                total_ram_gb=32.0,
                available_ram_gb=24.5,
                unified_memory=False,
                source="synthetic",
            ),
            gpus=[
                GpuDevice(
                    index=0,
                    name="NVIDIA GeForce RTX 4070",
                    vendor="nvidia",
                    device_type="discrete",
                    vram_total_mb=12288,
                    vram_free_mb=11400,
                    vram_source="synthetic",
                    driver_version="560.94",
                    compute_capability="8.9",
                    backend_support=["cuda", "vulkan"],
                    notes=["Synthetic reference GPU profile."],
                )
            ],
            disk=DiskInfo(path="C:\\", total_gb=1000.0, free_gb=420.0, source="synthetic"),
            accelerators=["cpu", "cuda", "vulkan"],
            runtime_binaries={"ollama": "synthetic", "llama_server": "synthetic"},
            total_vram_gb=12.0,
            vram_accuracy_note="Synthetic 12 GB CUDA GPU reference profile for advisor/CI simulation.",
            warnings=["Synthetic hardware profile active — not measured from your physical host."],
        ),
        HardwareProfile(
            profile_id="synthetic-apple-m3-max-64",
            label="Synthetic · MacBook Pro (Apple M3 Max 64 GB Unified)",
            is_synthetic=True,
            probed_at=now,
            os_name="Darwin",
            os_version="15.1 (Synthetic)",
            platform_machine="arm64",
            cpu=CpuInfo(
                model="Apple M3 Max",
                architecture="arm64",
                physical_cores=16,
                logical_cores=16,
                max_clock_mhz=4050.0,
                simd_features=["neon", "amx"],
                source="synthetic",
            ),
            memory=MemoryInfo(
                total_ram_gb=64.0,
                available_ram_gb=52.0,
                unified_memory=True,
                source="synthetic",
            ),
            gpus=[
                GpuDevice(
                    index=0,
                    name="Apple M3 Max 40-Core GPU",
                    vendor="apple",
                    device_type="unified",
                    vram_total_mb=49152,
                    vram_free_mb=44000,
                    vram_source="synthetic",
                    backend_support=["metal"],
                    notes=["Unified memory heuristic: ~48 GB usable by Metal."],
                )
            ],
            disk=DiskInfo(path="/", total_gb=2000.0, free_gb=980.0, source="synthetic"),
            accelerators=["cpu", "metal"],
            runtime_binaries={"ollama": "synthetic", "lmstudio": "synthetic"},
            total_vram_gb=48.0,
            vram_accuracy_note="Synthetic Apple Silicon unified-memory reference profile.",
            warnings=["Synthetic hardware profile active — not measured from your physical host."],
        ),
        HardwareProfile(
            profile_id="synthetic-dual-rtx3090-48",
            label="Synthetic · Linux Rig (2× RTX 3090 · 48 GB VRAM)",
            is_synthetic=True,
            probed_at=now,
            os_name="Linux",
            os_version="6.8.0-ubuntu (Synthetic)",
            platform_machine="x86_64",
            cpu=CpuInfo(
                model="AMD Ryzen 9 7950X",
                architecture="x86_64",
                physical_cores=16,
                logical_cores=32,
                max_clock_mhz=5700.0,
                simd_features=["avx2", "avx512"],
                source="synthetic",
            ),
            memory=MemoryInfo(
                total_ram_gb=128.0,
                available_ram_gb=112.0,
                unified_memory=False,
                source="synthetic",
            ),
            gpus=[
                GpuDevice(
                    index=0,
                    name="NVIDIA GeForce RTX 3090",
                    vendor="nvidia",
                    device_type="discrete",
                    vram_total_mb=24576,
                    vram_free_mb=24100,
                    vram_source="synthetic",
                    driver_version="550.120",
                    compute_capability="8.6",
                    backend_support=["cuda"],
                    notes=["GPU 0 in dual-GPU tensor-split workstation."],
                ),
                GpuDevice(
                    index=1,
                    name="NVIDIA GeForce RTX 3090",
                    vendor="nvidia",
                    device_type="discrete",
                    vram_total_mb=24576,
                    vram_free_mb=24100,
                    vram_source="synthetic",
                    driver_version="550.120",
                    compute_capability="8.6",
                    backend_support=["cuda"],
                    notes=["GPU 1 in dual-GPU tensor-split workstation."],
                ),
            ],
            disk=DiskInfo(path="/", total_gb=4000.0, free_gb=2400.0, source="synthetic"),
            accelerators=["cpu", "cuda"],
            runtime_binaries={"vllm": "synthetic", "llama_server": "synthetic", "ollama": "synthetic"},
            total_vram_gb=48.0,
            vram_accuracy_note="Synthetic dual-GPU CUDA workstation profile (48 GB aggregate VRAM).",
            warnings=[
                "Synthetic hardware profile active — multi-GPU tensor split introduces NVLink/PCIe overhead."
            ],
        ),
        HardwareProfile(
            profile_id="synthetic-edge-4gb",
            label="Synthetic · Constrained Edge Node (8 GB RAM / 4 GB GPU)",
            is_synthetic=True,
            probed_at=now,
            os_name="Linux",
            os_version="6.6.0-edge (Synthetic)",
            platform_machine="x86_64",
            cpu=CpuInfo(
                model="Intel Core i3-1215U",
                architecture="x86_64",
                physical_cores=6,
                logical_cores=8,
                max_clock_mhz=4400.0,
                simd_features=["avx2"],
                source="synthetic",
            ),
            memory=MemoryInfo(
                total_ram_gb=8.0,
                available_ram_gb=5.2,
                unified_memory=False,
                source="synthetic",
            ),
            gpus=[
                GpuDevice(
                    index=0,
                    name="NVIDIA GTX 1650 (4 GB)",
                    vendor="nvidia",
                    device_type="discrete",
                    vram_total_mb=4096,
                    vram_free_mb=3600,
                    vram_source="synthetic",
                    driver_version="550.54",
                    compute_capability="7.5",
                    backend_support=["cuda"],
                    notes=["Constrained 4 GB VRAM reference profile."],
                )
            ],
            disk=DiskInfo(path="/", total_gb=256.0, free_gb=48.0, source="synthetic"),
            accelerators=["cpu", "cuda"],
            runtime_binaries={"llama_server": "synthetic"},
            total_vram_gb=4.0,
            vram_accuracy_note="Synthetic 4 GB low-VRAM constraint profile.",
            warnings=["Synthetic constrained edge profile active — large models will not fit."],
        ),
        HardwareProfile(
            profile_id="synthetic-rx7900xtx-24",
            label="Synthetic · Linux Workstation (AMD RX 7900 XTX 24 GB ROCm)",
            is_synthetic=True,
            probed_at=now,
            os_name="Linux",
            os_version="6.8.0-rocm (Synthetic)",
            platform_machine="x86_64",
            cpu=CpuInfo(
                model="AMD Ryzen 9 7900X",
                architecture="x86_64",
                physical_cores=12,
                logical_cores=24,
                max_clock_mhz=5600.0,
                simd_features=["avx2", "avx512"],
                source="synthetic",
            ),
            memory=MemoryInfo(
                total_ram_gb=64.0,
                available_ram_gb=56.0,
                unified_memory=False,
                source="synthetic",
            ),
            gpus=[
                GpuDevice(
                    index=0,
                    name="AMD Radeon RX 7900 XTX",
                    vendor="amd",
                    device_type="discrete",
                    vram_total_mb=24576,
                    vram_free_mb=23800,
                    vram_source="synthetic",
                    compute_capability="gfx1100",
                    backend_support=["rocm", "vulkan"],
                    notes=["Synthetic AMD ROCm 24 GB VRAM reference profile."],
                )
            ],
            disk=DiskInfo(path="/", total_gb=2000.0, free_gb=1100.0, source="synthetic"),
            accelerators=["cpu", "rocm", "vulkan"],
            runtime_binaries={"ollama": "synthetic", "llama_server": "synthetic", "vllm": "synthetic"},
            total_vram_gb=24.0,
            vram_accuracy_note="Synthetic AMD ROCm 24 GB VRAM reference profile.",
            warnings=["Synthetic AMD ROCm profile active — not measured from your physical host."],
        ),
    ]


def get_profile_by_id(
    profile_id: str | None,
    host_profile: HardwareProfile | None = None,
) -> HardwareProfile:
    if not profile_id or profile_id == "host-live":
        return host_profile if host_profile is not None else probe_host()
    for synth in get_synthetic_profiles():
        if synth.profile_id == profile_id:
            return synth
    raise KeyError(f"Unknown hardware profile '{profile_id}'.")
