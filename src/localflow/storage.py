"""SQLite persistence layer for LocalFlow AI.

Stores hardware snapshots, benchmark metadata, routing rules, download jobs,
hashed gateway API tokens, and metadata-only gateway logs. Private prompt
contents are NEVER stored in SQLite by default.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from localflow.schemas import (
    BenchmarkRun,
    CustomBenchmarkSuite,
    CustomBenchmarkSuiteCreate,
    CustomRuntimeConfig,
    CustomRuntimeCreate,
    DownloadJob,
    GatewayLogEntry,
    GatewayStats,
    GatewayTokenCreated,
    GatewayTokenPublic,
    HardwareProfile,
    ModelCatalogEntry,
    RoutingRule,
    RoutingRuleCreate,
    TokenScope,
)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def hash_token(plaintext: str) -> str:
    return hashlib.sha256(plaintext.encode("utf-8")).hexdigest()


class LocalFlowStore:
    """Thread-safe SQLite store using WAL mode and explicit parameterized queries."""

    SCHEMA_VERSION = 3

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS schema_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS app_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS hardware_snapshots (
                    snapshot_id TEXT PRIMARY KEY,
                    profile_id TEXT NOT NULL,
                    is_synthetic INTEGER NOT NULL,
                    probed_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS benchmark_runs (
                    run_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    run_mode TEXT NOT NULL,
                    runtime_id TEXT NOT NULL,
                    model_id TEXT NOT NULL,
                    quant TEXT NOT NULL,
                    suite_id TEXT NOT NULL,
                    hardware_profile_id TEXT NOT NULL,
                    avg_ttft_ms REAL NOT NULL,
                    avg_tps REAL NOT NULL,
                    quality_score REAL NOT NULL,
                    payload_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS routing_rules (
                    rule_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    priority INTEGER NOT NULL,
                    enabled INTEGER NOT NULL,
                    task TEXT NOT NULL,
                    modality TEXT NOT NULL,
                    max_context INTEGER NOT NULL,
                    latency_preference TEXT NOT NULL,
                    privacy_mode TEXT NOT NULL,
                    target_runtime TEXT NOT NULL,
                    target_model TEXT NOT NULL,
                    fallback_runtime TEXT,
                    fallback_model TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS download_jobs (
                    job_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    model_id TEXT NOT NULL,
                    quant TEXT NOT NULL,
                    runtime_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS gateway_tokens (
                    token_id TEXT PRIMARY KEY,
                    label TEXT NOT NULL,
                    prefix TEXT NOT NULL,
                    scope TEXT NOT NULL DEFAULT 'inference',
                    token_hash TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL,
                    last_used_at TEXT
                );

                CREATE TABLE IF NOT EXISTS gateway_audit_logs (
                    log_id TEXT PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    endpoint TEXT NOT NULL,
                    rule_id TEXT,
                    runtime_id TEXT,
                    model_id TEXT,
                    run_mode TEXT NOT NULL,
                    status_code INTEGER NOT NULL,
                    latency_ms REAL NOT NULL,
                    prompt_tokens INTEGER,
                    completion_tokens INTEGER,
                    privacy_note TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS custom_runtimes (
                    runtime_id TEXT PRIMARY KEY,
                    display_name TEXT NOT NULL,
                    endpoint TEXT NOT NULL,
                    supported_quantizations_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS custom_suites (
                    suite_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    task TEXT NOT NULL,
                    description TEXT NOT NULL,
                    prompt TEXT NOT NULL,
                    evaluator_type TEXT NOT NULL,
                    evaluator_arg TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS custom_models (
                    model_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );
                """
            )
            cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(gateway_tokens)").fetchall()}
            if "scope" not in cols:
                conn.execute("ALTER TABLE gateway_tokens ADD COLUMN scope TEXT NOT NULL DEFAULT 'inference'")
            conn.execute(
                "INSERT OR REPLACE INTO schema_meta (key, value) VALUES (?, ?)",
                ("schema_version", str(self.SCHEMA_VERSION)),
            )

    def get_setting(self, key: str, default: str | None = None) -> str | None:
        with self._connect() as conn:
            row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
            return str(row["value"]) if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO app_settings (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value,
                    updated_at = excluded.updated_at
                """,
                (key, value, _utc_now()),
            )

    def save_hardware_snapshot(self, profile: HardwareProfile) -> str:
        snapshot_id = f"hw_{uuid4().hex[:12]}"
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO hardware_snapshots
                    (snapshot_id, profile_id, is_synthetic, probed_at, payload_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    snapshot_id,
                    profile.profile_id,
                    1 if profile.is_synthetic else 0,
                    profile.probed_at.isoformat(),
                    profile.model_dump_json(),
                ),
            )
        return snapshot_id

    def list_hardware_snapshots(self, limit: int = 10) -> list[HardwareProfile]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM hardware_snapshots ORDER BY probed_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [HardwareProfile.model_validate_json(row["payload_json"]) for row in rows]

    def save_benchmark_run(self, run: BenchmarkRun) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO benchmark_runs (
                    run_id, created_at, run_mode, runtime_id, model_id, quant,
                    suite_id, hardware_profile_id, avg_ttft_ms, avg_tps,
                    quality_score, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run.run_id,
                    run.created_at.isoformat(),
                    run.run_mode,
                    run.runtime_id,
                    run.model_id,
                    run.quant,
                    run.suite_id,
                    run.hardware_profile_id,
                    run.avg_ttft_ms,
                    run.avg_tps,
                    run.quality_score,
                    run.model_dump_json(),
                ),
            )

    def list_benchmark_runs(self, run_mode: str | None = None, limit: int = 50) -> list[BenchmarkRun]:
        with self._connect() as conn:
            if run_mode:
                rows = conn.execute(
                    """
                    SELECT payload_json FROM benchmark_runs
                    WHERE run_mode = ?
                    ORDER BY created_at DESC LIMIT ?
                    """,
                    (run_mode, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT payload_json FROM benchmark_runs ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [BenchmarkRun.model_validate_json(row["payload_json"]) for row in rows]

    def get_benchmark_run(self, run_id: str) -> BenchmarkRun | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM benchmark_runs WHERE run_id = ?",
                (run_id,),
            ).fetchone()
        return BenchmarkRun.model_validate_json(row["payload_json"]) if row else None

    def delete_benchmark_run(self, run_id: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM benchmark_runs WHERE run_id = ?", (run_id,))
            return cursor.rowcount > 0

    def get_benchmark_runs_by_ids(self, run_ids: list[str]) -> list[BenchmarkRun]:
        if not run_ids:
            return []
        placeholders = ",".join("?" for _ in run_ids)
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT payload_json FROM benchmark_runs WHERE run_id IN ({placeholders})",  # noqa: S608
                tuple(run_ids),
            ).fetchall()
        return [BenchmarkRun.model_validate_json(row["payload_json"]) for row in rows]

    def ensure_default_routing_rules(self) -> None:
        with self._connect() as conn:
            count_row = conn.execute("SELECT COUNT(*) AS cnt FROM routing_rules").fetchone()
            if count_row and int(count_row["cnt"]) > 0:
                return
        defaults = [
            RoutingRuleCreate(
                name="Local Coding Specialist",
                priority=10,
                enabled=True,
                task="coding",
                modality="text",
                max_context=16384,
                latency_preference="balanced",
                privacy_mode="strict_local",
                target_runtime="ollama",
                target_model="qwen2.5-coder:7b",
                fallback_runtime="simulated",
                fallback_model="qwen2.5-coder:7b-q4_k_m",
            ),
            RoutingRuleCreate(
                name="Fast General Chat",
                priority=20,
                enabled=True,
                task="chat",
                modality="text",
                max_context=8192,
                latency_preference="fastest",
                privacy_mode="strict_local",
                target_runtime="llamacpp",
                target_model="phi-4-mini-instruct-q4_k_m",
                fallback_runtime="simulated",
                fallback_model="phi-4-mini-3.8b-q4_k_m",
            ),
            RoutingRuleCreate(
                name="Embeddings Local Route",
                priority=30,
                enabled=True,
                task="embeddings",
                modality="embeddings",
                max_context=8192,
                latency_preference="any",
                privacy_mode="strict_local",
                target_runtime="ollama",
                target_model="nomic-embed-text",
                fallback_runtime="simulated",
                fallback_model="nomic-embed-text-v1.5",
            ),
            RoutingRuleCreate(
                name="Default Local Catch-All",
                priority=900,
                enabled=True,
                task="any",
                modality="text",
                max_context=32768,
                latency_preference="any",
                privacy_mode="strict_local",
                target_runtime="simulated",
                target_model="llama-3.1-8b-instruct-q4_k_m",
                fallback_runtime=None,
                fallback_model=None,
            ),
        ]
        for rule in defaults:
            self.create_routing_rule(rule)

    def create_routing_rule(self, rule: RoutingRuleCreate) -> RoutingRule:
        rule_id = f"rule_{uuid4().hex[:10]}"
        now = datetime.now(UTC)
        stored = RoutingRule(**rule.model_dump(), rule_id=rule_id, created_at=now)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO routing_rules (
                    rule_id, name, priority, enabled, task, modality, max_context,
                    latency_preference, privacy_mode, target_runtime, target_model,
                    fallback_runtime, fallback_model, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    stored.rule_id,
                    stored.name,
                    stored.priority,
                    1 if stored.enabled else 0,
                    stored.task,
                    stored.modality,
                    stored.max_context,
                    stored.latency_preference,
                    stored.privacy_mode,
                    stored.target_runtime,
                    stored.target_model,
                    stored.fallback_runtime,
                    stored.fallback_model,
                    stored.created_at.isoformat(),
                ),
            )
        return stored

    def list_routing_rules(self) -> list[RoutingRule]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM routing_rules ORDER BY priority ASC, created_at ASC"
            ).fetchall()
        rules: list[RoutingRule] = []
        for row in rows:
            data: dict[str, Any] = dict(row)
            data["enabled"] = bool(data["enabled"])
            data["created_at"] = datetime.fromisoformat(str(data["created_at"]))
            rules.append(RoutingRule.model_validate(data))
        return rules

    def delete_routing_rule(self, rule_id: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM routing_rules WHERE rule_id = ?", (rule_id,))
            return cursor.rowcount > 0

    def update_routing_rule_enabled(self, rule_id: str, enabled: bool) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE routing_rules SET enabled = ? WHERE rule_id = ?",
                (1 if enabled else 0, rule_id),
            )
            return cursor.rowcount > 0

    def save_download_job(self, job: DownloadJob) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO download_jobs (
                    job_id, status, model_id, quant, runtime_id,
                    created_at, updated_at, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job.job_id,
                    job.status,
                    job.model_id,
                    job.quant,
                    job.runtime_id,
                    job.created_at.isoformat(),
                    job.updated_at.isoformat(),
                    job.model_dump_json(),
                ),
            )

    def get_download_job(self, job_id: str) -> DownloadJob | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM download_jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
        return DownloadJob.model_validate_json(row["payload_json"]) if row else None

    def list_download_jobs(self, limit: int = 25) -> list[DownloadJob]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM download_jobs ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [DownloadJob.model_validate_json(row["payload_json"]) for row in rows]

    def create_gateway_token(
        self,
        label: str,
        scope: TokenScope = "inference",
    ) -> GatewayTokenCreated:
        token_id = f"tok_{uuid4().hex[:10]}"
        plaintext = f"lf_{secrets.token_urlsafe(24)}"
        prefix = plaintext[:10]
        now = datetime.now(UTC)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO gateway_tokens (token_id, label, prefix, scope, token_hash, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (token_id, label, prefix, scope, hash_token(plaintext), now.isoformat()),
            )
        return GatewayTokenCreated(
            token_id=token_id,
            label=label,
            prefix=prefix,
            scope=scope,
            created_at=now,
            last_used_at=None,
            plaintext_token=plaintext,
        )

    def register_bootstrap_token(self, plaintext: str) -> None:
        token_hash = hash_token(plaintext)
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT token_id FROM gateway_tokens WHERE token_hash = ?", (token_hash,)
            ).fetchone()
            if existing:
                return
            conn.execute(
                """
                INSERT INTO gateway_tokens (token_id, label, prefix, scope, token_hash, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    f"tok_{uuid4().hex[:10]}",
                    "bootstrap-env-token",
                    plaintext[:10],
                    "admin",
                    token_hash,
                    _utc_now(),
                ),
            )

    def verify_gateway_token_scope(self, plaintext: str) -> TokenScope | None:
        token_hash = hash_token(plaintext)
        with self._connect() as conn:
            row = conn.execute(
                "SELECT token_id, scope FROM gateway_tokens WHERE token_hash = ?", (token_hash,)
            ).fetchone()
            if not row:
                return None
            conn.execute(
                "UPDATE gateway_tokens SET last_used_at = ? WHERE token_id = ?",
                (_utc_now(), row["token_id"]),
            )
            scope = str(row["scope"] or "inference")
            if scope in {"inference", "read", "admin"}:
                return scope  # type: ignore[return-value]
            return "inference"

    def verify_gateway_token(self, plaintext: str) -> bool:
        return self.verify_gateway_token_scope(plaintext) is not None

    def list_gateway_tokens(self) -> list[GatewayTokenPublic]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT token_id, label, prefix, scope, created_at, last_used_at
                FROM gateway_tokens ORDER BY created_at DESC
                """
            ).fetchall()
        result: list[GatewayTokenPublic] = []
        for row in rows:
            scope = str(row["scope"] or "inference")
            result.append(
                GatewayTokenPublic(
                    token_id=str(row["token_id"]),
                    label=str(row["label"]),
                    prefix=str(row["prefix"]),
                    scope=scope if scope in {"inference", "read", "admin"} else "inference",  # type: ignore[arg-type]
                    created_at=datetime.fromisoformat(str(row["created_at"])),
                    last_used_at=(
                        datetime.fromisoformat(str(row["last_used_at"])) if row["last_used_at"] else None
                    ),
                )
            )
        return result

    def revoke_gateway_token(self, token_id: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM gateway_tokens WHERE token_id = ?", (token_id,))
            return cursor.rowcount > 0

    def count_gateway_tokens(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM gateway_tokens").fetchone()
            return int(row["cnt"]) if row else 0

    def record_gateway_log(self, entry: GatewayLogEntry) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO gateway_audit_logs (
                    log_id, timestamp, endpoint, rule_id, runtime_id, model_id,
                    run_mode, status_code, latency_ms, prompt_tokens,
                    completion_tokens, privacy_note
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry.log_id,
                    entry.timestamp.isoformat(),
                    entry.endpoint,
                    entry.rule_id,
                    entry.runtime_id,
                    entry.model_id,
                    entry.run_mode,
                    entry.status_code,
                    entry.latency_ms,
                    entry.prompt_tokens,
                    entry.completion_tokens,
                    entry.privacy_note,
                ),
            )

    def list_gateway_logs(self, limit: int = 30) -> list[GatewayLogEntry]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM gateway_audit_logs ORDER BY timestamp DESC LIMIT ?",
                (limit,),
            ).fetchall()
        logs: list[GatewayLogEntry] = []
        for row in rows:
            data = dict(row)
            data["timestamp"] = datetime.fromisoformat(str(data["timestamp"]))
            logs.append(GatewayLogEntry.model_validate(data))
        return logs

    def compute_gateway_stats(self, rate_limit_rpm: int) -> GatewayStats:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT runtime_id, run_mode, status_code, latency_ms FROM gateway_audit_logs"
            ).fetchall()
        if not rows:
            return GatewayStats(
                total_requests=0,
                real_requests=0,
                simulated_requests=0,
                blocked_requests=0,
                error_requests=0,
                p50_latency_ms=0.0,
                p95_latency_ms=0.0,
                rate_limit_rpm=rate_limit_rpm,
                by_runtime={},
            )
        latencies = sorted(float(r["latency_ms"]) for r in rows)
        n = len(latencies)
        p50 = round(latencies[int(0.5 * (n - 1))], 2)
        p95 = round(latencies[min(n - 1, int(0.95 * (n - 1)))], 2)
        by_runtime: dict[str, int] = {}
        real_cnt = 0
        sim_cnt = 0
        blocked_cnt = 0
        err_cnt = 0
        for row in rows:
            mode = str(row["run_mode"])
            if mode == "real":
                real_cnt += 1
            elif mode == "simulated":
                sim_cnt += 1
            else:
                blocked_cnt += 1
            if int(row["status_code"]) >= 400:
                err_cnt += 1
            rt = str(row["runtime_id"] or "blocked")
            by_runtime[rt] = by_runtime.get(rt, 0) + 1
        return GatewayStats(
            total_requests=n,
            real_requests=real_cnt,
            simulated_requests=sim_cnt,
            blocked_requests=blocked_cnt,
            error_requests=err_cnt,
            p50_latency_ms=p50,
            p95_latency_ms=p95,
            rate_limit_rpm=rate_limit_rpm,
            by_runtime=by_runtime,
        )

    def save_custom_runtime(self, item: CustomRuntimeCreate) -> CustomRuntimeConfig:
        now = datetime.now(UTC)
        stored = CustomRuntimeConfig(**item.model_dump(), created_at=now)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO custom_runtimes (
                    runtime_id, display_name, endpoint, supported_quantizations_json, created_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    stored.runtime_id,
                    stored.display_name,
                    stored.endpoint,
                    json.dumps(stored.supported_quantizations),
                    stored.created_at.isoformat(),
                ),
            )
        return stored

    def list_custom_runtimes(self) -> list[CustomRuntimeConfig]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM custom_runtimes ORDER BY created_at ASC").fetchall()
        items: list[CustomRuntimeConfig] = []
        for row in rows:
            items.append(
                CustomRuntimeConfig(
                    runtime_id=str(row["runtime_id"]),
                    display_name=str(row["display_name"]),
                    endpoint=str(row["endpoint"]),
                    supported_quantizations=json.loads(str(row["supported_quantizations_json"])),
                    created_at=datetime.fromisoformat(str(row["created_at"])),
                )
            )
        return items

    def delete_custom_runtime(self, runtime_id: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM custom_runtimes WHERE runtime_id = ?", (runtime_id,))
            return cursor.rowcount > 0

    def save_custom_suite(self, item: CustomBenchmarkSuiteCreate) -> CustomBenchmarkSuite:
        now = datetime.now(UTC)
        stored = CustomBenchmarkSuite(**item.model_dump(), created_at=now)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO custom_suites (
                    suite_id, name, task, description, prompt, evaluator_type, evaluator_arg, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    stored.suite_id,
                    stored.name,
                    stored.task,
                    stored.description,
                    stored.prompt,
                    stored.evaluator_type,
                    stored.evaluator_arg,
                    stored.created_at.isoformat(),
                ),
            )
        return stored

    def list_custom_suites(self) -> list[CustomBenchmarkSuite]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM custom_suites ORDER BY created_at ASC").fetchall()
        return [
            CustomBenchmarkSuite(
                suite_id=str(row["suite_id"]),
                name=str(row["name"]),
                task=str(row["task"]),  # type: ignore[arg-type]
                description=str(row["description"]),
                prompt=str(row["prompt"]),
                evaluator_type=str(row["evaluator_type"]),  # type: ignore[arg-type]
                evaluator_arg=str(row["evaluator_arg"]),
                created_at=datetime.fromisoformat(str(row["created_at"])),
            )
            for row in rows
        ]

    def get_custom_suite(self, suite_id: str) -> CustomBenchmarkSuite | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM custom_suites WHERE suite_id = ?", (suite_id,)).fetchone()
        if not row:
            return None
        return CustomBenchmarkSuite(
            suite_id=str(row["suite_id"]),
            name=str(row["name"]),
            task=str(row["task"]),  # type: ignore[arg-type]
            description=str(row["description"]),
            prompt=str(row["prompt"]),
            evaluator_type=str(row["evaluator_type"]),  # type: ignore[arg-type]
            evaluator_arg=str(row["evaluator_arg"]),
            created_at=datetime.fromisoformat(str(row["created_at"])),
        )

    def delete_custom_suite(self, suite_id: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM custom_suites WHERE suite_id = ?", (suite_id,))
            return cursor.rowcount > 0

    def save_custom_model(self, entry: ModelCatalogEntry) -> ModelCatalogEntry:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO custom_models (model_id, created_at, payload_json)
                VALUES (?, ?, ?)
                """,
                (entry.model_id, _utc_now(), entry.model_dump_json()),
            )
        return entry

    def list_custom_models(self) -> list[ModelCatalogEntry]:
        with self._connect() as conn:
            rows = conn.execute("SELECT payload_json FROM custom_models ORDER BY created_at ASC").fetchall()
        return [ModelCatalogEntry.model_validate_json(row["payload_json"]) for row in rows]

    def get_custom_model(self, model_id: str) -> ModelCatalogEntry | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM custom_models WHERE model_id = ?", (model_id,)
            ).fetchone()
        return ModelCatalogEntry.model_validate_json(row["payload_json"]) if row else None

    def delete_custom_model(self, model_id: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM custom_models WHERE model_id = ?", (model_id,))
            return cursor.rowcount > 0

    def dump_export_summary(self) -> dict[str, Any]:
        return {
            "schema_version": self.SCHEMA_VERSION,
            "benchmark_count": len(self.list_benchmark_runs(limit=500)),
            "routing_rules": len(self.list_routing_rules()),
            "gateway_tokens": self.count_gateway_tokens(),
            "custom_models": len(self.list_custom_models()),
            "custom_runtimes": len(self.list_custom_runtimes()),
            "custom_suites": len(self.list_custom_suites()),
        }
