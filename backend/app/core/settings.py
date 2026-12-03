"""Application settings loaded from environment and .env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Literal["dev", "prod"] = "dev"
    public_base_url: str = "http://localhost:8000"
    database_url: str = f"sqlite:///{(PROJECT_ROOT / 'vendorgate.db').as_posix()}"
    storage_backend: Literal["fs", "bucket"] = "fs"
    storage_dir: Path = PROJECT_ROOT / "storage"
    data_dir: Path = PROJECT_ROOT / "data"
    models_dir: Path = PROJECT_ROOT / "models"
    policy_dir: Path = PROJECT_ROOT / "backend" / "policies"
    cassette_dir: Path = PROJECT_ROOT / "fixtures" / "cassettes"
    local_models: Literal["on", "off"] = "on"

    # Secrets
    hmac_key: str = "dev-hmac-secret-change-in-prod-32bytes"
    token_secret: str = "dev-token-secret-change-in-prod-32bytes"

    # LLM Gateway
    llm_mode: Literal["LIVE", "CACHED", "REPLAY"] = "LIVE"
    providers_yaml: Path = PROJECT_ROOT / "backend" / "providers.yaml"
    chaos_default: str = "none"

    # API Keys (read only from env/.env, never logged or serialized)
    gemini_api_key_1: str = Field(default="", repr=False)
    gemini_api_key_2: str = Field(default="", repr=False)
    nvidia_api_key: str = Field(default="", repr=False)
    groq_api_key: str = Field(default="", repr=False)
    xai_api_key: str = Field(default="", repr=False)

    # Optional email
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_pass: str = Field(default="", repr=False)
    demo_inbox_to: str = ""

    # Misc
    sim_clock_epoch: str = ""
    engine_version: str = "0.1.0"

    def resolve_path(self, path: Path) -> Path:
        if path.is_absolute():
            return path
        return (PROJECT_ROOT / path).resolve()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
