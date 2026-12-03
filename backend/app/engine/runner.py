"""Custom event-sourced StageRunner (~120 lines): no agent framework, no server-side sleep."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.events import append_event, verify_chain
from app.engine.stage import RunContext, Stage
from app.models.contracts import LLMMode, StageResult
from app.models.orm import CaseORM, RunORM


class StageRunner:
    """Executes ordered Stage objects and persists every event immediately to the hash-chained log."""

    def __init__(self, stages: list[Stage]) -> None:
        self.stages = stages

    async def run_pipeline(
        self,
        session: Session,
        *,
        run_id: str,
        case_id: str,
        submission_id: str,
        mode: LLMMode = "LIVE",
        initial_state: dict[str, Any] | None = None,
        gateway: Any = None,
        affected_inputs: set[str] | None = None,
    ) -> list[StageResult]:
        ctx = RunContext(
            run_id=run_id,
            case_id=case_id,
            submission_id=submission_id,
            mode=mode,
            session=session,
            state=dict(initial_state or {}),
            gateway=gateway,
        )

        run_row = session.get(RunORM, run_id)
        if run_row is not None:
            run_row.status = "RUNNING"
            session.commit()

        results: list[StageResult] = []
        changed_keys = set(affected_inputs) if affected_inputs is not None else None

        for stage in self.stages:
            if changed_keys is not None and stage.reads and not (stage.reads & changed_keys):
                skipped_ev = append_event(
                    session,
                    case_id=case_id,
                    run_id=run_id,
                    stage=stage.name,
                    event_type="stage.completed",
                    payload={"status": "skipped", "reason": "inputs_unchanged"},
                    mode=mode,
                    duration_ms=0,
                )
                session.commit()
                results.append(StageResult(stage=stage.name, status="skipped", summary="Inputs unchanged"))
                _ = skipped_ev
                continue

            append_event(
                session,
                case_id=case_id,
                run_id=run_id,
                stage=stage.name,
                event_type="stage.started",
                payload={"stage": stage.name},
                mode=mode,
            )
            session.commit()

            async def emit(
                event_type: str,
                payload: dict[str, Any],
                duration_ms: int | None = None,
                *,
                _stage_name: str = stage.name,
            ) -> None:
                append_event(
                    session,
                    case_id=case_id,
                    run_id=run_id,
                    stage=_stage_name,
                    event_type=event_type,
                    payload=payload,
                    mode=mode,
                    duration_ms=duration_ms,
                )
                session.commit()

            t0 = time.perf_counter()
            stage_res = await stage.run(ctx, emit)
            elapsed_ms = stage_res.duration_ms or int((time.perf_counter() - t0) * 1000)
            stage_res.duration_ms = elapsed_ms

            append_event(
                session,
                case_id=case_id,
                run_id=run_id,
                stage=stage.name,
                event_type="stage.completed",
                payload={
                    "status": stage_res.status,
                    "summary": stage_res.summary,
                    "checks_passed": stage_res.checks_passed,
                    "checks_failed": stage_res.checks_failed,
                    "checks_unknown": stage_res.checks_unknown,
                },
                mode=mode,
                duration_ms=elapsed_ms,
            )
            session.commit()
            results.append(stage_res)

            if changed_keys is not None:
                changed_keys |= stage.writes

        verification = verify_chain(session, case_id)
        append_event(
            session,
            case_id=case_id,
            run_id=run_id,
            stage="S9",
            event_type="ledger.verified",
            payload={
                "verified": verification.verified,
                "event_count": verification.event_count,
                "head_hash": verification.head_hash,
            },
            mode=mode,
            duration_ms=1,
        )

        final_verification = verify_chain(session, case_id)
        if run_row is not None:
            run_row.status = "COMPLETED"
            run_row.completed_at = datetime.now(UTC)
            run_row.head_hash = final_verification.head_hash

        case_row = session.get(CaseORM, case_id)
        if case_row is not None and case_row.current_status == "PROCESSING":
            case_row.current_status = str(ctx.state.get("final_status", "APPROVED"))
            case_row.route = str(ctx.state.get("final_route", "auto"))

        session.commit()
        return results
