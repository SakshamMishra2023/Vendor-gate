"""Hash-chain audit ledger verification endpoint."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.events import verify_chain

router = APIRouter(prefix="/api/ledger", tags=["ledger"])


@router.get("/verify/{case_id}")
def verify_case_ledger(case_id: str, session: Session = Depends(get_db)) -> dict[str, Any]:
    res = verify_chain(session, case_id)
    return asdict(res)
