"""Transparent model fit advisor with explicit memory formulas and uncertainty warnings."""

from __future__ import annotations

from localflow.catalog import load_offline_catalog
from localflow.schemas import (
    ConfidenceLevel,
    FitRecommendation,
    FitRequest,
    FitResponse,
    FitTier,
    HardwareProfile,
    KVQuantType,
    MemoryBreakdown,
    ModelCatalogEntry,
    QuantizationVariant,
)

_KV_BYTES_MAP: dict[KVQuantType, float] = {
    "FP16": 2.0,
    "Q8_0": 1.0,
    "Q4_0": 0.5,
}


def estimate_kv_cache_gb(
    entry: ModelCatalogEntry,
    context_tokens: int,
    kv_bytes_per_element: float = 2.0,
) -> float:
    """Estimate KV-cache memory in GiB for GQA/MHA attention layers."""
    # 2 tensors (K and V) * layers * kv_heads * head_dim * context * bytes
    total_bytes = (
        2 * entry.kv_layers * entry.kv_heads * entry.head_dim * context_tokens * kv_bytes_per_element
    )
    return round(total_bytes / (1024**3), 3)


def _available_accelerator_gb(hardware: HardwareProfile) -> float:
    usable_mb = sum(
        gpu.vram_total_mb
        for gpu in hardware.gpus
        if gpu.vram_total_mb is not None and gpu.device_type in {"discrete", "unified"}
    )
    return round(usable_mb / 1024.0, 2)


def _pick_best_variant_and_runtime(
    entry: ModelCatalogEntry,
    hardware: HardwareProfile,
    req: FitRequest,
) -> tuple[QuantizationVariant, str, FitTier, MemoryBreakdown, float]:
    accel_gb = _available_accelerator_gb(hardware)
    ram_gb = hardware.memory.available_ram_gb
    kv_gb = estimate_kv_cache_gb(
        entry,
        req.context_tokens,
        kv_bytes_per_element=_KV_BYTES_MAP[req.kv_quant],
    )

    best_tuple: tuple[QuantizationVariant, str, FitTier, MemoryBreakdown, float] | None = None

    tier_rank = {
        "comfortable_vram": 5,
        "tight_vram": 4,
        "hybrid_offload": 3,
        "cpu_only_slow": 2,
        "incompatible": 1,
    }

    for variant in entry.variants:
        weights_gb = variant.estimated_file_gb
        overhead_gb = round(0.55 + weights_gb * 0.08, 2)
        total_gb = round(weights_gb + kv_gb + overhead_gb, 2)

        fits_vram = accel_gb > 0 and total_gb <= accel_gb
        if hardware.memory.unified_memory:
            fits_ram = total_gb <= ram_gb * 0.85
        elif accel_gb >= 2.0:
            fits_ram = total_gb <= (accel_gb + ram_gb * 0.78)
        else:
            fits_ram = total_gb <= ram_gb * 0.90

        if req.context_tokens > entry.max_context:
            fit_tier: FitTier = "incompatible"
        elif accel_gb > 0 and total_gb <= accel_gb * 0.85:
            fit_tier = "comfortable_vram"
        elif accel_gb > 0 and total_gb <= accel_gb:
            fit_tier = "tight_vram"
        elif accel_gb >= 2.0 and total_gb <= (accel_gb + ram_gb * 0.75):
            fit_tier = "hybrid_offload"
        elif total_gb <= ram_gb * 0.90:
            fit_tier = "cpu_only_slow"
        else:
            fit_tier = "incompatible"

        # Choose preferred runtime compatible with host accelerators
        runtime = variant.supported_runtimes[0]
        if (
            "cuda" in hardware.accelerators
            and "vllm" in variant.supported_runtimes
            and fit_tier in {"comfortable_vram", "tight_vram"}
        ):
            runtime = "vllm" if req.latency_preference == "fastest" and "AWQ" in variant.quant else runtime
        if "ollama" in variant.supported_runtimes:
            runtime = "ollama"
        elif "llamacpp" in variant.supported_runtimes:
            runtime = "llamacpp"

        # Score candidate considering fit tier, task match, quantization precision, and latency preference
        score = float(tier_rank[fit_tier] * 18)
        if req.task in entry.tasks:
            score += 12.0 if entry.tasks[0] == req.task else 6.0
        if req.latency_preference == "fastest":
            score += max(0.0, 10.0 - weights_gb * 0.7)
        elif req.latency_preference == "highest_quality":
            score += min(12.0, entry.parameters_b * 0.6) + (variant.bits_per_weight * 0.6)
        else:
            score += min(8.0, entry.parameters_b * 0.4) + (
                4.0 if "Q4_K_M" in variant.quant or "Q5_K_M" in variant.quant else 2.0
            )
        if fit_tier == "incompatible":
            score = min(score, 15.0)
        score = min(100.0, score)

        memory = MemoryBreakdown(
            weights_gb=weights_gb,
            kv_cache_gb=kv_gb,
            runtime_overhead_gb=overhead_gb,
            total_estimated_gb=total_gb,
            available_accelerator_gb=accel_gb,
            available_ram_gb=ram_gb,
            fits_in_vram=fits_vram,
            fits_in_system_ram=fits_ram,
        )

        if best_tuple is None or score > best_tuple[4]:
            best_tuple = (variant, runtime, fit_tier, memory, round(score, 1))

    assert best_tuple is not None
    return best_tuple


def _estimate_tps_range(
    variant: QuantizationVariant,
    fit_tier: FitTier,
    hardware: HardwareProfile,
) -> str:
    if fit_tier == "incompatible":
        return "0 tok/s (exceeds memory budget)"
    if fit_tier == "cpu_only_slow":
        base = max(2.0, min(18.0, 32.0 / max(variant.estimated_file_gb, 1.0)))
        return f"~{base:.0f}–{base * 1.5:.0f} tok/s (CPU estimate)"
    if fit_tier == "hybrid_offload":
        base = max(5.0, min(26.0, 55.0 / max(variant.estimated_file_gb, 1.0)))
        return f"~{base:.0f}–{base * 1.4:.0f} tok/s (CPU+GPU offload estimate)"
    if "metal" in hardware.accelerators:
        base = max(12.0, min(75.0, 180.0 / max(variant.estimated_file_gb, 1.5)))
        return f"~{base:.0f}–{base * 1.35:.0f} tok/s (Metal unified estimate)"
    base = max(18.0, min(115.0, 260.0 / max(variant.estimated_file_gb, 1.5)))
    return f"~{base:.0f}–{base * 1.3:.0f} tok/s (discrete GPU estimate)"


def recommend_models(
    hardware: HardwareProfile,
    req: FitRequest,
    catalog: list[ModelCatalogEntry] | None = None,
) -> FitResponse:
    """Rank catalog models for the given hardware profile and workload preferences."""
    entries = catalog if catalog is not None else load_offline_catalog()
    recommendations: list[FitRecommendation] = []

    for entry in entries:
        if req.modality not in entry.modalities:
            continue
        if req.task not in entry.tasks and req.task != "chat":
            continue

        variant, runtime, fit_tier, memory, score = _pick_best_variant_and_runtime(entry, hardware, req)

        # Determine confidence & transparent warnings
        uncertainty_warnings: list[str] = []
        assumptions = [
            f"Weights estimate uses {variant.quant} "
            f"({variant.bits_per_weight} bpw ≈ {variant.estimated_file_gb} GiB).",
            f"KV cache calculated for {req.context_tokens:,} tokens in {req.kv_quant} "
            f"({memory.kv_cache_gb} GiB).",
            f"Includes {memory.runtime_overhead_gb} GiB runtime CUDA/Metal/context buffer margin.",
        ]
        if req.kv_quant != "FP16":
            uncertainty_warnings.append(
                f"Quantized KV cache ({req.kv_quant}) reduces long-context VRAM usage, "
                "but can slightly degrade needle-in-a-haystack recall."
            )

        if any(g.vram_source == "unavailable" for g in hardware.gpus) or not hardware.gpus:
            confidence: ConfidenceLevel = "estimated_low"
            uncertainty_warnings.append(
                "No verified dedicated VRAM detected; actual speeds depend heavily on "
                "memory bandwidth and OS load."
            )
        elif hardware.is_synthetic or len(hardware.gpus) > 1 or hardware.memory.unified_memory:
            confidence = "estimated_medium"
            if len(hardware.gpus) > 1:
                uncertainty_warnings.append(
                    "Multi-GPU tensor split introduces inter-GPU communication and "
                    "uneven layer allocation overhead."
                )
            if hardware.memory.unified_memory:
                uncertainty_warnings.append(
                    "Unified memory is shared dynamically with OS apps; "
                    "heavy browser/IDE usage reduces headroom."
                )
        elif fit_tier in {"tight_vram", "hybrid_offload"}:
            confidence = "estimated_medium"
        else:
            confidence = "estimated_high"

        if fit_tier == "tight_vram":
            uncertainty_warnings.append(
                "Fits within <15% VRAM headroom; driver allocations or concurrent "
                "display apps may trigger offload."
            )
        elif fit_tier == "hybrid_offload":
            uncertainty_warnings.append(
                "Requires splitting layers between GPU VRAM and system RAM; "
                "throughput drops sharply vs full VRAM."
            )
        elif fit_tier == "incompatible":
            uncertainty_warnings.append(
                "Estimated memory or context length exceeds available hardware capacity."
            )

        if req.context_tokens > entry.max_context:
            uncertainty_warnings.append(
                f"Requested {req.context_tokens:,} context exceeds model's {entry.max_context:,} max context."
            )

        rationale = (
            f"{entry.name} ({variant.quant} via {runtime}) scores {score}/100 for {req.task} "
            f"with tier '{fit_tier}' ({memory.total_estimated_gb} GiB estimated total)."
        )

        recommendations.append(
            FitRecommendation(
                model_id=entry.model_id,
                model_name=entry.name,
                recommended_quant=variant.quant,
                recommended_runtime=runtime,
                fit_tier=fit_tier,
                overall_score=score,
                confidence=confidence,
                memory=memory,
                estimated_tps_range=_estimate_tps_range(variant, fit_tier, hardware),
                assumptions=assumptions,
                uncertainty_warnings=uncertainty_warnings,
                rationale=rationale,
                license_id=entry.license_id,
                requires_license_acceptance=entry.requires_license_acceptance,
            )
        )

    recommendations.sort(key=lambda r: r.overall_score, reverse=True)

    return FitResponse(
        hardware_profile_id=hardware.profile_id,
        hardware_label=hardware.label,
        is_synthetic_hardware=hardware.is_synthetic,
        request=req,
        recommendations=recommendations,
        methodology_notes=[
            f"Memory estimates sum quantized weight footprint, {req.kv_quant} KV-cache allocation, "
            "and runtime scratch overhead.",
            "Estimates are advisory heuristics—never guarantees. Validate with "
            "Benchmark Lab on your target prompt suite.",
        ],
    )
