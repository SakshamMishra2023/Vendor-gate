"""Capability slot definitions and providers.yaml loader."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field


class Slot(StrEnum):
    V1 = "V1"  # Vision extractor
    Q1 = "Q1"  # Independent verifier (different family from V1)
    T1 = "T1"  # Structured reasoner
    W1 = "W1"  # Vendor communication writer
    O1 = "O1"  # Optional OCR with boxes
    A1 = "A1"  # Dev-time only synthetic data generation


class ProviderConfig(BaseModel):
    name: str
    adapter: Literal["openai_compat", "gemini_native"]
    family: str
    base_url: str
    model: str
    api_key_env: str
    vision: bool = False
    rpm: int = 30
    dev_only: bool = False
    notes: str = ""


class SlotConfig(BaseModel):
    timeout_s: float = 12.0
    hedge_after_ms: int | None = None
    schema_required: bool = True
    providers: list[str] = Field(default_factory=list)
    fallback: str | None = None


class BreakerConfig(BaseModel):
    failures: int = 3
    window_s: int = 60
    cooldown_s: int = 30


class GatewayConfig(BaseModel):
    slots: dict[str, SlotConfig]
    providers: dict[str, ProviderConfig]
    breaker: BreakerConfig = Field(default_factory=BreakerConfig)


def load_gateway_config(path: Path) -> GatewayConfig:
    raw: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    providers = {
        name: ProviderConfig(name=name, **cfg)
        for name, cfg in raw.get("providers", {}).items()
    }
    slots = {name: SlotConfig(**cfg) for name, cfg in raw.get("slots", {}).items()}
    breaker = BreakerConfig(**raw.get("breaker", {}))
    return GatewayConfig(slots=slots, providers=providers, breaker=breaker)
