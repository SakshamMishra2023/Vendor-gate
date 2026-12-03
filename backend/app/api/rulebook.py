"""Rulebook endpoint generated directly from @rule metadata."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from app.rules.common import completeness as _r_cmp  # noqa: F401
from app.rules.de import rules as _r_de  # noqa: F401
from app.rules.in_ import rules as _r_in  # noqa: F401
from app.rules.registry import REGISTRY
from app.rules.us import rules as _r_us  # noqa: F401
from app.stages import s5_reconcile as _r_s5  # noqa: F401
from app.stages import s6_intelligence as _r_s6  # noqa: F401
from app.stages import s9_lifecycle as _r_s9  # noqa: F401

router = APIRouter(prefix="/api", tags=["rulebook"])


@router.get("/rulebook")
def get_rulebook() -> dict[str, Any]:
    return {
        "count": len(REGISTRY.all()),
        "rules": [
            {
                "id": s.id,
                "stage": s.stage,
                "jurisdictions": s.jurisdictions,
                "plain": s.plain,
                "on_fail": s.on_fail,
                "disclosure": s.disclosure,
                "required": s.required,
                "ai_dependent": s.ai_dependent,
            }
            for s in REGISTRY.all()
        ],
    }
