"""Offline-first model catalog, optional Hugging Face verification, and license checks."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx

from localflow.schemas import ModelCatalogEntry, QuantizationVariant


class OfflineModeBlockedError(Exception):
    """Raised when an outbound registry call is attempted while offline_mode=True."""


class LicenseValidationError(Exception):
    """Raised when a model's license is missing, invalid, or unaccepted."""


_DATA_FILE = Path(__file__).resolve().parent / "data" / "catalog.json"


def load_offline_catalog() -> list[ModelCatalogEntry]:
    raw = json.loads(_DATA_FILE.read_text(encoding="utf-8"))
    return [ModelCatalogEntry.model_validate(item) for item in raw]


def search_offline_catalog(
    query: str | None = None,
    task: str | None = None,
    modality: str | None = None,
    license_id: str | None = None,
    runtime_id: str | None = None,
) -> list[ModelCatalogEntry]:
    entries = load_offline_catalog()
    q = (query or "").strip().lower()
    results: list[ModelCatalogEntry] = []
    for entry in entries:
        if q:
            haystack = " ".join(
                [entry.model_id, entry.name, entry.provider, entry.description, *entry.tags]
            ).lower()
            if q not in haystack:
                continue
        if task and task != "any" and task not in entry.tasks:
            continue
        if modality and modality != "any" and modality not in entry.modalities:
            continue
        if license_id and license_id != "any" and entry.license_id.lower() != license_id.lower():
            continue
        if runtime_id and runtime_id != "any":
            supported = {r for v in entry.variants for r in v.supported_runtimes}
            if runtime_id not in supported:
                continue
        results.append(entry)
    return results


def get_catalog_entry(model_id: str) -> ModelCatalogEntry | None:
    for entry in load_offline_catalog():
        if entry.model_id == model_id:
            return entry
    return None


def validate_license_for_download(
    entry: ModelCatalogEntry,
    accepted_license_id: str | None,
) -> str:
    """Validate license metadata and enforce user acknowledgment before download."""
    normalized_license = entry.license_id.strip().lower()
    if not normalized_license or normalized_license in {
        "unknown",
        "unspecified",
        "none",
        "proprietary-unverified",
    }:
        raise LicenseValidationError(
            f"Model '{entry.model_id}' lacks a verified open license identifier ('{entry.license_id}')."
        )
    if not entry.license_url.startswith("https://"):
        raise LicenseValidationError(f"Model '{entry.model_id}' has an invalid license reference URL.")
    if entry.requires_license_acceptance:
        if not accepted_license_id:
            raise LicenseValidationError(
                f"Model '{entry.name}' requires explicit acceptance of '{entry.license_id}' "
                f"({entry.license_url}) before downloading."
            )
        if accepted_license_id.strip().lower() != normalized_license:
            raise LicenseValidationError(
                f"Accepted license '{accepted_license_id}' does not match required '{entry.license_id}'."
            )
    return entry.license_id


async def fetch_huggingface_models(
    query: str,
    offline_mode: bool,
    limit: int = 8,
    client: httpx.AsyncClient | None = None,
) -> list[dict[str, Any]]:
    """Query Hugging Face Hub /api/models ONLY when offline_mode is explicitly disabled."""
    if offline_mode:
        raise OfflineModeBlockedError(
            "Offline mode is enabled. Outbound Hugging Face metadata requests are blocked."
        )
    close_after = client is None
    http = client or httpx.AsyncClient(timeout=8.0)
    try:
        resp = await http.get(
            "https://huggingface.co/api/models",
            params={
                "search": query,
                "filter": "gguf",
                "full": "true",
                "cardData": "true",
                "sort": "downloads",
                "direction": "-1",
                "limit": str(min(max(limit, 1), 20)),
            },
        )
        resp.raise_for_status()
        payload = resp.json()
        parsed: list[dict[str, Any]] = []
        for item in payload:
            card = item.get("cardData") or {}
            siblings = [
                str(s.get("rfilename", ""))
                for s in (item.get("siblings") or [])
                if str(s.get("rfilename", "")).endswith(".gguf")
            ]
            parsed.append(
                {
                    "repo_id": item.get("id"),
                    "author": item.get("author"),
                    "downloads": item.get("downloads", 0),
                    "likes": item.get("likes", 0),
                    "license": card.get("license") or "unspecified",
                    "tags": item.get("tags", []),
                    "gguf_files": siblings[:12],
                    "url": f"https://huggingface.co/{item.get('id')}",
                    "verified_source": "huggingface_api",
                }
            )
        return parsed
    finally:
        if close_after:
            await http.aclose()


def find_variant(entry: ModelCatalogEntry, quant: str, runtime_id: str) -> QuantizationVariant | None:
    for variant in entry.variants:
        if variant.quant.upper() == quant.upper() and runtime_id in variant.supported_runtimes:
            return variant
    return None
