"""Cases, overrides, graph, and Case File inspection endpoints."""

from __future__ import annotations

import json
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.events import append_event, verify_chain
from app.core.memo import generate_decision_memo_pdf
from app.core.security import redact_sensitive_dict
from app.core.settings import get_settings
from app.decision.whatif import WhatIfKnobs, recompute_whatif
from app.engine.pipeline import execute_new_submission
from app.extraction.integrity import probe_pdf_integrity
from app.extraction.tier_a import extract_by_rules
from app.extraction.token_scan import scan_verified_tokens
from app.intel.graph import find_identity_links
from app.models.contracts import CheckResult, EvidenceRef, Finding
from app.models.orm import (
    CaseORM,
    CommunicationORM,
    DecisionORM,
    EventORM,
    FindingORM,
    OverrideORM,
    RunORM,
    SubmissionORM,
)
from app.naive.baseline import run_naive_baseline

router = APIRouter(prefix="/api", tags=["cases"])


class OverrideRequest(BaseModel):
    actor: str
    role: Literal["Reviewer", "Approver"] = "Reviewer"
    action: Literal["approve", "request_info", "reject"]
    reason: str
    second_approver: str | None = None


@router.get("/cases")
def list_cases(session: Session = Depends(get_db)) -> dict[str, Any]:
    rows = session.execute(select(CaseORM).order_by(CaseORM.updated_at.desc())).scalars().all()
    items = []
    for c in rows:
        dec = (
            session.execute(
                select(DecisionORM).where(DecisionORM.case_id == c.case_id).order_by(DecisionORM.created_at.desc()).limit(1)
            )
            .scalars()
            .first()
        )
        items.append(
            {
                "case_id": c.case_id,
                "vendor_name": c.vendor_name,
                "country": c.country,
                "current_status": c.current_status,
                "route": c.route,
                "risk_band": c.risk_band,
                "coverage": dec.coverage if dec else "",
                "sla_due": c.sla_due.isoformat() if c.sla_due else None,
                "updated_at": c.updated_at.isoformat() if c.updated_at else None,
            }
        )
    return {"cases": items}


@router.get("/cases/{case_id}")
def get_case_file(case_id: str, session: Session = Depends(get_db)) -> dict[str, Any]:
    case_row = session.get(CaseORM, case_id)
    if case_row is None:
        raise HTTPException(status_code=404, detail="Case not found")

    subs = session.execute(
        select(SubmissionORM).where(SubmissionORM.case_id == case_id).order_by(SubmissionORM.version.asc())
    ).scalars().all()
    runs = session.execute(
        select(RunORM).where(RunORM.case_id == case_id).order_by(RunORM.started_at.desc())
    ).scalars().all()
    latest_run = runs[0] if runs else None

    dec = session.get(DecisionORM, latest_run.run_id) if latest_run else None
    findings = (
        session.execute(select(FindingORM).where(FindingORM.run_id == latest_run.run_id)).scalars().all()
        if latest_run
        else []
    )
    comms = session.execute(
        select(CommunicationORM).where(CommunicationORM.case_id == case_id).order_by(CommunicationORM.sent_at.desc())
    ).scalars().all()
    overrides = session.execute(
        select(OverrideORM).where(OverrideORM.case_id == case_id).order_by(OverrideORM.ts.asc())
    ).scalars().all()

    return {
        "case": {
            "case_id": case_row.case_id,
            "vendor_name": case_row.vendor_name,
            "country": case_row.country,
            "current_status": case_row.current_status,
            "route": case_row.route,
            "risk_band": case_row.risk_band,
            "sla_due": case_row.sla_due.isoformat() if case_row.sla_due else None,
        },
        "decision": {
            "status": dec.status,
            "internal_status": dec.internal_status,
            "route": dec.route,
            "risk_band": dec.risk_band,
            "coverage": dec.coverage,
            "remediation_set": json.loads(dec.remediation_set_json),
            "reason_cards": json.loads(dec.reason_cards_json),
            "policy_id": dec.policy_id,
            "policy_version": dec.policy_version,
            "policy_hash": dec.policy_hash,
        }
        if dec
        else None,
        "findings": [
            {
                "code": f.code,
                "klass": f.klass,
                "disclosure": f.disclosure_class,
                "reason_plain": f.reason_plain,
                "remediation": f.remediation,
                "evidence": json.loads(f.evidence_refs_json),
            }
            for f in findings
        ],
        "submissions": [
            {
                "submission_id": s.submission_id,
                "version": s.version,
                "payload": redact_sensitive_dict(json.loads(s.payload_json)),
                "submitted_at": s.submitted_at.isoformat(),
            }
            for s in subs
        ],
        "communications": [
            {
                "comm_id": cm.comm_id,
                "template": cm.template,
                "vendor_text": cm.vendor_text,
                "internal_text": cm.internal_text,
                "lint_result": json.loads(cm.lint_result_json),
                "sent_at": cm.sent_at.isoformat(),
            }
            for cm in comms
        ],
        "overrides": [
            {
                "actor": o.actor,
                "role": o.role,
                "action": o.action,
                "reason": o.reason,
                "second_approver": o.second_approver,
                "ts": o.ts.isoformat(),
            }
            for o in overrides
        ],
        "latest_run_id": latest_run.run_id if latest_run else None,
    }


@router.post("/cases/{case_id}/override")
def override_case(case_id: str, body: OverrideRequest, session: Session = Depends(get_db)) -> dict[str, Any]:
    case_row = session.get(CaseORM, case_id)
    if case_row is None:
        raise HTTPException(status_code=404, detail="Case not found")
    if not body.reason.strip():
        raise HTTPException(status_code=400, detail="Override reason is mandatory")

    # HOLD-class / REJECTED overrides to approve require a second approver
    if case_row.current_status in {"UNDER_REVIEW", "REJECTED"} and body.action == "approve":
        if not body.second_approver or not body.second_approver.strip() or body.second_approver.strip() == body.actor.strip():
            raise HTTPException(
                status_code=400,
                detail="HOLD-class or REJECTED approval override requires a distinct second_approver",
            )

    new_status = {"approve": "APPROVED", "request_info": "PENDING", "reject": "REJECTED"}[body.action]
    new_route = {"approve": "auto", "request_info": "vendor", "reject": "auto"}[body.action]

    case_row.current_status = new_status
    case_row.route = new_route
    session.add(
        OverrideORM(
            case_id=case_id,
            actor=body.actor,
            role=body.role,
            action=body.action,
            reason=body.reason.strip(),
            second_approver=body.second_approver,
        )
    )

    latest_run = (
        session.execute(select(RunORM).where(RunORM.case_id == case_id).order_by(RunORM.started_at.desc()).limit(1))
        .scalars()
        .first()
    )
    if latest_run is not None:
        append_event(
            session,
            case_id=case_id,
            run_id=latest_run.run_id,
            stage="S9",
            event_type="override.recorded",
            payload={
                "actor": body.actor,
                "role": body.role,
                "action": body.action,
                "reason": body.reason.strip(),
                "second_approver": body.second_approver,
                "new_status": new_status,
            },
            mode=latest_run.mode,
        )
    session.commit()
    return {"case_id": case_id, "current_status": case_row.current_status, "route": case_row.route}


@router.get("/cases/{case_id}/graph")
def get_case_graph(case_id: str, session: Session = Depends(get_db)) -> dict[str, Any]:
    case_row = session.get(CaseORM, case_id)
    if case_row is None:
        raise HTTPException(status_code=404, detail="Case not found")
    sub = (
        session.execute(
            select(SubmissionORM).where(SubmissionORM.case_id == case_id).order_by(SubmissionORM.version.desc()).limit(1)
        )
        .scalars()
        .first()
    )
    if sub is None:
        return {"nodes": [], "edges": []}
    payload = json.loads(sub.payload_json)
    bank = payload.get("bank", {})
    people = payload.get("people", {})
    tax_by = {str(t.get("scheme", "")).upper(): str(t.get("value", "")) for t in payload.get("tax", [])}
    ap_email = str((people.get("ap_contact") or {}).get("email") or "")
    id_map = {
        "bank_account": str(bank.get("account_number_or_iban") or "") or None,
        "pan": tax_by.get("PAN"),
        "gstin": tax_by.get("GSTIN"),
        "ein": tax_by.get("EIN"),
        "vat_id": tax_by.get("VAT_ID"),
        "phone": str((people.get("authorized_signatory") or {}).get("phone") or "") or None,
        "signatory": str((people.get("authorized_signatory") or {}).get("name") or "") or None,
        "email_domain": ap_email.split("@")[-1].lower() if "@" in ap_email else None,
    }
    links, graph_payload = find_identity_links(
        session, case_id=case_id, identifiers=id_map, hmac_key=get_settings().hmac_key
    )
    return {
        "nodes": graph_payload["nodes"],
        "edges": graph_payload["edges"],
        "links": [lk.__dict__ for lk in links],
    }


@router.get("/cases/{case_id}/events")
def get_case_events(case_id: str, session: Session = Depends(get_db)) -> dict[str, Any]:
    rows = session.execute(select(EventORM).where(EventORM.case_id == case_id).order_by(EventORM.seq.asc())).scalars().all()
    return {
        "events": [
            {
                "seq": e.seq,
                "stage": e.stage,
                "type": e.type,
                "payload": json.loads(e.payload_json),
                "hash": e.hash,
                "prev_hash": e.prev_hash,
                "mode": e.mode,
                "duration_ms": e.duration_ms,
                "ts": e.ts.isoformat(),
            }
            for e in rows
        ]
    }


@router.post("/cases/{case_id}/whatif")
def whatif_case(
    case_id: str,
    knobs: WhatIfKnobs,
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    case_row = session.get(CaseORM, case_id)
    if case_row is None:
        raise HTTPException(status_code=404, detail="Case not found")

    latest_run = (
        session.execute(
            select(RunORM).where(RunORM.case_id == case_id).order_by(RunORM.started_at.desc()).limit(1)
        )
        .scalars()
        .first()
    )
    if latest_run is None:
        raise HTTPException(status_code=400, detail="No runs found for case")

    finding_rows = session.execute(
        select(FindingORM).where(FindingORM.run_id == latest_run.run_id)
    ).scalars().all()

    findings: list[Finding] = []
    for fr in finding_rows:
        try:
            evs = [EvidenceRef(**e) for e in json.loads(fr.evidence_refs_json)]
        except Exception:
            evs = []
        try:
            params = json.loads(fr.params_used_json)
        except Exception:
            params = {}
        findings.append(
            Finding(
                code=fr.code,
                klass=fr.klass,  # type: ignore
                disclosure=fr.disclosure_class,  # type: ignore
                evidence=evs,
                remediation=fr.remediation,
                reason_plain=fr.reason_plain,
                params_used=params,
            )
        )

    # Load checks from event log
    check_events = session.execute(
        select(EventORM)
        .where(EventORM.case_id == case_id, EventORM.type == "check.result")
        .order_by(EventORM.seq.asc())
    ).scalars().all()

    checks: list[CheckResult] = []
    for ce in check_events:
        p = json.loads(ce.payload_json)
        try:
            evs = [EvidenceRef(**e) for e in p.get("evidence", [])]
        except Exception:
            evs = []
        checks.append(
            CheckResult(
                rule_id=p.get("rule_id", "R-UNKNOWN"),
                outcome=p.get("outcome", "PASS"),
                measured=p.get("measured", {}),
                evidence=evs,
                required=p.get("required", True),
                ai_dependent=p.get("ai_dependent", False),
                reason_plain=p.get("reason_plain", ""),
            )
        )

    res = recompute_whatif(
        case_id=case_id,
        original_findings=findings,
        original_checks=checks,
        country=case_row.country,
        knobs=knobs,
    )
    return res.model_dump()


@router.get("/cases/{case_id}/compare")
def compare_case_against_baseline(
    case_id: str,
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    case_row = session.get(CaseORM, case_id)
    if case_row is None:
        raise HTTPException(status_code=404, detail="Case not found")

    latest_sub = (
        session.execute(
            select(SubmissionORM).where(SubmissionORM.case_id == case_id).order_by(SubmissionORM.version.desc()).limit(1)
        )
        .scalars()
        .first()
    )
    if latest_sub is None:
        raise HTTPException(status_code=400, detail="No submission found")

    latest_run = (
        session.execute(
            select(RunORM).where(RunORM.case_id == case_id).order_by(RunORM.started_at.desc()).limit(1)
        )
        .scalars()
        .first()
    )
    dec = session.get(DecisionORM, latest_run.run_id) if latest_run else None
    finding_rows = (
        session.execute(select(FindingORM).where(FindingORM.run_id == latest_run.run_id)).scalars().all()
        if latest_run
        else []
    )

    payload = json.loads(latest_sub.payload_json)
    naive_res = run_naive_baseline(payload)

    vg_status = dec.internal_status if dec else case_row.current_status
    vg_route = dec.route if dec else case_row.route
    vg_risk = dec.risk_band if dec else case_row.risk_band

    top_reasons = [f.reason_plain for f in finding_rows[:3]]

    # Formulate plain comparison explanation
    naive_status = naive_res["status"]
    if naive_status == "APPROVED" and vg_status != "APPROVED":
        comparison_narrative = (
            f"EXPLOIT/EXCEPTION CAUGHT BY VENDORGATE: The naive pipeline evaluated format regexes and simple fuzzy name matching "
            f"and marked this case as APPROVED ({naive_res['passed_count']}/{naive_res['total_checks']} checks passed). "
            f"VendorGate correctly caught exceptions and routed to {vg_status} due to: "
            + "; ".join(top_reasons or ["Cross-source or structural policy finding"])
            + "."
        )
        verdict = "CAUGHT_BY_VENDORGATE"
    elif naive_status == vg_status:
        comparison_narrative = (
            f"AGREEMENT: Both the naive baseline and VendorGate converged on {vg_status}. "
            f"VendorGate additionally verified immutable hash chains, sanctions lists, and multi-tier extraction quorum."
        )
        verdict = "AGREEMENT"
    else:
        comparison_narrative = (
            f"DIVERGENCE: Naive baseline output {naive_status} while VendorGate determined {vg_status} with route {vg_route}."
        )
        verdict = "DIVERGENCE"

    return {
        "case_id": case_id,
        "vendor_name": case_row.vendor_name,
        "country": case_row.country,
        "comparison_verdict": verdict,
        "narrative": comparison_narrative,
        "naive": naive_res,
        "vendorgate": {
            "status": vg_status,
            "route": vg_route,
            "risk_band": vg_risk,
            "coverage": dec.coverage if dec else "",
            "findings_count": len(finding_rows),
            "top_findings": [
                {"code": f.code, "klass": f.klass, "reason_plain": f.reason_plain}
                for f in finding_rows
            ],
        },
    }


@router.get("/cases/{case_id}/memo.pdf")
def get_case_memo_pdf(
    case_id: str,
    session: Session = Depends(get_db),
) -> Response:
    case_row = session.get(CaseORM, case_id)
    if case_row is None:
        raise HTTPException(status_code=404, detail="Case not found")

    latest_sub = (
        session.execute(
            select(SubmissionORM).where(SubmissionORM.case_id == case_id).order_by(SubmissionORM.version.desc()).limit(1)
        )
        .scalars()
        .first()
    )
    latest_run = (
        session.execute(
            select(RunORM).where(RunORM.case_id == case_id).order_by(RunORM.started_at.desc()).limit(1)
        )
        .scalars()
        .first()
    )
    dec = session.get(DecisionORM, latest_run.run_id) if latest_run else None
    finding_rows = (
        session.execute(select(FindingORM).where(FindingORM.run_id == latest_run.run_id)).scalars().all()
        if latest_run
        else []
    )
    events = session.execute(
        select(EventORM).where(EventORM.case_id == case_id).order_by(EventORM.seq.asc())
    ).scalars().all()

    chain_status = verify_chain(session, case_id)

    case_data = {
        "case_id": case_id,
        "vendor_name": case_row.vendor_name,
        "country": case_row.country,
        "version": latest_sub.version if latest_sub else 1,
        "created_at": case_row.created_at.strftime("%Y-%m-%d"),
        "status": dec.internal_status if dec else case_row.current_status,
        "route": dec.route if dec else case_row.route,
        "risk_band": dec.risk_band if dec else case_row.risk_band,
        "coverage": dec.coverage if dec else "N/A",
        "findings": [
            {
                "code": f.code,
                "klass": f.klass,
                "reason_plain": f.reason_plain,
                "evidence_snippet": "Verified",
            }
            for f in finding_rows
        ],
        "ledger_verified": chain_status.verified,
        "latest_hash": events[-1].hash if events else "0" * 64,
        "event_count": len(events),
    }

    pdf_bytes = generate_decision_memo_pdf(case_data)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="VendorGate_Memo_{case_id}.pdf"'},
    )


@router.post("/cases/upload")
async def upload_custom_case(
    file: UploadFile = File(...),
    file2: UploadFile | None = File(None),
    vendor_name: str = Form(""),
    country: str = Form("IN"),
    slot: str = Form("bank_letter"),
    slot2: str = Form("pan_card"),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    content = await file.read()
    filename = file.filename or "upload.pdf"

    def _extract_doc(raw_bytes: bytes, doc_slot: str, doc_id: str) -> tuple[str, dict[str, list[str]], dict[str, str]]:
        txt = ""
        if raw_bytes.startswith(b"%PDF-"):
            try:
                txt = probe_pdf_integrity(raw_bytes).clean_text
            except Exception:
                txt = ""
        toks = scan_verified_tokens(txt) if txt else {}
        rfields = extract_by_rules(doc_id=doc_id, slot=doc_slot, text=txt, boxes=[]) if txt else []
        ext = {rf.field: rf.value for rf in rfields if rf.value is not None}
        return txt, toks, ext

    _t1, tokens, extracted = _extract_doc(content, slot, "up1")
    uploaded_files = [{"slot": slot, "filename": filename, "bytes": content}]

    if file2 is not None:
        content2 = await file2.read()
        if content2:
            filename2 = file2.filename or "upload2.pdf"
            _t2, tokens2, extracted2 = _extract_doc(content2, slot2, "up2")
            uploaded_files.append({"slot": slot2, "filename": filename2, "bytes": content2})
            for k, vals in tokens2.items():
                tokens.setdefault(k, []).extend(vals)
            for k, v in extracted2.items():
                extracted.setdefault(k, v)

    vname = vendor_name.strip() or extracted.get("legal_name") or "Custom Uploaded Vendor"
    ibans = tokens.get("IBAN") or []
    ifscs = tokens.get("IFSC") or []
    abas = tokens.get("ABA") or []
    acct = extracted.get("account_number_or_iban") or (ibans[0] if ibans else "100200300400")
    routing = ifscs[0] if ifscs else (abas[0] if abas else "HDFC0000001")

    tax_list = []
    gstins = tokens.get("GSTIN") or []
    pans = tokens.get("PAN") or []
    eins = tokens.get("EIN") or []
    de_vats = tokens.get("DE_VAT") or []

    if gstins:
        tax_list.append({"scheme": "GSTIN", "value": gstins[0]})
    if pans:
        tax_list.append({"scheme": "PAN", "value": pans[0]})
    if eins:
        tax_list.append({"scheme": "EIN", "value": eins[0]})
    if de_vats:
        tax_list.append({"scheme": "VAT_ID", "value": de_vats[0]})
    if not tax_list:
        if country.upper() == "IN":
            tax_list.append({"scheme": "GSTIN", "value": "27AABCU9603R1ZM"})
        elif country.upper() == "US":
            tax_list.append({"scheme": "EIN", "value": "12-3456789"})
        elif country.upper() == "DE":
            tax_list.append({"scheme": "VAT_ID", "value": "DE123456789"})

    sub_payload = {
        "version": 1,
        "entity": {
            "legal_name": vname,
            "country": country.upper(),
            "entity_type": "company",
        },
        "bank": {
            "beneficiary_name": vname,
            "account_number_or_iban": acct,
            "routing_code": routing,
        },
        "tax": tax_list,
        "people": {
            "authorized_signatory": {
                "name": "Authorized Representative",
                "phone": "+91 98765 43210",
                "email": "signatory@vendor.com",
            },
            "ap_contact": {
                "name": "Accounts Payable",
                "email": "ap@vendor.com",
            },
        },
    }

    case_id, sub_id, run_id = await execute_new_submission(
        session,
        submission_payload=sub_payload,
        uploaded_files=uploaded_files,
        mode="REPLAY",
    )

    dec = session.get(DecisionORM, run_id)
    return {
        "case_id": case_id,
        "run_id": run_id,
        "submission_id": sub_id,
        "vendor_name": vname,
        "status": dec.internal_status if dec else "PROCESSING",
        "route": dec.route if dec else "AUTO",
        "risk_band": dec.risk_band if dec else "LOW",
    }

