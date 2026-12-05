"""Runtime settings and security defaults for LocalFlow AI."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables and optional .env file."""

    model_config = SettingsConfigDict(
        env_prefix="LOCALFLOW_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    host: str = Field(default="127.0.0.1", description="Bind host; defaults strictly to localhost.")
    port: int = Field(default=8787, ge=1, le=65535)
    offline_mode: bool = Field(
        default=True,
        description="Blocks outbound Hugging Face or remote catalog requests when true.",
    )
    data_dir: Path = Field(default=Path(".localflow"))
    models_dir: Path = Field(default=Path(".localflow/models"))

    ollama_url: str = Field(default="http://127.0.0.1:11434")
    llamacpp_url: str = Field(default="http://127.0.0.1:8080")
    lmstudio_url: str = Field(default="http://127.0.0.1:1234")
    vllm_url: str = Field(default="http://127.0.0.1:8000")
    mlx_url: str = Field(default="http://127.0.0.1:8081")
    lmstudio_token: str | None = Field(default=None)

    allow_cloud_providers: bool = Field(
        default=False,
        description="Must remain false unless user explicitly configures cloud fallback.",
    )
    enable_simulated_runtime: bool = Field(default=True)
    lan_token_required: bool = Field(
        default=True,
        description="Require bearer token authentication whenever bound outside loopback.",
    )
    bootstrap_token: str | None = Field(default=None)
    rate_limit_rpm: int = Field(default=120, ge=0, le=10000)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    @field_validator("host")
    @classmethod
    def validate_host(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Host cannot be empty.")
        return cleaned

    @property
    def db_path(self) -> Path:
        return self.data_dir / "localflow.db"

    @property
    def is_loopback(self) -> bool:
        return self.host in {"127.0.0.1", "localhost", "::1"}

    def ensure_directories(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.models_dir.mkdir(parents=True, exist_ok=True)
