"""Versioned FastAPI application and OpenAI-compatible local gateway for LocalFlow AI."""

from __future__ import annotations

import asyncio
import ipaddress
import json
import math
import time
from collections import deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse
from uuid import uuid4

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from localflow import __version__
from localflow.adapters import (
    CapabilityNotSupportedError,
    GenericOpenAIAdapter,
    RuntimeAdapterError,
    RuntimeRegistry,
)
from localflow.advisor import recommend_models
from localflow.benchmark import (
    compare_benchmark_runs,
    export_runs_to_csv,
    export_runs_to_markdown,
    list_benchmark_suites,
    run_benchmark_suite,
    run_benchmark_sweep,
)
from localflow.catalog import (
    LicenseValidationError,
    OfflineModeBlockedError,
    build_custom_catalog_entry,
    fetch_huggingface_models,
    get_catalog_entry,
    search_offline_catalog,
)
from localflow.config import Settings
from localflow.downloads import (
    DownloadManager,
    DownloadValidationError,
    delete_local_artifact,
    list_local_artifacts,
)
from localflow.gateway import evaluate_routes
from localflow.gguf import GGUFValidationError, inspect_gguf_file
from localflow.metrics import render_prometheus_metrics
from localflow.monitor import capture_telemetry
from localflow.probe import get_profile_by_id, get_synthetic_profiles, probe_host
from localflow.schemas import (
    BenchmarkComparison,
    BenchmarkRun,
    BenchmarkRunRequest,
    BenchmarkSuiteInfo,
    BenchmarkSweepRequest,
    CustomBenchmarkSuiteCreate,
    CustomModelCreate,
    CustomRuntimeConfig,
    CustomRuntimeCreate,
    DownloadJob,
    DownloadRequest,
    FitRequest,
    FitResponse,
    GatewayArenaRequest,
    GatewayArenaResult,
    GatewayConfigPublic,
    GatewayLogEntry,
    GatewayStats,
    GatewayTokenCreate,
    GatewayTokenCreated,
    GatewayTokenPublic,
    GGUFInspectRequest,
    GGUFInspectResponse,
    HardwareProfile,
    LocalArtifactInfo,
    ModelCatalogEntry,
    RouteExplainRequest,
    RouteExplainResponse,
    RoutingRule,
    RoutingRuleCreate,
    RuntimeStatus,
    SettingsUpdateRequest,
    TelemetryHistoryPoint,
    TelemetrySnapshot,
)
from localflow.storage import LocalFlowStore

_BUILTIN_RUNTIME_IDS = {"ollama", "llamacpp", "lmstudio", "vllm", "mlx", "simulated"}
_SCOPE_RANK: dict[str, int] = {"read": 1, "inference": 2, "admin": 3}


def _is_loopback_host(hostname: str) -> bool:
    cleaned = hostname.strip().lower()
    if cleaned in {"localhost", "127.0.0.1", "::1"}:
        return True
    try:
        return ipaddress.ip_address(cleaned).is_loopback
    except ValueError:
        return False


class AppState:
    """In-memory coordinator wrapping persistent store, settings, and runtime adapters."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.settings.ensure_directories()
        self.store = LocalFlowStore(settings.db_path)
        self.store.ensure_default_routing_rules()
        if settings.bootstrap_token:
            self.store.register_bootstrap_token(settings.bootstrap_token)

        # Load persisted overrides if present
        persisted_offline = self.store.get_setting("offline_mode")
        if persisted_offline is not None:
            self.settings.offline_mode = persisted_offline.lower() == "true"
        persisted_cloud = self.store.get_setting("allow_cloud_providers")
        if persisted_cloud is not None:
            self.settings.allow_cloud_providers = persisted_cloud.lower() == "true"

        self.active_profile_id: str = self.store.get_setting("active_profile_id") or "host-live"
        self.require_gateway_auth_on_localhost: bool = (
            self.store.get_setting("require_gateway_auth") == "true"
        )
        self.host_profile: HardwareProfile = probe_host(settings.data_dir)
        self.store.save_hardware_snapshot(self.host_profile)
        self.registry = RuntimeRegistry(settings, binaries=self.host_profile.runtime_binaries)
        for custom_rt in self.store.list_custom_runtimes():
            self.registry.register(
                GenericOpenAIAdapter(
                    runtime_id=custom_rt.runtime_id,
                    display_name=custom_rt.display_name,
                    endpoint=custom_rt.endpoint,
                    supported_quantizations=custom_rt.supported_quantizations,
                )
            )
        self.downloads = DownloadManager(
            store=self.store,
            default_models_dir=settings.models_dir,
            ollama_url=settings.ollama_url,
        )
        self.request_timestamps: deque[float] = deque(maxlen=500)
        self.inference_timestamps: deque[float] = deque(maxlen=500)
        self.telemetry_history: deque[TelemetryHistoryPoint] = deque(maxlen=30)

    def current_hardware(self, profile_id: str | None = None) -> HardwareProfile:
        target = profile_id or self.active_profile_id
        return get_profile_by_id(target, host_profile=self.host_profile)

    def record_gateway_hit(self) -> None:
        self.request_timestamps.append(time.monotonic())

    def record_inference_hit(self) -> None:
        now = time.monotonic()
        self.request_timestamps.append(now)
        self.inference_timestamps.append(now)

    def enforce_rate_limit(self) -> dict[str, str]:
        rpm = self.settings.rate_limit_rpm
        if rpm <= 0:
            return {}
        now = time.monotonic()
        recent_minute = [ts for ts in self.inference_timestamps if now - ts <= 60.0]
        if len(recent_minute) >= rpm:
            retry_after = max(1, int(math.ceil(60.0 - (now - recent_minute[0]))))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Gateway rate limit exceeded ({rpm} requests/minute).",
                headers={
                    "Retry-After": str(retry_after),
                    "X-RateLimit-Limit": str(rpm),
                    "X-RateLimit-Remaining": "0",
                },
            )
        remaining = max(0, rpm - len(recent_minute) - 1)
        return {
            "X-RateLimit-Limit": str(rpm),
            "X-RateLimit-Remaining": str(remaining),
        }

    def current_rps(self) -> float:
        now = time.monotonic()
        recent = [ts for ts in self.request_timestamps if now - ts <= 10.0]
        return round(len(recent) / 10.0, 2)


def create_app(
    settings: Settings | None = None,
    static_dir: Path | None = None,
) -> FastAPI:
    cfg = settings or Settings()
    state = AppState(cfg)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        # Refuse insecure LAN launch with zero auth tokens configured
        if not cfg.is_loopback and cfg.lan_token_required and state.store.count_gateway_tokens() == 0:
            raise RuntimeError(
                "Refusing to bind outside localhost without at least one gateway auth token. "
                "Generate one via `localflow token create` or set LOCALFLOW_BOOTSTRAP_TOKEN."
            )
        yield

    app = FastAPI(
        title="LocalFlow AI",
        version=__version__,
        description="Offline-first local model operations cockpit and OpenAI-compatible routing gateway.",
        lifespan=lifespan,
    )
    app.state.localflow = state

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:8787",
            "http://127.0.0.1:8787",
        ],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    def get_state() -> AppState:
        return state

    def _verify_token(
        authorization: str | None,
        app_state: AppState,
        required_scope: Literal["read", "inference", "admin"],
    ) -> None:
        must_auth = (
            not app_state.settings.is_loopback and app_state.settings.lan_token_required
        ) or app_state.require_gateway_auth_on_localhost
        if not must_auth and not authorization:
            return
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing Bearer token for LocalFlow gateway.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        token = authorization.split(" ", 1)[1].strip()
        scope = app_state.store.verify_gateway_token_scope(token) if token else None
        if scope is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or revoked gateway Bearer token.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        if _SCOPE_RANK.get(scope, 0) < _SCOPE_RANK[required_scope]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Token scope '{scope}' cannot invoke '{required_scope}'-scoped endpoints.",
            )

    def verify_gateway_auth(
        authorization: str | None = Header(default=None),
        app_state: AppState = Depends(get_state),
    ) -> None:
        _verify_token(authorization, app_state, required_scope="read")

    def verify_admin_auth(
        authorization: str | None = Header(default=None),
        app_state: AppState = Depends(get_state),
    ) -> None:
        _verify_token(authorization, app_state, required_scope="admin")

    def verify_inference_auth(
        response: Response,
        authorization: str | None = Header(default=None),
        app_state: AppState = Depends(get_state),
    ) -> dict[str, str]:
        _verify_token(authorization, app_state, required_scope="inference")
        rl_headers = app_state.enforce_rate_limit()
        response.headers.update(rl_headers)
        return rl_headers

    @app.get("/health")
    def health(app_state: AppState = Depends(get_state)) -> dict[str, Any]:
        return {
            "status": "ok",
            "service": "localflow-ai",
            "version": __version__,
            "offline_mode": app_state.settings.offline_mode,
            "bind_host": app_state.settings.host,
        }

    # --- Settings & State ---
    @app.get("/api/v1/settings")
    def get_settings(app_state: AppState = Depends(get_state)) -> dict[str, Any]:
        return {
            "offline_mode": app_state.settings.offline_mode,
            "allow_cloud_providers": app_state.settings.allow_cloud_providers,
            "active_profile_id": app_state.active_profile_id,
            "require_gateway_auth_on_localhost": app_state.require_gateway_auth_on_localhost,
            "models_dir": str(app_state.settings.models_dir.resolve()),
            "is_loopback": app_state.settings.is_loopback,
            "host": app_state.settings.host,
            "port": app_state.settings.port,
        }

    @app.patch("/api/v1/settings", dependencies=[Depends(verify_admin_auth)])
    def update_settings(
        body: SettingsUpdateRequest,
        app_state: AppState = Depends(get_state),
    ) -> dict[str, Any]:
        if body.offline_mode is not None:
            app_state.settings.offline_mode = body.offline_mode
            app_state.store.set_setting("offline_mode", str(body.offline_mode).lower())
        if body.allow_cloud_providers is not None:
            app_state.settings.allow_cloud_providers = body.allow_cloud_providers
            app_state.store.set_setting("allow_cloud_providers", str(body.allow_cloud_providers).lower())
        if body.active_profile_id is not None:
            try:
                get_profile_by_id(body.active_profile_id, host_profile=app_state.host_profile)
            except KeyError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            app_state.active_profile_id = body.active_profile_id
            app_state.store.set_setting("active_profile_id", body.active_profile_id)
        return get_settings(app_state)

    # --- Hardware Probe ---
    @app.get("/api/v1/hardware", response_model=HardwareProfile)
    def get_hardware(
        profile_id: str | None = None,
        refresh: bool = False,
        app_state: AppState = Depends(get_state),
    ) -> HardwareProfile:
        if refresh:
            app_state.host_profile = probe_host(app_state.settings.data_dir)
            app_state.store.save_hardware_snapshot(app_state.host_profile)
        try:
            return app_state.current_hardware(profile_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/v1/hardware/profiles", response_model=list[HardwareProfile])
    def list_hardware_profiles(app_state: AppState = Depends(get_state)) -> list[HardwareProfile]:
        return [app_state.host_profile, *get_synthetic_profiles()]

    # --- Runtimes ---
    @app.get("/api/v1/runtimes", response_model=list[RuntimeStatus])
    async def list_runtimes(app_state: AppState = Depends(get_state)) -> list[RuntimeStatus]:
        return await app_state.registry.probe_all()

    @app.get("/api/v1/runtimes/custom", response_model=list[CustomRuntimeConfig])
    def list_custom_runtimes(app_state: AppState = Depends(get_state)) -> list[CustomRuntimeConfig]:
        return app_state.store.list_custom_runtimes()

    @app.post(
        "/api/v1/runtimes/custom",
        response_model=CustomRuntimeConfig,
        status_code=201,
        dependencies=[Depends(verify_admin_auth)],
    )
    def register_custom_runtime(
        body: CustomRuntimeCreate,
        app_state: AppState = Depends(get_state),
    ) -> CustomRuntimeConfig:
        if body.runtime_id in _BUILTIN_RUNTIME_IDS:
            raise HTTPException(
                status_code=400,
                detail=f"Runtime ID '{body.runtime_id}' is reserved for a built-in adapter.",
            )
        parsed = urlparse(body.endpoint.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise HTTPException(
                status_code=400,
                detail="Custom runtime endpoint must be a valid http:// or https:// URL.",
            )
        if app_state.settings.offline_mode and not _is_loopback_host(parsed.hostname):
            raise HTTPException(
                status_code=403,
                detail=(
                    "Offline mode blocks registering non-loopback custom runtime endpoints. "
                    "Use localhost/127.0.0.1 or disable offline mode explicitly."
                ),
            )
        saved = app_state.store.save_custom_runtime(body)
        app_state.registry.register(
            GenericOpenAIAdapter(
                runtime_id=saved.runtime_id,
                display_name=saved.display_name,
                endpoint=saved.endpoint,
                supported_quantizations=saved.supported_quantizations,
            )
        )
        return saved

    @app.delete(
        "/api/v1/runtimes/custom/{runtime_id}",
        status_code=204,
        dependencies=[Depends(verify_admin_auth)],
    )
    def remove_custom_runtime(
        runtime_id: str,
        app_state: AppState = Depends(get_state),
    ) -> Response:
        if runtime_id in _BUILTIN_RUNTIME_IDS:
            raise HTTPException(status_code=400, detail="Cannot delete built-in runtime adapters.")
        deleted = app_state.store.delete_custom_runtime(runtime_id)
        app_state.registry.unregister(runtime_id)
        if not deleted:
            raise HTTPException(status_code=404, detail=f"Custom runtime '{runtime_id}' not found.")
        return Response(status_code=204)

    # --- Model Catalog ---
    @app.get("/api/v1/catalog", response_model=list[ModelCatalogEntry])
    def query_catalog(
        q: str | None = None,
        task: str | None = None,
        modality: str | None = None,
        license_id: str | None = None,
        runtime_id: str | None = None,
        app_state: AppState = Depends(get_state),
    ) -> list[ModelCatalogEntry]:
        return search_offline_catalog(
            query=q,
            task=task,
            modality=modality,
            license_id=license_id,
            runtime_id=runtime_id,
            extra_entries=app_state.store.list_custom_models(),
        )

    @app.post(
        "/api/v1/catalog/custom",
        response_model=ModelCatalogEntry,
        status_code=201,
        dependencies=[Depends(verify_admin_auth)],
    )
    def register_custom_model(
        body: CustomModelCreate,
        app_state: AppState = Depends(get_state),
    ) -> ModelCatalogEntry:
        if get_catalog_entry(body.model_id):
            raise HTTPException(
                status_code=400,
                detail=f"Model ID '{body.model_id}' conflicts with a curated catalog entry.",
            )
        if not body.license_url.startswith("https://"):
            raise HTTPException(status_code=400, detail="License URL must start with https://.")
        norm_lic = body.license_id.strip().lower()
        if norm_lic in {"unknown", "unspecified", "none", "proprietary-unverified"}:
            raise HTTPException(
                status_code=422,
                detail=f"Invalid open license identifier '{body.license_id}'.",
            )
        for url in [
            *([body.download_url] if body.download_url else []),
            *body.extra_urls,
            *([body.mmproj_url] if body.mmproj_url else []),
        ]:
            if not url.startswith(("http://", "https://")):
                raise HTTPException(
                    status_code=400, detail="Download URLs must start with http:// or https://."
                )
        entry = build_custom_catalog_entry(body)
        return app_state.store.save_custom_model(entry)

    @app.delete(
        "/api/v1/catalog/custom/{model_id}",
        status_code=204,
        dependencies=[Depends(verify_admin_auth)],
    )
    def remove_custom_model(
        model_id: str,
        app_state: AppState = Depends(get_state),
    ) -> Response:
        if get_catalog_entry(model_id):
            raise HTTPException(status_code=400, detail="Cannot delete curated built-in catalog models.")
        deleted = app_state.store.delete_custom_model(model_id)
        if not deleted:
            raise HTTPException(status_code=404, detail=f"Custom model '{model_id}' not found.")
        return Response(status_code=204)

    @app.get("/api/v1/catalog/live/huggingface")
    async def lookup_huggingface(
        q: str = "qwen2.5",
        limit: int = 8,
        app_state: AppState = Depends(get_state),
    ) -> dict[str, Any]:
        try:
            items = await fetch_huggingface_models(
                query=q,
                offline_mode=app_state.settings.offline_mode,
                limit=limit,
            )
            return {"source": "huggingface_api", "items": items}
        except OfflineModeBlockedError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Failed to query Hugging Face Hub API: {exc}",
            ) from exc

    @app.post("/api/v1/catalog/inspect-gguf", response_model=GGUFInspectResponse)
    def inspect_local_gguf(
        body: GGUFInspectRequest,
        app_state: AppState = Depends(get_state),
    ) -> GGUFInspectResponse:
        allowed_dir = None if app_state.settings.is_loopback else app_state.settings.models_dir
        try:
            return inspect_gguf_file(body.file_path, allowed_dir=allowed_dir)
        except GGUFValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/v1/catalog/{model_id}", response_model=ModelCatalogEntry)
    def get_model_detail(
        model_id: str,
        app_state: AppState = Depends(get_state),
    ) -> ModelCatalogEntry:
        entry = get_catalog_entry(model_id, extra_entries=app_state.store.list_custom_models())
        if not entry:
            raise HTTPException(status_code=404, detail=f"Model '{model_id}' not found in catalog.")
        return entry

    # --- Fit Advisor ---
    @app.post("/api/v1/advisor/recommend", response_model=FitResponse)
    def advise_fit(
        body: FitRequest,
        app_state: AppState = Depends(get_state),
    ) -> FitResponse:
        try:
            hardware = app_state.current_hardware(body.profile_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        all_models = search_offline_catalog(extra_entries=app_state.store.list_custom_models())
        return recommend_models(hardware=hardware, req=body, catalog=all_models)

    # --- Downloads & Local Artifact Disk Inventory ---
    @app.get("/api/v1/downloads", response_model=list[DownloadJob])
    def list_downloads(app_state: AppState = Depends(get_state)) -> list[DownloadJob]:
        return app_state.store.list_download_jobs()

    @app.get("/api/v1/downloads/local-files", response_model=list[LocalArtifactInfo])
    def get_local_artifacts(app_state: AppState = Depends(get_state)) -> list[LocalArtifactInfo]:
        return list_local_artifacts(app_state.settings.models_dir)

    @app.delete("/api/v1/downloads/local-files", status_code=204, dependencies=[Depends(verify_admin_auth)])
    def remove_local_artifact(
        path: str,
        app_state: AppState = Depends(get_state),
    ) -> Response:
        try:
            deleted = delete_local_artifact(app_state.settings.models_dir, path)
        except DownloadValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not deleted:
            raise HTTPException(status_code=404, detail=f"Artifact '{path}' not found.")
        return Response(status_code=204)

    @app.post(
        "/api/v1/downloads",
        response_model=DownloadJob,
        status_code=201,
        dependencies=[Depends(verify_admin_auth)],
    )
    async def create_download(
        body: DownloadRequest,
        app_state: AppState = Depends(get_state),
    ) -> DownloadJob:
        try:
            return await app_state.downloads.start_download(
                req=body,
                offline_mode=app_state.settings.offline_mode,
            )
        except OfflineModeBlockedError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except LicenseValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except DownloadValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v1/downloads/{job_id}/cancel", response_model=DownloadJob)
    async def cancel_download(
        job_id: str,
        app_state: AppState = Depends(get_state),
    ) -> DownloadJob:
        job = await app_state.downloads.cancel_job(job_id)
        if not job:
            raise HTTPException(status_code=404, detail=f"Download job '{job_id}' not found.")
        return job

    # --- Benchmark Lab ---
    @app.get("/api/v1/benchmarks/suites", response_model=list[BenchmarkSuiteInfo])
    def get_suites(app_state: AppState = Depends(get_state)) -> list[BenchmarkSuiteInfo]:
        return list_benchmark_suites(app_state.store.list_custom_suites())

    @app.post(
        "/api/v1/benchmarks/suites",
        response_model=BenchmarkSuiteInfo,
        status_code=201,
        dependencies=[Depends(verify_admin_auth)],
    )
    def create_custom_suite(
        body: CustomBenchmarkSuiteCreate,
        app_state: AppState = Depends(get_state),
    ) -> BenchmarkSuiteInfo:
        if any(s.suite_id == body.suite_id and not s.is_custom for s in list_benchmark_suites()):
            raise HTTPException(
                status_code=400,
                detail=f"Suite ID '{body.suite_id}' conflicts with a built-in suite.",
            )
        saved = app_state.store.save_custom_suite(body)
        return BenchmarkSuiteInfo(
            suite_id=saved.suite_id,
            name=saved.name,
            task=saved.task,
            description=saved.description,
            case_count=1,
            evaluation_method=f"Custom ({saved.evaluator_type}: {saved.evaluator_arg or 'default'})",
            is_custom=True,
            evaluator_type=saved.evaluator_type,
        )

    @app.delete(
        "/api/v1/benchmarks/suites/{suite_id}",
        status_code=204,
        dependencies=[Depends(verify_admin_auth)],
    )
    def delete_custom_suite(
        suite_id: str,
        app_state: AppState = Depends(get_state),
    ) -> Response:
        ok = app_state.store.delete_custom_suite(suite_id)
        if not ok:
            raise HTTPException(status_code=404, detail=f"Custom suite '{suite_id}' not found.")
        return Response(status_code=204)

    @app.get("/api/v1/benchmarks", response_model=list[BenchmarkRun])
    def list_benchmarks(
        run_mode: str | None = None,
        app_state: AppState = Depends(get_state),
    ) -> list[BenchmarkRun]:
        return app_state.store.list_benchmark_runs(run_mode=run_mode)

    @app.post("/api/v1/benchmarks/run", response_model=BenchmarkRun, status_code=201)
    async def execute_benchmark(
        body: BenchmarkRunRequest,
        app_state: AppState = Depends(get_state),
    ) -> BenchmarkRun:
        adapter = app_state.registry.get(body.runtime_id)
        if not adapter:
            raise HTTPException(status_code=404, detail=f"Unknown runtime '{body.runtime_id}'.")
        try:
            hardware = app_state.current_hardware(body.hardware_profile_id)
            custom_suite = app_state.store.get_custom_suite(body.suite_id)
            run = await run_benchmark_suite(
                adapter=adapter,
                req=body,
                hardware=hardware,
                custom_suite=custom_suite,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except RuntimeAdapterError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        app_state.store.save_benchmark_run(run)
        return run

    @app.post("/api/v1/benchmarks/sweep", response_model=list[BenchmarkRun], status_code=201)
    async def execute_benchmark_sweep(
        body: BenchmarkSweepRequest,
        app_state: AppState = Depends(get_state),
    ) -> list[BenchmarkRun]:
        adapter = app_state.registry.get(body.runtime_id)
        if not adapter:
            raise HTTPException(status_code=404, detail=f"Unknown runtime '{body.runtime_id}'.")
        try:
            hardware = app_state.current_hardware(body.hardware_profile_id)
            custom_suite = app_state.store.get_custom_suite(body.suite_id)
            runs = await run_benchmark_sweep(
                adapter=adapter,
                runtime_id=body.runtime_id,
                model_id=body.model_id,
                quant=body.quant,
                suite_id=body.suite_id,
                contexts=body.contexts,
                hardware=hardware,
                custom_suite=custom_suite,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except RuntimeAdapterError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        for run in runs:
            app_state.store.save_benchmark_run(run)
        return runs

    @app.get("/api/v1/benchmarks/compare", response_model=BenchmarkComparison)
    def compare_benchmarks(
        run_ids: str,
        app_state: AppState = Depends(get_state),
    ) -> BenchmarkComparison:
        ids = [rid.strip() for rid in run_ids.split(",") if rid.strip()]
        runs = app_state.store.get_benchmark_runs_by_ids(ids)
        return compare_benchmark_runs(runs)

    @app.get("/api/v1/benchmarks/export")
    def export_benchmarks(
        format: str = "json",  # noqa: A002
        run_mode: str | None = None,
        app_state: AppState = Depends(get_state),
    ) -> Response:
        runs = app_state.store.list_benchmark_runs(run_mode=run_mode, limit=200)
        if format == "csv":
            return PlainTextResponse(
                content=export_runs_to_csv(runs),
                media_type="text/csv",
                headers={"Content-Disposition": 'attachment; filename="localflow-benchmarks.csv"'},
            )
        if format == "markdown":
            return PlainTextResponse(
                content=export_runs_to_markdown(runs),
                media_type="text/markdown",
                headers={"Content-Disposition": 'attachment; filename="localflow-benchmarks.md"'},
            )
        return Response(
            content=json.dumps([r.model_dump(mode="json") for r in runs], indent=2),
            media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="localflow-benchmarks.json"'},
        )

    @app.get("/api/v1/benchmarks/{run_id}", response_model=BenchmarkRun)
    def get_benchmark(
        run_id: str,
        app_state: AppState = Depends(get_state),
    ) -> BenchmarkRun:
        run = app_state.store.get_benchmark_run(run_id)
        if not run:
            raise HTTPException(status_code=404, detail=f"Benchmark run '{run_id}' not found.")
        return run

    @app.delete(
        "/api/v1/benchmarks/{run_id}",
        status_code=204,
        dependencies=[Depends(verify_admin_auth)],
    )
    def delete_benchmark(
        run_id: str,
        app_state: AppState = Depends(get_state),
    ) -> Response:
        ok = app_state.store.delete_benchmark_run(run_id)
        if not ok:
            raise HTTPException(status_code=404, detail=f"Benchmark run '{run_id}' not found.")
        return Response(status_code=204)

    # --- Telemetry Monitoring ---
    @app.get("/api/v1/telemetry", response_model=TelemetrySnapshot)
    async def get_telemetry(app_state: AppState = Depends(get_state)) -> TelemetrySnapshot:
        runtimes = await app_state.registry.probe_all()
        hardware = app_state.current_hardware()
        snapshot = capture_telemetry(
            hardware=hardware,
            runtimes=runtimes,
            data_dir=app_state.settings.data_dir,
            gateway_rps=app_state.current_rps(),
        )
        app_state.telemetry_history.append(
            TelemetryHistoryPoint(
                captured_at=snapshot.captured_at,
                cpu_percent=float(snapshot.cpu_percent.value or 0.0),
                ram_used_gb=float(snapshot.ram_used_gb.value or 0.0),
                ram_total_gb=float(snapshot.ram_total_gb.value or 0.0),
                gpu_utilization_pct=(
                    float(snapshot.gpu_utilization_pct.value)
                    if snapshot.gpu_utilization_pct.supported
                    and snapshot.gpu_utilization_pct.value is not None
                    else None
                ),
            )
        )
        return snapshot

    @app.get("/api/v1/telemetry/history", response_model=list[TelemetryHistoryPoint])
    def get_telemetry_history(
        app_state: AppState = Depends(get_state),
    ) -> list[TelemetryHistoryPoint]:
        return list(app_state.telemetry_history)

    # --- Routing & Gateway Management ---
    @app.get("/api/v1/routes", response_model=list[RoutingRule])
    def list_routes(app_state: AppState = Depends(get_state)) -> list[RoutingRule]:
        return app_state.store.list_routing_rules()

    @app.post(
        "/api/v1/routes",
        response_model=RoutingRule,
        status_code=201,
        dependencies=[Depends(verify_admin_auth)],
    )
    def create_route(
        body: RoutingRuleCreate,
        app_state: AppState = Depends(get_state),
    ) -> RoutingRule:
        if body.privacy_mode == "cloud_optional" and not app_state.settings.allow_cloud_providers:
            raise HTTPException(
                status_code=403,
                detail="Cloud routes cannot be created while allow_cloud_providers=false.",
            )
        return app_state.store.create_routing_rule(body)

    @app.patch("/api/v1/routes/{rule_id}", dependencies=[Depends(verify_admin_auth)])
    def toggle_route(
        rule_id: str,
        enabled: bool,
        app_state: AppState = Depends(get_state),
    ) -> dict[str, Any]:
        ok = app_state.store.update_routing_rule_enabled(rule_id, enabled)
        if not ok:
            raise HTTPException(status_code=404, detail=f"Routing rule '{rule_id}' not found.")
        return {"rule_id": rule_id, "enabled": enabled}

    @app.delete("/api/v1/routes/{rule_id}", status_code=204, dependencies=[Depends(verify_admin_auth)])
    def delete_route(rule_id: str, app_state: AppState = Depends(get_state)) -> Response:
        ok = app_state.store.delete_routing_rule(rule_id)
        if not ok:
            raise HTTPException(status_code=404, detail=f"Routing rule '{rule_id}' not found.")
        return Response(status_code=204)

    @app.post("/api/v1/routes/explain", response_model=RouteExplainResponse)
    async def explain_route(
        body: RouteExplainRequest,
        app_state: AppState = Depends(get_state),
    ) -> RouteExplainResponse:
        rules = app_state.store.list_routing_rules()
        runtimes = await app_state.registry.probe_all()
        return evaluate_routes(
            req=body,
            rules=rules,
            runtimes=runtimes,
            allow_cloud_providers=app_state.settings.allow_cloud_providers,
        )

    @app.get("/api/v1/gateway/config", response_model=GatewayConfigPublic)
    def get_gateway_config(app_state: AppState = Depends(get_state)) -> GatewayConfigPublic:
        return GatewayConfigPublic(
            bind_host=app_state.settings.host,
            port=app_state.settings.port,
            is_loopback=app_state.settings.is_loopback,
            lan_token_required=app_state.settings.lan_token_required,
            auth_token_count=app_state.store.count_gateway_tokens(),
            offline_mode=app_state.settings.offline_mode,
            allow_cloud_providers=app_state.settings.allow_cloud_providers,
            openai_base_url=f"http://{app_state.settings.host}:{app_state.settings.port}/v1",
        )

    @app.post("/api/v1/gateway/auth-policy", dependencies=[Depends(verify_admin_auth)])
    def update_gateway_auth_policy(
        require_auth_on_localhost: bool,
        app_state: AppState = Depends(get_state),
    ) -> dict[str, bool]:
        if require_auth_on_localhost and app_state.store.count_gateway_tokens() == 0:
            raise HTTPException(
                status_code=400,
                detail="Create at least one gateway token before enabling localhost auth enforcement.",
            )
        app_state.require_gateway_auth_on_localhost = require_auth_on_localhost
        app_state.store.set_setting("require_gateway_auth", "true" if require_auth_on_localhost else "false")
        return {"require_auth_on_localhost": require_auth_on_localhost}

    @app.get("/api/v1/gateway/tokens", response_model=list[GatewayTokenPublic])
    def list_tokens(app_state: AppState = Depends(get_state)) -> list[GatewayTokenPublic]:
        return app_state.store.list_gateway_tokens()

    @app.post(
        "/api/v1/gateway/tokens",
        response_model=GatewayTokenCreated,
        status_code=201,
        dependencies=[Depends(verify_admin_auth)],
    )
    def create_token(
        body: GatewayTokenCreate,
        app_state: AppState = Depends(get_state),
    ) -> GatewayTokenCreated:
        return app_state.store.create_gateway_token(body.label, scope=body.scope)

    @app.delete(
        "/api/v1/gateway/tokens/{token_id}",
        status_code=204,
        dependencies=[Depends(verify_admin_auth)],
    )
    def revoke_token(token_id: str, app_state: AppState = Depends(get_state)) -> Response:
        ok = app_state.store.revoke_gateway_token(token_id)
        if not ok:
            raise HTTPException(status_code=404, detail=f"Token '{token_id}' not found.")
        return Response(status_code=204)

    @app.get("/api/v1/gateway/logs", response_model=list[GatewayLogEntry])
    def list_gateway_logs(app_state: AppState = Depends(get_state)) -> list[GatewayLogEntry]:
        return app_state.store.list_gateway_logs()

    @app.get("/api/v1/gateway/stats", response_model=GatewayStats)
    def get_gateway_stats(app_state: AppState = Depends(get_state)) -> GatewayStats:
        return app_state.store.compute_gateway_stats(app_state.settings.rate_limit_rpm)

    @app.post(
        "/api/v1/gateway/compare",
        response_model=list[GatewayArenaResult],
        dependencies=[Depends(verify_inference_auth)],
    )
    async def gateway_arena_compare(
        body: GatewayArenaRequest,
        app_state: AppState = Depends(get_state),
    ) -> list[GatewayArenaResult]:
        app_state.record_inference_hit()
        messages = [{"role": "user", "content": body.prompt}]

        async def _eval_candidate(cand_runtime: str, cand_model: str) -> GatewayArenaResult:
            adapter = app_state.registry.get(cand_runtime)
            if not adapter:
                return GatewayArenaResult(
                    runtime_id=cand_runtime,
                    model_id=cand_model,
                    run_mode="error",
                    content="",
                    error=f"Runtime '{cand_runtime}' is not registered.",
                )
            run_mode: str = "simulated" if adapter.is_simulated else "real"
            t0 = time.perf_counter()
            try:
                resp = await adapter.chat_completion(
                    model=cand_model,
                    messages=messages,
                    max_tokens=body.max_tokens,
                    temperature=body.temperature,
                )
                timings = resp.get("timings") or {}
                usage = resp.get("usage") or {}
                elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
                app_state.store.record_gateway_log(
                    GatewayLogEntry(
                        log_id=f"gw_{uuid4().hex[:10]}",
                        timestamp=datetime.now(UTC),
                        endpoint="/api/v1/gateway/compare",
                        rule_id="arena",
                        runtime_id=adapter.runtime_id,
                        model_id=cand_model,
                        run_mode=run_mode,  # type: ignore[arg-type]
                        status_code=200,
                        latency_ms=elapsed_ms,
                        prompt_tokens=usage.get("prompt_tokens"),
                        completion_tokens=usage.get("completion_tokens"),
                    )
                )
                return GatewayArenaResult(
                    runtime_id=adapter.runtime_id,
                    model_id=cand_model,
                    run_mode=run_mode,  # type: ignore[arg-type]
                    content=str(resp.get("content", "")),
                    ttft_ms=float(timings.get("ttft_ms") or 0.0),
                    tokens_per_sec=float(timings.get("tokens_per_sec") or 0.0),
                    total_duration_ms=float(timings.get("total_duration_ms") or elapsed_ms),
                )
            except RuntimeAdapterError as exc:
                return GatewayArenaResult(
                    runtime_id=adapter.runtime_id,
                    model_id=cand_model,
                    run_mode="error",
                    content="",
                    error=str(exc),
                )

        return list(
            await asyncio.gather(*[_eval_candidate(c.runtime_id, c.model_id) for c in body.candidates])
        )

    @app.get("/metrics", dependencies=[Depends(verify_gateway_auth)])
    async def prometheus_metrics(app_state: AppState = Depends(get_state)) -> PlainTextResponse:
        runtimes = await app_state.registry.probe_all()
        hardware = app_state.current_hardware()
        telemetry = capture_telemetry(
            hardware=hardware,
            runtimes=runtimes,
            data_dir=app_state.settings.data_dir,
            gateway_rps=app_state.current_rps(),
        )
        gw_stats = app_state.store.compute_gateway_stats(app_state.settings.rate_limit_rpm)
        bench_count = len(app_state.store.list_benchmark_runs(limit=500))
        payload = render_prometheus_metrics(
            telemetry=telemetry,
            runtimes=runtimes,
            gateway_stats=gw_stats,
            benchmark_count=bench_count,
            offline_mode=app_state.settings.offline_mode,
        )
        return PlainTextResponse(
            content=payload,
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )

    # --- OpenAI-compatible Local API Gateway (/v1/*) ---
    @app.get("/v1/models", dependencies=[Depends(verify_gateway_auth)])
    async def openai_list_models(app_state: AppState = Depends(get_state)) -> dict[str, Any]:
        app_state.record_gateway_hit()
        runtimes = await app_state.registry.probe_all()
        data: list[dict[str, Any]] = []
        created_ts = int(datetime.now(UTC).timestamp())
        for rt in runtimes:
            if rt.status != "online":
                continue
            for model in rt.models:
                data.append(
                    {
                        "id": model.id,
                        "object": "model",
                        "created": created_ts,
                        "owned_by": f"localflow:{rt.runtime_id}",
                        "localflow_simulated": rt.is_simulated,
                    }
                )
        return {"object": "list", "data": data}

    @app.post("/v1/chat/completions")
    async def openai_chat_completions(
        request: Request,
        response: Response,
        app_state: AppState = Depends(get_state),
        rl_headers: dict[str, str] = Depends(verify_inference_auth),
    ) -> Any:
        app_state.record_inference_hit()
        t0 = time.perf_counter()
        try:
            payload = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Request body must be valid JSON.") from exc
        if not isinstance(payload, dict):
            raise HTTPException(status_code=400, detail="JSON body must be an object.")
        messages = payload.get("messages")
        if not isinstance(messages, list) or not messages:
            raise HTTPException(status_code=400, detail="'messages' must be a non-empty array.")

        requested_model = str(payload.get("model") or "auto")
        task = str(payload.get("task") or "coding")
        modality = str(payload.get("modality") or "text")
        try:
            context_tokens = int(payload.get("context_tokens") or 4096)
            max_tokens = int(payload.get("max_tokens") or 256)
            temperature = float(payload.get("temperature") or 0.0)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail="Invalid numeric parameter in request.") from exc
        if max_tokens < 1 or max_tokens > 32768 or context_tokens < 1:
            raise HTTPException(status_code=400, detail="'max_tokens' and 'context_tokens' must be positive.")

        latency_pref = str(payload.get("latency_preference") or "balanced")
        privacy_mode = str(payload.get("privacy_mode") or "strict_local")
        stream = bool(payload.get("stream") or False)

        runtimes = await app_state.registry.probe_all()
        rules = app_state.store.list_routing_rules()

        try:
            explain_req = RouteExplainRequest(
                task=task,  # type: ignore[arg-type]
                modality=modality,  # type: ignore[arg-type]
                context_tokens=context_tokens,
                latency_preference=latency_pref,  # type: ignore[arg-type]
                privacy_mode=privacy_mode,  # type: ignore[arg-type]
                requested_model=None if requested_model == "auto" else requested_model,
            )
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail=exc.errors()) from exc

        explain = evaluate_routes(
            req=explain_req,
            rules=rules,
            runtimes=runtimes,
            allow_cloud_providers=app_state.settings.allow_cloud_providers,
        )

        # Allow explicit runtime prefix ("ollama/qwen2.5-coder:7b") OR exact discovered model id
        selected_runtime = explain.selected_runtime
        selected_model = explain.selected_model
        explicit_match = False
        if requested_model != "auto":
            if "/" in requested_model:
                explicit_rt, explicit_model = requested_model.split("/", 1)
                if app_state.registry.get(explicit_rt):
                    selected_runtime = explicit_rt
                    selected_model = explicit_model
                    explicit_match = True
            else:
                for rt in runtimes:
                    if rt.status == "online" and any(m.id == requested_model for m in rt.models):
                        selected_runtime = rt.runtime_id
                        selected_model = requested_model
                        explicit_match = True
                        break

        if not selected_runtime or not selected_model:
            app_state.store.record_gateway_log(
                GatewayLogEntry(
                    log_id=f"gw_{uuid4().hex[:10]}",
                    timestamp=datetime.now(UTC),
                    endpoint="/v1/chat/completions",
                    rule_id=explain.selected_rule_id,
                    runtime_id=None,
                    model_id=requested_model,
                    run_mode="blocked",
                    status_code=503,
                    latency_ms=round((time.perf_counter() - t0) * 1000, 2),
                )
            )
            raise HTTPException(
                status_code=503,
                detail=explain.blocked_reason or "No online runtime matches routing rules.",
            )

        adapter = app_state.registry.get(selected_runtime)
        if not adapter:
            raise HTTPException(status_code=404, detail=f"Runtime '{selected_runtime}' not found.")

        run_mode = "simulated" if adapter.is_simulated else "real"
        headers = {
            "X-LocalFlow-Rule": "explicit" if explicit_match else (explain.selected_rule_id or "explicit"),
            "X-LocalFlow-Runtime": adapter.runtime_id,
            "X-LocalFlow-Mode": run_mode,
            "X-LocalFlow-Fallback": "false"
            if explicit_match
            else ("true" if explain.used_fallback else "false"),
        }

        if stream:
            completion_id = f"chatcmpl-{uuid4().hex[:16]}"
            created_ts = int(datetime.now(UTC).timestamp())
            headers.update(rl_headers)

            async def event_stream() -> AsyncIterator[str]:
                chunk_count = 0
                stream_usage: dict[str, Any] = {}
                first_chunk = {
                    "id": completion_id,
                    "object": "chat.completion.chunk",
                    "created": created_ts,
                    "model": selected_model,
                    "choices": [
                        {
                            "index": 0,
                            "delta": {"role": "assistant", "content": ""},
                            "logprobs": None,
                            "finish_reason": None,
                        }
                    ],
                }
                yield f"data: {json.dumps(first_chunk)}\n\n"
                try:
                    async for part in adapter.stream_chat_completion(
                        model=selected_model,
                        messages=messages,
                        max_tokens=max_tokens,
                        temperature=temperature,
                    ):
                        if part.get("usage"):
                            stream_usage = part["usage"]
                        if part.get("delta"):
                            chunk_count += 1
                        delta_chunk = {
                            "id": completion_id,
                            "object": "chat.completion.chunk",
                            "created": created_ts,
                            "model": selected_model,
                            "choices": [
                                {
                                    "index": 0,
                                    "delta": {"content": part.get("delta", "")},
                                    "logprobs": None,
                                    "finish_reason": None,
                                }
                            ],
                        }
                        yield f"data: {json.dumps(delta_chunk)}\n\n"
                except RuntimeAdapterError as exc:
                    err_chunk = {"error": {"message": str(exc), "type": "runtime_unavailable"}}
                    yield f"data: {json.dumps(err_chunk)}\n\n"
                    yield "data: [DONE]\n\n"
                    app_state.store.record_gateway_log(
                        GatewayLogEntry(
                            log_id=f"gw_{uuid4().hex[:10]}",
                            timestamp=datetime.now(UTC),
                            endpoint="/v1/chat/completions",
                            rule_id=explain.selected_rule_id,
                            runtime_id=adapter.runtime_id,
                            model_id=selected_model,
                            run_mode=run_mode,  # type: ignore[arg-type]
                            status_code=503,
                            latency_ms=round((time.perf_counter() - t0) * 1000, 2),
                        )
                    )
                    return

                end_chunk = {
                    "id": completion_id,
                    "object": "chat.completion.chunk",
                    "created": created_ts,
                    "model": selected_model,
                    "choices": [
                        {
                            "index": 0,
                            "delta": {},
                            "logprobs": None,
                            "finish_reason": "stop",
                        }
                    ],
                }
                yield f"data: {json.dumps(end_chunk)}\n\n"
                yield "data: [DONE]\n\n"
                app_state.store.record_gateway_log(
                    GatewayLogEntry(
                        log_id=f"gw_{uuid4().hex[:10]}",
                        timestamp=datetime.now(UTC),
                        endpoint="/v1/chat/completions",
                        rule_id=explain.selected_rule_id,
                        runtime_id=adapter.runtime_id,
                        model_id=selected_model,
                        run_mode=run_mode,  # type: ignore[arg-type]
                        status_code=200,
                        latency_ms=round((time.perf_counter() - t0) * 1000, 2),
                        prompt_tokens=stream_usage.get("prompt_tokens"),
                        completion_tokens=stream_usage.get("completion_tokens") or max(1, chunk_count),
                    )
                )

            return StreamingResponse(event_stream(), media_type="text/event-stream", headers=headers)

        try:
            result = await adapter.chat_completion(
                model=selected_model,
                messages=messages,
                max_tokens=max_tokens,
                temperature=temperature,
            )
        except RuntimeAdapterError as exc:
            app_state.store.record_gateway_log(
                GatewayLogEntry(
                    log_id=f"gw_{uuid4().hex[:10]}",
                    timestamp=datetime.now(UTC),
                    endpoint="/v1/chat/completions",
                    rule_id=headers["X-LocalFlow-Rule"],
                    runtime_id=adapter.runtime_id,
                    model_id=selected_model,
                    run_mode=run_mode,  # type: ignore[arg-type]
                    status_code=503,
                    latency_ms=round((time.perf_counter() - t0) * 1000, 2),
                )
            )
            raise HTTPException(status_code=503, detail=str(exc)) from exc

        for k, v in headers.items():
            response.headers[k] = v

        usage = result.get("usage") or {}
        app_state.store.record_gateway_log(
            GatewayLogEntry(
                log_id=f"gw_{uuid4().hex[:10]}",
                timestamp=datetime.now(UTC),
                endpoint="/v1/chat/completions",
                rule_id=explain.selected_rule_id,
                runtime_id=adapter.runtime_id,
                model_id=selected_model,
                run_mode=run_mode,  # type: ignore[arg-type]
                status_code=200,
                latency_ms=round((time.perf_counter() - t0) * 1000, 2),
                prompt_tokens=usage.get("prompt_tokens"),
                completion_tokens=usage.get("completion_tokens"),
            )
        )

        return {
            "id": f"chatcmpl-{uuid4().hex[:16]}",
            "object": "chat.completion",
            "created": int(datetime.now(UTC).timestamp()),
            "model": selected_model,
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": result.get("content", "")},
                    "finish_reason": result.get("finish_reason", "stop"),
                }
            ],
            "usage": usage,
            "localflow": {
                "runtime_id": adapter.runtime_id,
                "run_mode": run_mode,
                "rule_id": explain.selected_rule_id,
                "used_fallback": explain.used_fallback,
                "timings": result.get("timings"),
            },
        }

    @app.post("/v1/embeddings", dependencies=[Depends(verify_inference_auth)])
    async def openai_embeddings(
        request: Request,
        app_state: AppState = Depends(get_state),
    ) -> dict[str, Any]:
        app_state.record_inference_hit()
        try:
            payload = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Request body must be valid JSON.") from exc
        if not isinstance(payload, dict):
            raise HTTPException(status_code=400, detail="JSON body must be an object.")
        input_val = payload.get("input")
        if not input_val:
            raise HTTPException(status_code=400, detail="'input' field is required.")
        requested_model = str(payload.get("model") or "auto")
        runtime_id = "simulated"
        model_id = "nomic-embed-text-v1.5"
        if "/" in requested_model:
            runtime_id, model_id = requested_model.split("/", 1)
        else:
            runtimes = await app_state.registry.probe_all()
            explain = evaluate_routes(
                req=RouteExplainRequest(
                    task="embeddings",
                    modality="embeddings",
                    context_tokens=512,
                    latency_preference="fastest",
                    privacy_mode="strict_local",
                ),
                rules=app_state.store.list_routing_rules(),
                runtimes=runtimes,
                allow_cloud_providers=app_state.settings.allow_cloud_providers,
            )
            if explain.selected_runtime and explain.selected_model:
                runtime_id = explain.selected_runtime
                model_id = explain.selected_model

        adapter = app_state.registry.get(runtime_id)
        if not adapter:
            raise HTTPException(status_code=404, detail=f"Runtime '{runtime_id}' not found.")
        try:
            return await adapter.create_embedding(model=model_id, input_text=input_val)
        except CapabilityNotSupportedError as exc:
            raise HTTPException(status_code=501, detail=str(exc)) from exc
        except RuntimeAdapterError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    # Optional static UI mounting for single-command production runs
    resolved_static = static_dir or (Path(__file__).resolve().parents[2] / "frontend" / "dist")
    if resolved_static.exists() and (resolved_static / "index.html").exists():
        assets_dir = resolved_static / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        @app.get("/", include_in_schema=False)
        @app.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str = "") -> FileResponse:
            static_root = resolved_static.resolve()
            if full_path:
                candidate = (static_root / full_path).resolve()
                if candidate.is_relative_to(static_root) and candidate.exists() and candidate.is_file():
                    return FileResponse(candidate)
            return FileResponse(static_root / "index.html")

    return app
