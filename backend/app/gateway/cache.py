"""DB-backed deterministic LLM response cache keyed by sha256(slot, prompt_version, inputs)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy.orm import Session

from app.models.contracts import LLMInputs
from app.models.orm import LLMCacheORM


def compute_cache_key(slot: str, schema_name: str, inputs: LLMInputs) -> str:
    canonical = json.dumps(
        {
            "slot": slot,
            "schema": schema_name,
            "prompt_version": inputs.prompt_version,
            "system_prompt": inputs.system_prompt,
            "user_prompt": inputs.user_prompt,
            "images_sha256": [hashlib.sha256(img.encode("utf-8")).hexdigest() for img in inputs.images_base64],
            "temperature": inputs.temperature,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def get_cached_response(session: Session, cache_key: str) -> dict[str, Any] | None:
    row = session.get(LLMCacheORM, cache_key)
    if row is None:
        return None
    return {
        "data": json.loads(row.response_json),
        "provider": row.provider,
        "model": row.model,
        "latency_ms": row.latency_ms,
    }


def put_cached_response(
    session: Session,
    *,
    cache_key: str,
    slot: str,
    prompt_version: str,
    provider: str,
    model: str,
    data: dict[str, Any],
    latency_ms: int,
) -> None:
    payload = json.dumps(data, sort_keys=True, ensure_ascii=False)
    existing = session.get(LLMCacheORM, cache_key)
    if existing is None:
        session.add(
            LLMCacheORM(
                cache_key=cache_key,
                slot=slot,
                prompt_version=prompt_version,
                provider=provider,
                model=model,
                response_json=payload,
                latency_ms=latency_ms,
            )
        )
    else:
        existing.response_json = payload
        existing.provider = provider
        existing.model = model
        existing.latency_ms = latency_ms
    session.flush()
