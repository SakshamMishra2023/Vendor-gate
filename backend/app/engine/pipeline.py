"""Full 10-stage VendorGate pipeline assembly and submission / resubmission orchestrator."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.events import append_event
from app.core.settings import get_settings
from app.core.storage import FilesystemObjectStore
from app.engine.recompute import compute_submission_delta
from app.engine.runner import StageRunner
from app.engine.stage import Stage
from app.gateway.router import LLMGateway
from app.models.contracts import CheckResult, EvidenceRef, Finding, LLMMode
from app.models.orm import CaseORM, DocumentORM, RunORM, SubmissionORM
from app.stages.s0_intake import S0IntakeStage
from app.stages.s1_policy import S1PolicyStage
from app.stages.s2_triage import S2TriageStage
from app.stages.s3_extraction import S3ExtractionStage
from app.stages.s4_identifiers import S4IdentifiersStage
from app.stages.s5_reconcile import S5ReconcileStage
from app.stages.s6_intelligence import S6IntelligenceStage
from app.stages.s7_decision import S7DecisionStage
from app.stages.s8_comms import S8CommsStage
from app.stages.s9_lifecycle import S9LifecycleStage


def build_full_stages() -> list[Any]:
    return [
        S0IntakeStage(),
        S1PolicyStage(),
        S2TriageStage(),
        S3ExtractionStage(),
        S4IdentifiersStage(),
        S5ReconcileStage(),
        S6IntelligenceStage(),
        S7DecisionStage(),
        S8CommsStage(),
        S9LifecycleStage(),
    ]


class _DeltaInjectingS7(S7DecisionStage):
    """Wraps S7 on resubmissions to merge delta-engine findings (R-LIF-001, R-INT-008) before deciding."""

    async def run(self, ctx, emit):
        for chk in ctx.state.get("delta_checks", []):
            ctx.checks.append(chk)
            await emit("check.result", chk.model_dump(), None)
        for f in ctx.state.get("delta_findings", []):
            ctx.findings.append(f)
            await emit("finding.raised", f.model_dump(), None)
        return await super().run(ctx, emit)


async def execute_new_submission(
    session: Session,
    *,
    submission_payload: dict[str, Any],
    uploaded_files: list[dict[str, Any]],
    mode: LLMMode = "REPLAY",
    case_id: str | None = None,
    requested_changes: list[str] | None = None,
) -> tuple[str, str, str]:
    cid = case_id or f"VG-2026-{uuid.uuid4().hex[:6].upper()}"
    sid = f"sub_{uuid.uuid4().hex[:10]}"
    rid = f"run_{uuid.uuid4().hex[:12]}"

    entity = submission_payload.get("entity", {})
    if session.get(CaseORM, cid) is None:
        session.add(
            CaseORM(
                case_id=cid,
                vendor_name=str(entity.get("legal_name", "")),
                country=str(entity.get("country", "IN")),
                current_status="PROCESSING",
                route="auto",
                risk_band="LOW",
            )
        )
    session.add(
        SubmissionORM(
            submission_id=sid,
            case_id=cid,
            version=int(submission_payload.get("version", 1)),
            payload_json=json.dumps(submission_payload),
            submitted_at=datetime.now(UTC),
            requested_changes_json=json.dumps(requested_changes or []),
        )
    )
    session.add(RunORM(run_id=rid, case_id=cid, submission_id=sid, status="QUEUED", mode=mode))
    session.commit()

    runner = StageRunner(build_full_stages())
    gw = LLMGateway(session=session)
    await runner.run_pipeline(
        session,
        run_id=rid,
        case_id=cid,
        submission_id=sid,
        mode=mode,
        initial_state={"raw_submission": submission_payload, "uploaded_files": uploaded_files},
        gateway=gw,
    )
    return cid, sid, rid


async def execute_resubmission(
    session: Session,
    *,
    case_id: str,
    new_payload: dict[str, Any],
    new_files: list[dict[str, Any]],
    mode: LLMMode = "REPLAY",
) -> tuple[str, str]:
    """Create Submission vN+1, run delta engine, and execute pipeline with delta findings."""
    case_row = session.get(CaseORM, case_id)
    if case_row is None:
        raise ValueError(f"Case {case_id} not found")

    prev_sub_row = (
        session.query(SubmissionORM)
        .filter(SubmissionORM.case_id == case_id)
        .order_by(SubmissionORM.version.desc())
        .first()
    )
    if prev_sub_row is None:
        raise ValueError(f"No prior submission found for {case_id}")

    prev_payload = json.loads(prev_sub_row.payload_json)
    requested_changes = json.loads(prev_sub_row.requested_changes_json or "[]")
    prev_docs = {
        d.slot: d.sha256
        for d in session.query(DocumentORM).filter(DocumentORM.submission_id == prev_sub_row.submission_id).all()
    }

    settings = get_settings()
    store = FilesystemObjectStore(settings.resolve_path(settings.storage_dir))

    # Merge carried-over documents with newly supplied files
    files_by_slot: dict[str, dict[str, Any]] = {}
    for d in session.query(DocumentORM).filter(DocumentORM.submission_id == prev_sub_row.submission_id).all():
        files_by_slot[d.slot] = {
            "slot": d.slot,
            "filename": d.filename,
            "bytes": store.get_bytes(d.sha256),
        }
    for nf in new_files:
        files_by_slot[nf["slot"]] = nf
    merged_files = list(files_by_slot.values())

    new_docs_sha: dict[str, str] = {}
    for f in merged_files:
        import hashlib

        new_docs_sha[f["slot"]] = hashlib.sha256(f["bytes"]).hexdigest()

    delta = compute_submission_delta(
        prev_sub=prev_payload,
        new_sub=new_payload,
        prev_docs=prev_docs,
        new_docs=new_docs_sha,
        requested_changes=requested_changes,
    )

    new_ver = prev_sub_row.version + 1
    sid = f"sub_{uuid.uuid4().hex[:10]}"
    rid = f"run_{uuid.uuid4().hex[:12]}"
    new_payload["version"] = new_ver

    case_row.current_status = "PROCESSING"
    session.add(
        SubmissionORM(
            submission_id=sid,
            case_id=case_id,
            version=new_ver,
            payload_json=json.dumps(new_payload),
            submitted_at=datetime.now(UTC),
            requested_changes_json=json.dumps(requested_changes),
        )
    )
    session.add(RunORM(run_id=rid, case_id=case_id, submission_id=sid, status="QUEUED", mode=mode))
    session.commit()

    append_event(
        session,
        case_id=case_id,
        run_id=rid,
        stage="S9",
        event_type="resubmission.received",
        payload={"version": new_ver, "submission_id": sid},
        mode=mode,
    )
    append_event(
        session,
        case_id=case_id,
        run_id=rid,
        stage="S9",
        event_type="delta.computed",
        payload={
            "requested_changes": delta.requested_changes,
            "changed_fields": delta.changed_fields,
            "changed_docs": delta.changed_docs,
            "unsolicited_high_risk": delta.unsolicited_high_risk,
            "email_domain_changed": delta.email_domain_changed,
        },
        mode=mode,
    )
    session.commit()

    delta_checks: list[CheckResult] = []
    delta_findings: list[Finding] = []
    if delta.unsolicited_high_risk:
        chk = CheckResult(
            rule_id="R-LIF-001",
            outcome="FAIL",
            measured={"unsolicited": delta.unsolicited_high_risk, "requested": delta.requested_changes},
            evidence=[
                EvidenceRef(
                    source="delta_engine",
                    snippet=f"Unsolicited material change(s): {', '.join(delta.unsolicited_high_risk)}",
                )
            ],
            required=True,
            reason_plain=(
                "Unsolicited change to high-risk fields during resubmission: "
                f"{', '.join(delta.unsolicited_high_risk)}"
            ),
        )
        delta_checks.append(chk)
        delta_findings.append(
            Finding(
                code="R-LIF-001",
                klass="HOLD",
                disclosure="GENERIC",
                evidence=chk.evidence,
                reason_plain=chk.reason_plain,
                params_used={"unsolicited": delta.unsolicited_high_risk},
            )
        )
    else:
        delta_checks.append(
            CheckResult(
                rule_id="R-LIF-001",
                outcome="PASS",
                measured={"changed_fields": delta.changed_fields, "changed_docs": delta.changed_docs},
                evidence=[EvidenceRef(source="delta_engine", snippet="Resubmission changes match requested scope")],
                required=True,
                reason_plain="All resubmission changes align with requested scope",
            )
        )

    if delta.email_domain_changed:
        w = CheckResult(
            rule_id="R-INT-008",
            outcome="FAIL",
            evidence=[EvidenceRef(source="delta_engine", snippet="Contact email domain changed between v1 and v2")],
            required=False,
            reason_plain="Contact email domain changed on resubmission compared to version 1",
        )
        delta_checks.append(w)
        delta_findings.append(
            Finding(
                code="R-INT-008",
                klass="WARN",
                disclosure="SILENT",
                evidence=w.evidence,
                reason_plain=w.reason_plain,
            )
        )

    stages: list[Stage] = [
        S0IntakeStage(),
        S1PolicyStage(),
        S2TriageStage(),
        S3ExtractionStage(),
        S4IdentifiersStage(),
        S5ReconcileStage(),
        S6IntelligenceStage(),
        _DeltaInjectingS7(),
        S8CommsStage(),
        S9LifecycleStage(),
    ]
    runner = StageRunner(stages)
    gw = LLMGateway(session=session)
    await runner.run_pipeline(
        session,
        run_id=rid,
        case_id=case_id,
        submission_id=sid,
        mode=mode,
        initial_state={
            "raw_submission": new_payload,
            "uploaded_files": merged_files,
            "delta_checks": delta_checks,
            "delta_findings": delta_findings,
        },
        gateway=gw,
    )
    return sid, rid
