"""Simulated clock advance endpoint for SLA reminders (days 3, 7, 10) and 14-day expiry."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import advance_clock
from app.core.db import get_db
from app.core.events import append_event
from app.models.orm import CaseORM, RunORM

router = APIRouter(prefix="/api/clock", tags=["clock"])


class ClockAdvanceRequest(BaseModel):
    days: int = 7


@router.post("/advance")
def advance_sim_clock(body: ClockAdvanceRequest, session: Session = Depends(get_db)) -> dict[str, Any]:
    new_now = advance_clock(session, days=body.days)
    reminders: list[str] = []
    expired: list[str] = []

    pending_cases = session.execute(
        select(CaseORM).where(CaseORM.current_status == "PENDING")
    ).scalars().all()

    for c in pending_cases:
        if c.sla_due is None:
            continue
        sla_naive = c.sla_due.replace(tzinfo=None)
        now_naive = new_now.replace(tzinfo=None)
        latest_run = (
            session.execute(
                select(RunORM).where(RunORM.case_id == c.case_id).order_by(RunORM.started_at.desc()).limit(1)
            )
            .scalars()
            .first()
        )
        run_id = latest_run.run_id if latest_run else "run_clock"
        if now_naive >= sla_naive:
            c.current_status = "WITHDRAWN"
            expired.append(c.case_id)
            if latest_run is not None:
                append_event(
                    session,
                    case_id=c.case_id,
                    run_id=run_id,
                    stage="S9",
                    event_type="sla.reminder",
                    payload={"kind": "SLA_EXPIRED_WITHDRAWN", "rule_id": "R-LIF-002", "sim_now": new_now.isoformat()},
                    mode=latest_run.mode,
                )
        else:
            days_left = (sla_naive - now_naive).days
            elapsed = 14 - days_left
            if elapsed >= 3:
                reminders.append(c.case_id)
                if latest_run is not None:
                    append_event(
                        session,
                        case_id=c.case_id,
                        run_id=run_id,
                        stage="S9",
                        event_type="sla.reminder",
                        payload={"kind": f"SLA_REMINDER_DAY_{elapsed}", "days_remaining": days_left},
                        mode=latest_run.mode,
                    )
    session.commit()
    return {
        "sim_now": new_now.isoformat(),
        "reminders_sent": reminders,
        "expired_withdrawn": expired,
    }
