"""Health, provider readiness, and chaos switch endpoints."""

from __future__ import annotations

import os
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.clock import get_offset_seconds, sim_now
from app.core.db import get_db
from app.core.settings import get_settings
from app.gateway.cassette import CassetteStore
from app.gateway.chaos import ChaosState, get_chaos_state, set_chaos_state
from app.gateway.slots import load_gateway_config

router = APIRouter(prefix="/api", tags=["health"])


class ChaosUpdateRequest(BaseModel):
    preset: str | None = None
    all_ai_off: bool | None = None
    vision_off: bool | None = None
    judge_off: bool | None = None
    writer_off: bool | None = None
    registries_off: bool | None = None
    sanctions_unavailable: bool | None = None
    disabled_providers: list[str] | None = None


@router.get("/health")
def health(session: Session = Depends(get_db)) -> dict[str, Any]:
    settings = get_settings()
    db_ok = True
    try:
        session.execute(text("SELECT 1"))
    except Exception:
        db_ok = False

    data_dir = settings.resolve_path(settings.data_dir)
    ifsc_ok = (data_dir / "reference" / "ifsc" / "IFSC.csv").exists()
    sanctions_ok = (data_dir / "reference" / "sanctions" / "seeded_fictional").exists()

    cfg = load_gateway_config(settings.resolve_path(settings.providers_yaml))
    providers_status = {}
    for name, p in cfg.providers.items():
        if p.dev_only:
            continue
        has_key = bool(os.environ.get(p.api_key_env, "") or getattr(settings, p.api_key_env.lower(), ""))
        providers_status[name] = {
            "family": p.family,
            "model": p.model,
            "vision": p.vision,
            "key_configured": has_key,
        }

    cassettes = CassetteStore(settings.resolve_path(settings.cassette_dir))
    chaos = get_chaos_state(session)

    return {
        "status": "ok" if db_ok else "degraded",
        "db_ok": db_ok,
        "llm_mode": settings.llm_mode,
        "reference_data": {"ifsc": ifsc_ok, "sanctions_fictional": sanctions_ok},
        "providers": providers_status,
        "cassette_count": cassettes.count(),
        "chaos": chaos.model_dump(),
        "sim_clock": {
            "now": sim_now(session).isoformat(),
            "offset_seconds": get_offset_seconds(session),
        },
    }


@router.post("/chaos")
def update_chaos(body: ChaosUpdateRequest, session: Session = Depends(get_db)) -> dict[str, Any]:
    if body.preset is not None:
        new_state = ChaosState.from_preset(body.preset)
    else:
        cur = get_chaos_state(session)
        data = cur.model_dump()
        for field in (
            "all_ai_off",
            "vision_off",
            "judge_off",
            "writer_off",
            "registries_off",
            "sanctions_unavailable",
            "disabled_providers",
        ):
            val = getattr(body, field)
            if val is not None:
                data[field] = val
        new_state = ChaosState(**data)
    saved = set_chaos_state(session, new_state)
    return {"chaos": saved.model_dump()}
