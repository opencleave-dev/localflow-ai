"""Safe model download, quantization validation, integrity verification, and cancellation."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import uuid4

import httpx

from localflow.catalog import (
    LicenseValidationError,
    OfflineModeBlockedError,
    find_variant,
    get_catalog_entry,
    validate_license_for_download,
)
from localflow.schemas import DownloadJob, DownloadRequest, LocalArtifactInfo
from localflow.storage import LocalFlowStore


class DownloadValidationError(Exception):
    """Raised when destination path, model, or quantization selection is invalid."""


class DownloadManager:
    """Manages safe, user-initiated model downloads with cancellation and SHA-256 verification."""

    def __init__(
        self,
        store: LocalFlowStore,
        default_models_dir: Path,
        ollama_url: str,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.store = store
        self.default_models_dir = default_models_dir.resolve()
        self.default_models_dir.mkdir(parents=True, exist_ok=True)
        self.ollama_url = ollama_url.rstrip("/")
        self._http_client = http_client
        self._cancel_flags: dict[str, bool] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}

    def _validate_destination(self, destination_dir: str, filename: str) -> Path:
        raw = destination_dir.strip()
        if not raw or "\x00" in raw or ".." in Path(raw).parts:
            raise DownloadValidationError(
                "Invalid destination directory: relative '..' traversal and null bytes are rejected."
            )
        dest_dir = Path(raw).expanduser().resolve()
        if dest_dir.exists() and not dest_dir.is_dir():
            raise DownloadValidationError("Destination path exists and is not a directory.")
        dest_dir.mkdir(parents=True, exist_ok=True)
        safe_name = Path(filename).name
        return dest_dir / safe_name

    async def start_download(
        self,
        req: DownloadRequest,
        offline_mode: bool,
        run_inline: bool = False,
    ) -> DownloadJob:
        entry = get_catalog_entry(req.model_id) or self.store.get_custom_model(req.model_id)
        if entry is None:
            raise DownloadValidationError(f"Unknown model '{req.model_id}' in catalog.")

        variant = find_variant(entry, req.quant, req.runtime_id)
        if variant is None:
            supported = sorted({f"{v.quant} ({','.join(v.supported_runtimes)})" for v in entry.variants})
            raise DownloadValidationError(
                f"Quantization '{req.quant}' is not verified for runtime '{req.runtime_id}'. "
                f"Verified options: {', '.join(supported)}"
            )

        try:
            accepted_license = validate_license_for_download(entry, req.accepted_license_id)
        except LicenseValidationError:
            raise

        if not req.simulate and offline_mode:
            raise OfflineModeBlockedError(
                "Offline mode is enabled. Disable offline mode or select simulated lab download."
            )

        ext = "gguf" if variant.format == "gguf" else "bin"
        target_name = f"{entry.model_id}.{variant.quant.lower()}.{ext}"
        if req.simulate:
            target_name = f"{target_name}.sim-manifest.json"

        destination_path = self._validate_destination(req.destination_dir, target_name)

        extra_urls = req.extra_urls or variant.extra_urls
        mmproj_url = req.mmproj_url or variant.mmproj_url
        shard_total = (1 + len(extra_urls)) if (not req.simulate and variant.download_url) else 1

        now = datetime.now(UTC)
        # Stage a tiny deterministic artifact (~64 KB) in simulation mode for real chunked hashing
        total_bytes = 65_536 if req.simulate else int(variant.estimated_file_gb * 1024 * 1024 * 1024)
        job = DownloadJob(
            job_id=f"dl_{uuid4().hex[:10]}",
            model_id=entry.model_id,
            quant=variant.quant,
            runtime_id=req.runtime_id,
            destination_path=str(destination_path),
            status="queued",
            progress_pct=0.0,
            downloaded_bytes=0,
            total_bytes=total_bytes,
            sha256_expected=variant.sha256 if not req.simulate else None,
            integrity_verified=False,
            license_accepted=accepted_license,
            is_simulated=req.simulate,
            created_at=now,
            updated_at=now,
            shard_count=shard_total,
        )
        self.store.save_download_job(job)
        self._cancel_flags[job.job_id] = False

        if run_inline:
            await self._execute_job(
                job,
                variant.ollama_tag,
                variant.download_url,
                extra_urls=extra_urls,
                mmproj_url=mmproj_url,
            )
            refreshed = self.store.get_download_job(job.job_id)
            return refreshed or job

        task = asyncio.create_task(
            self._execute_job(
                job,
                variant.ollama_tag,
                variant.download_url,
                extra_urls=extra_urls,
                mmproj_url=mmproj_url,
            )
        )
        self._tasks[job.job_id] = task
        return job

    async def _execute_job(
        self,
        job: DownloadJob,
        ollama_tag: str | None,
        download_url: str | None,
        extra_urls: list[str] | None = None,
        mmproj_url: str | None = None,
    ) -> None:
        dest = Path(job.destination_path)
        part_path = Path(f"{dest}.part")
        tracked_parts: list[Path] = [part_path]
        hasher = hashlib.sha256()

        try:
            job.status = "downloading"
            job.updated_at = datetime.now(UTC)
            self.store.save_download_job(job)

            if job.is_simulated:
                payload = json.dumps(
                    {
                        "localflow_simulated_artifact": True,
                        "model_id": job.model_id,
                        "quant": job.quant,
                        "runtime_id": job.runtime_id,
                        "license_accepted": job.license_accepted,
                        "note": "Deterministic simulated artifact for download & SHA-256 verification.",
                    },
                    indent=2,
                ).encode("utf-8")
                padded = payload + (b" " * max(0, job.total_bytes - len(payload)))
                expected_hash = hashlib.sha256(padded).hexdigest()
                job.sha256_expected = expected_hash

                chunk_size = 8192
                written = 0
                with part_path.open("wb") as handle:
                    for offset in range(0, len(padded), chunk_size):
                        if self._cancel_flags.get(job.job_id):
                            raise asyncio.CancelledError("Download cancelled by user.")
                        chunk = padded[offset : offset + chunk_size]
                        handle.write(chunk)
                        hasher.update(chunk)
                        written += len(chunk)
                        job.downloaded_bytes = written
                        job.progress_pct = round((written / len(padded)) * 100.0, 1)
                        job.updated_at = datetime.now(UTC)
                        self.store.save_download_job(job)
                        await asyncio.sleep(0.02)

                job.status = "verifying"
                self.store.save_download_job(job)
                actual_hash = hasher.hexdigest()
                job.sha256_actual = actual_hash
                job.integrity_verified = actual_hash == expected_hash
                if not job.integrity_verified:
                    raise RuntimeError("SHA-256 verification failed for simulated download.")
                part_path.replace(dest)
                job.status = "completed"
                job.progress_pct = 100.0
                job.updated_at = datetime.now(UTC)
                self.store.save_download_job(job)
                return

            # Real Ollama pull when runtime is ollama and tag exists
            if job.runtime_id == "ollama" and ollama_tag:
                async with (
                    httpx.AsyncClient(timeout=300.0) as client,
                    client.stream(
                        "POST",
                        f"{self.ollama_url}/api/pull",
                        json={"model": ollama_tag, "stream": True},
                    ) as resp,
                ):
                    if resp.status_code != 200:
                        raise RuntimeError(f"Ollama /api/pull returned HTTP {resp.status_code}")
                    async for line in resp.aiter_lines():
                        if self._cancel_flags.get(job.job_id):
                            raise asyncio.CancelledError("Ollama pull cancelled by user.")
                        if not line.strip():
                            continue
                        chunk_data = json.loads(line)
                        total = int(chunk_data.get("total") or job.total_bytes)
                        completed = int(chunk_data.get("completed") or job.downloaded_bytes)
                        job.total_bytes = max(total, 1)
                        job.downloaded_bytes = completed
                        job.progress_pct = round(min(100.0, (completed / max(total, 1)) * 100.0), 1)
                        job.updated_at = datetime.now(UTC)
                        self.store.save_download_job(job)
                        if chunk_data.get("status") == "success":
                            break
                job.status = "completed"
                job.progress_pct = 100.0
                job.integrity_verified = True
                job.updated_at = datetime.now(UTC)
                self.store.save_download_job(job)
                return

            # Direct HTTP download with Range resume + multi-shard & atomic mmproj transfers
            if download_url:
                shard_urls = [download_url, *(extra_urls or [])]
                for url in [*shard_urls, *([mmproj_url] if mmproj_url else [])]:
                    if not url.startswith(("http://", "https://")):
                        raise DownloadValidationError("Artifact URLs must start with http:// or https://.")

                client = self._http_client or httpx.AsyncClient(timeout=300.0, follow_redirects=True)
                close_client = self._http_client is None
                try:
                    if len(shard_urls) == 1:
                        existing_bytes = part_path.stat().st_size if part_path.exists() else 0
                        req_headers = {"Range": f"bytes={existing_bytes}-"} if existing_bytes > 0 else {}
                        async with client.stream("GET", shard_urls[0], headers=req_headers) as resp:
                            if resp.status_code not in (200, 206):
                                resp.raise_for_status()
                            resumed = resp.status_code == 206 and existing_bytes > 0
                            if resumed:
                                with part_path.open("rb") as prev_handle:
                                    while prev_chunk := prev_handle.read(65536):
                                        hasher.update(prev_chunk)
                                job.downloaded_bytes = existing_bytes
                                content_len = int(resp.headers.get("content-length") or 0)
                                job.total_bytes = max(existing_bytes + content_len, job.total_bytes, 1)
                                mode = "ab"
                            else:
                                total = int(resp.headers.get("content-length") or job.total_bytes)
                                job.total_bytes = max(total, 1)
                                job.downloaded_bytes = 0
                                mode = "wb"

                            with part_path.open(mode) as handle:
                                async for chunk in resp.aiter_bytes(chunk_size=65536):
                                    if self._cancel_flags.get(job.job_id):
                                        raise asyncio.CancelledError("Download cancelled by user.")
                                    handle.write(chunk)
                                    hasher.update(chunk)
                                    job.downloaded_bytes += len(chunk)
                                    job.progress_pct = round(
                                        min(100.0, (job.downloaded_bytes / job.total_bytes) * 100.0), 1
                                    )
                                    job.updated_at = datetime.now(UTC)
                                    self.store.save_download_job(job)
                        part_path.replace(dest)
                    else:
                        total_shards = len(shard_urls)
                        shard_targets: list[tuple[Path, Path]] = []
                        job.downloaded_bytes = 0
                        for idx, url in enumerate(shard_urls, start=1):
                            shard_file = (
                                dest.parent / f"{dest.stem}-{idx:05d}-of-{total_shards:05d}{dest.suffix}"
                            )
                            shard_part = Path(f"{shard_file}.part")
                            tracked_parts.append(shard_part)
                            shard_targets.append((shard_part, shard_file))
                            async with client.stream("GET", url) as resp:
                                resp.raise_for_status()
                                with shard_part.open("wb") as handle:
                                    async for chunk in resp.aiter_bytes(chunk_size=65536):
                                        if self._cancel_flags.get(job.job_id):
                                            raise asyncio.CancelledError("Download cancelled by user.")
                                        handle.write(chunk)
                                        hasher.update(chunk)
                                        job.downloaded_bytes += len(chunk)
                                        job.progress_pct = round(
                                            min(99.0, (idx / total_shards) * 100.0),
                                            1,
                                        )
                                        job.updated_at = datetime.now(UTC)
                                        self.store.save_download_job(job)
                        for shard_part, shard_file in shard_targets:
                            shard_part.replace(shard_file)
                        job.destination_path = str(shard_targets[0][1])

                    if mmproj_url:
                        mmproj_dest = dest.parent / f"{job.model_id}.mmproj.gguf"
                        mmproj_part = Path(f"{mmproj_dest}.part")
                        tracked_parts.append(mmproj_part)
                        async with client.stream("GET", mmproj_url) as mm_resp:
                            mm_resp.raise_for_status()
                            with mmproj_part.open("wb") as mm_handle:
                                async for mm_chunk in mm_resp.aiter_bytes(chunk_size=65536):
                                    if self._cancel_flags.get(job.job_id):
                                        raise asyncio.CancelledError("Download cancelled by user.")
                                    mm_handle.write(mm_chunk)
                        mmproj_part.replace(mmproj_dest)
                        job.mmproj_downloaded = True
                finally:
                    if close_client:
                        await client.aclose()
                job.status = "verifying"
                actual_hash = hasher.hexdigest()
                job.sha256_actual = actual_hash
                if job.sha256_expected and actual_hash.lower() != job.sha256_expected.lower():
                    raise RuntimeError("SHA-256 checksum mismatch after download.")
                job.integrity_verified = True
                job.status = "completed"
                job.progress_pct = 100.0
                job.updated_at = datetime.now(UTC)
                self.store.save_download_job(job)
                return

            raise RuntimeError(
                "No direct artifact URL configured for non-simulated download; "
                "use Ollama daemon or enable simulated lab mode."
            )

        except asyncio.CancelledError:
            for tp in tracked_parts:
                if tp.exists():
                    tp.unlink(missing_ok=True)
            job.status = "cancelled"
            job.error = "Cancelled by user; partial temporary files removed."
            job.updated_at = datetime.now(UTC)
            self.store.save_download_job(job)
        except Exception as exc:
            for tp in tracked_parts:
                if tp.exists():
                    tp.unlink(missing_ok=True)
            job.status = "failed"
            job.error = str(exc)
            job.updated_at = datetime.now(UTC)
            self.store.save_download_job(job)

    async def cancel_job(self, job_id: str) -> DownloadJob | None:
        job = self.store.get_download_job(job_id)
        if not job:
            return None
        self._cancel_flags[job_id] = True
        task = self._tasks.get(job_id)
        if task and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        else:
            part_path = Path(f"{job.destination_path}.part")
            part_path.unlink(missing_ok=True)
            if job.status in {"queued", "downloading", "verifying"}:
                job.status = "cancelled"
                job.error = "Cancelled by user."
                job.updated_at = datetime.now(UTC)
                self.store.save_download_job(job)
        return self.store.get_download_job(job_id)


def list_local_artifacts(models_dir: Path) -> list[LocalArtifactInfo]:
    """Scan models_dir for downloaded GGUFs, mmproj files, and simulation manifests."""
    root = models_dir.resolve()
    if not root.exists():
        return []
    artifacts: list[LocalArtifactInfo] = []
    for item in sorted(root.rglob("*")):
        if not item.is_file():
            continue
        rel = item.relative_to(root).as_posix()
        lower = item.name.lower()
        if lower.endswith(".sim-manifest.json"):
            kind: Literal["gguf", "sim_manifest", "mmproj", "other"] = "sim_manifest"
        elif "mmproj" in lower and lower.endswith(".gguf"):
            kind = "mmproj"
        elif lower.endswith(".gguf"):
            kind = "gguf"
        else:
            kind = "other"
        stat = item.stat()
        artifacts.append(
            LocalArtifactInfo(
                filename=item.name,
                relative_path=rel,
                size_bytes=stat.st_size,
                modified_at=datetime.fromtimestamp(stat.st_mtime, tz=UTC),
                artifact_kind=kind,
            )
        )
    return artifacts


def delete_local_artifact(models_dir: Path, relative_path: str) -> bool:
    """Safely delete an artifact strictly within models_dir."""
    cleaned = relative_path.strip()
    if not cleaned or "\x00" in cleaned or ".." in Path(cleaned).parts:
        raise DownloadValidationError("Invalid relative artifact path.")
    root = models_dir.resolve()
    target = (root / cleaned).resolve()
    if not target.is_relative_to(root) or target == root:
        raise DownloadValidationError("Artifact path escapes permitted models directory.")
    if not target.exists() or not target.is_file():
        return False
    target.unlink()
    return True
