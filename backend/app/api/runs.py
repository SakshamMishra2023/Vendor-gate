"""Run execution, resumable SSE streaming (Last-Event-ID / ?after=seq), and Step 1 dummy run."""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session
from sse_starlette.sse import EventSourceResponse

from app.core.db import get_db, get_session_factory
from app.core.events import event_to_dict, list_run_events
from app.core.settings import get_settings
from app.engine.runner import StageRunner
from app.models.contracts import LLMMode
from app.models.orm import CaseORM, RunORM, SubmissionORM
from app.stages.dummy import build_dummy_stages

router = APIRouter(prefix="/api", tags=["runs"])


class DummyRunRequest(BaseModel):
    vendor_name: str = "Kaveri Precision Tooling Private Limited"
    mode: LLMMode | None = None


async def _execute_dummy_run_bg(
    run_id: str,
    case_id: str,
    submission_id: str,
    vendor_name: str,
    mode: LLMMode,
) -> None:
    factory = get_session_factory()
    session = factory()
    try:
        runner = StageRunner(build_dummy_stages())
        await runner.run_pipeline(
            session,
            run_id=run_id,
            case_id=case_id,
            submission_id=submission_id,
            mode=mode,
            initial_state={"vendor_name": vendor_name},
        )
    finally:
        session.close()


@router.post("/dev/dummy-run")
async def start_dummy_run(
    body: DummyRunRequest = DummyRunRequest(),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    settings = get_settings()
    mode: LLMMode = body.mode or settings.llm_mode
    suffix = uuid.uuid4().hex[:6].upper()
    case_id = f"VG-2026-DEMO-{suffix}"
    submission_id = f"sub_{uuid.uuid4().hex[:10]}"
    run_id = f"run_{uuid.uuid4().hex[:12]}"

    case_row = CaseORM(
        case_id=case_id,
        vendor_name=body.vendor_name,
        country="IN",
        current_status="PROCESSING",
        route="auto",
        risk_band="LOW",
    )
    sub_row = SubmissionORM(
        submission_id=submission_id,
        case_id=case_id,
        version=1,
        payload_json=json.dumps({"entity": {"legal_name": body.vendor_name, "country": "IN"}}),
        submitted_at=datetime.now(UTC),
    )
    run_row = RunORM(
        run_id=run_id,
        case_id=case_id,
        submission_id=submission_id,
        status="QUEUED",
        mode=mode,
    )
    session.add_all([case_row, sub_row, run_row])
    session.commit()

    asyncio.create_task(_execute_dummy_run_bg(run_id, case_id, submission_id, body.vendor_name, mode))

    return {
        "case_id": case_id,
        "submission_id": submission_id,
        "run_id": run_id,
        "mode": mode,
        "status": "RUNNING",
    }


@router.get("/runs/latest")
def get_latest_run(session: Session = Depends(get_db)) -> dict[str, Any]:
    run_row = session.execute(
        select(RunORM).order_by(RunORM.started_at.desc()).limit(1)
    ).scalar_one_or_none()
    if run_row is None:
        return {"run": None}
    case_row = session.get(CaseORM, run_row.case_id)
    return {
        "run": {
            "run_id": run_row.run_id,
            "case_id": run_row.case_id,
            "vendor_name": case_row.vendor_name if case_row else "",
            "status": run_row.status,
            "case_status": case_row.current_status if case_row else "",
            "mode": run_row.mode,
            "head_hash": run_row.head_hash,
        }
    }


@router.get("/runs/{run_id}")
def get_run_detail(run_id: str, session: Session = Depends(get_db)) -> dict[str, Any]:
    run_row = session.get(RunORM, run_id)
    if run_row is None:
        raise HTTPException(status_code=404, detail="Run not found")
    case_row = session.get(CaseORM, run_row.case_id)
    events = [event_to_dict(ev) for ev in list_run_events(session, run_id, after_seq=0)]
    return {
        "run_id": run_row.run_id,
        "case_id": run_row.case_id,
        "vendor_name": case_row.vendor_name if case_row else "",
        "status": run_row.status,
        "case_status": case_row.current_status if case_row else "",
        "mode": run_row.mode,
        "head_hash": run_row.head_hash,
        "events": events,
    }


@router.get("/runs/{run_id}/events/poll")
def poll_run_events(
    run_id: str,
    after: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    run_row = session.get(RunORM, run_id)
    if run_row is None:
        raise HTTPException(status_code=404, detail="Run not found")
    events = [event_to_dict(ev) for ev in list_run_events(session, run_id, after_seq=after)]
    return {
        "run_id": run_id,
        "status": run_row.status,
        "events": events,
    }


@router.get("/runs/{run_id}/events")
async def stream_run_events(
    request: Request,
    run_id: str,
    after: int = Query(default=0, ge=0),
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
) -> EventSourceResponse:
    """Resumable SSE stream using Last-Event-ID or ?after=seq backed by DB."""
    start_seq = after
    if last_event_id is not None and last_event_id.strip().isdigit():
        start_seq = max(start_seq, int(last_event_id.strip()))

    factory = get_session_factory()
    with factory() as s:
        if s.get(RunORM, run_id) is None:
            raise HTTPException(status_code=404, detail="Run not found")

    async def event_generator():
        cursor = start_seq
        while True:
            if await request.is_disconnected():
                break
            with factory() as s:
                run_row = s.get(RunORM, run_id)
                new_events = list_run_events(s, run_id, after_seq=cursor)
                status = run_row.status if run_row else "COMPLETED"
                serialized = [event_to_dict(ev) for ev in new_events]

            for item in serialized:
                cursor = item["seq"]
                yield {
                    "id": str(item["seq"]),
                    "event": item["type"],
                    "data": json.dumps(item),
                }

            if status in {"COMPLETED", "FAILED"} and not serialized:
                yield {
                    "id": str(cursor),
                    "event": "run.eof",
                    "data": json.dumps({"run_id": run_id, "status": status, "last_seq": cursor}),
                }
                break

            await asyncio.sleep(0.15)

    return EventSourceResponse(event_generator())
