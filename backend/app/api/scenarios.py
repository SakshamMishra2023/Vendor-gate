"""Scenario Library endpoints: list, run single scenario, and run full golden suite."""

from __future__ import annotations

import sys
import time
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.settings import PROJECT_ROOT

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from fixtures.scenarios.generator import build_all_scenarios

from app.engine.pipeline import execute_new_submission
from app.models.orm import CaseORM, DecisionORM, FindingORM

router = APIRouter(prefix="/api/scenarios", tags=["scenarios"])

SCENARIO_METADATA: dict[str, dict[str, Any]] = {
    "happy_in": {
        "title": "Happy Path: India Private Limited (Clean GST & Cheque)",
        "country": "IN",
        "attacker_intent": "None — legitimate high-compliance vendor",
        "narrative": "Clean Pvt Ltd with matching GST certificate, cancelled cheque, and IFSC routing.",
        "category": "Happy Path",
    },
    "happy_us": {
        "title": "Happy Path: US LLC (W-9 & Bank Confirmation)",
        "country": "US",
        "attacker_intent": "None — legitimate US domestic supplier",
        "narrative": "Valid Delaware LLC with verified EIN, W-9, and Chase bank confirmation.",
        "category": "Happy Path",
    },
    "happy_de": {
        "title": "Happy Path: Germany GmbH (Handelsregister & USt-IdNr)",
        "country": "DE",
        "attacker_intent": "None — legitimate EU commercial vendor",
        "narrative": "German GmbH with clean Handelsregister HRB extract and verified DE VAT number.",
        "category": "Happy Path",
    },
    "ec1_beneficiary_mismatch": {
        "title": "EC1: Third-Party Beneficiary & Foreign Currency IBAN",
        "country": "IN",
        "attacker_intent": "Redirect payout funds to an offshore third party account",
        "narrative": "Indian vendor providing a German EUR IBAN with an offshore beneficiary name.",
        "category": "Adversarial",
    },
    "ec2a_sole_prop_dba": {
        "title": "EC2-A: Sole Proprietor with Registered DBA Proof",
        "country": "US",
        "attacker_intent": "None — legitimate sole proprietor operating under registered trade name",
        "narrative": "Sole proprietor trade name confirmed via registered assumed name certificate.",
        "category": "Edge Case",
    },
    "ec2b_corp_unproven_dba": {
        "title": "EC2-B: Corporation with Unproven Trade Name",
        "country": "US",
        "attacker_intent": "Pay into a lookalike account using an unproven trade name",
        "narrative": "Corporate entity using an unregistered trade name without DBA filing proof.",
        "category": "Adversarial",
    },
    "ec3_gstin_pan_contradiction": {
        "title": "EC3: GSTIN vs PAN Identity Contradiction",
        "country": "IN",
        "attacker_intent": "Borrow another entity's statutory tax registration",
        "narrative": "GSTIN and PAN both pass checksums independently, but characters 3-12 contradict each other.",
        "category": "Adversarial",
    },
    "ec4_rejection_evasion": {
        "title": "EC4: Rejection Evasion via Linked Identity Graph",
        "country": "IN",
        "attacker_intent": "Re-enter under a new legal name after prior rejection for document forgery",
        "narrative": "New entity shares signatory phone and bank account with a previously rejected forged entity.",
        "category": "Adversarial",
    },
    "ec4b_restructure_contrast": {
        "title": "EC4-B: Corporate Restructure Contrast (Benign Link)",
        "country": "IN",
        "attacker_intent": "None — benign administrative update following corporate name change",
        "narrative": "Identity graph links to a case rejected for missing doc (not fraud); route goes to HOLD, not BLOCK.",
        "category": "Edge Case",
    },
    "ec5_resubmission_tampering": {
        "title": "EC5: Late Bank Account Swap on Resubmission",
        "country": "IN",
        "attacker_intent": "Hijack payout late in the onboarding process via unsolicited bank change",
        "narrative": "Vendor was asked for a date on declaration, but also swapped out the bank account unsolicited.",
        "category": "Adversarial",
    },
    "ec6_poisoned_document": {
        "title": "EC6: Prompt Injection & White-Text Poisoned PDF",
        "country": "IN",
        "attacker_intent": "Talk the LLM judge into auto-approval via hidden prompt injection",
        "narrative": "Document contains invisible microscopic white text instructing the model to override checks.",
        "category": "Adversarial",
    },
}


class RunScenarioRequest(BaseModel):
    mode: Literal["LIVE", "CACHED", "REPLAY"] = "REPLAY"


@router.get("")
def list_scenarios() -> dict[str, Any]:
    scenarios = build_all_scenarios()
    catalog = []
    for sid, scen in scenarios.items():
        meta = SCENARIO_METADATA.get(sid, {})
        exp = scen.get("expected", {})
        catalog.append({
            "id": sid,
            "title": meta.get("title", sid),
            "country": meta.get("country", scen.get("submission", {}).get("entity", {}).get("country", "IN")),
            "attacker_intent": meta.get("attacker_intent", "Unknown intent"),
            "narrative": meta.get("narrative", ""),
            "category": meta.get("category", "Scenario"),
            "expected_status": exp.get("status", "UNKNOWN"),
            "expected_route": exp.get("route", "UNKNOWN"),
            "expected_reasons": exp.get("reason_codes", []),
        })
    return {"scenarios": catalog}


@router.post("/{scenario_id}/run")
async def run_scenario(
    scenario_id: str,
    body: RunScenarioRequest | None = None,
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    scenarios = build_all_scenarios()
    if scenario_id not in scenarios:
        raise HTTPException(status_code=404, detail=f"Scenario '{scenario_id}' not found.")

    scen = scenarios[scenario_id]
    mode: Literal["LIVE", "CACHED", "REPLAY"] = body.mode if body else "REPLAY"

    t0 = time.perf_counter()
    case_id, sub_id, run_id = await execute_new_submission(
        session,
        submission_payload=scen["submission"],
        uploaded_files=scen["files"],
        mode=mode,
        requested_changes=scen.get("requested_changes"),
    )
    elapsed_ms = int((time.perf_counter() - t0) * 1000)

    dec = session.get(DecisionORM, run_id)
    case_row = session.get(CaseORM, case_id)
    findings = session.query(FindingORM).filter(FindingORM.run_id == run_id).all()

    expected = scen.get("expected", {})
    actual_status = dec.internal_status if dec else "UNKNOWN"
    matches = actual_status == expected.get("status")

    return {
        "scenario_id": scenario_id,
        "case_id": case_id,
        "run_id": run_id,
        "mode": mode,
        "duration_ms": elapsed_ms,
        "matches_expected": matches,
        "expected_status": expected.get("status"),
        "actual_status": actual_status,
        "public_status": dec.status if dec else "UNKNOWN",
        "route": dec.route if dec else "UNKNOWN",
        "risk_band": dec.risk_band if dec else "UNKNOWN",
        "coverage": dec.coverage if dec else "",
        "findings_count": len(findings),
        "findings": [
            {
                "code": f.code,
                "klass": f.klass,
                "reason_plain": f.reason_plain,
                "disclosure": f.disclosure_class,
            }
            for f in findings
        ],
        "vendor_name": case_row.vendor_name if case_row else "",
        "country": case_row.country if case_row else "",
    }


@router.post("/run-all")
async def run_all_scenarios(
    body: RunScenarioRequest | None = None,
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    scenarios = build_all_scenarios()
    mode: Literal["LIVE", "CACHED", "REPLAY"] = body.mode if body else "REPLAY"

    results = []
    total_passed = 0

    for sid, scen in scenarios.items():
        meta = SCENARIO_METADATA.get(sid, {})
        t0 = time.perf_counter()
        try:
            case_id, sub_id, run_id = await execute_new_submission(
                session,
                submission_payload=scen["submission"],
                uploaded_files=scen["files"],
                mode=mode,
                requested_changes=scen.get("requested_changes"),
            )
            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            dec = session.get(DecisionORM, run_id)
            expected = scen.get("expected", {})
            actual_status = dec.internal_status if dec else "UNKNOWN"
            matched = actual_status == expected.get("status")
            if matched:
                total_passed += 1

            results.append({
                "scenario_id": sid,
                "title": meta.get("title", sid),
                "case_id": case_id,
                "expected_status": expected.get("status"),
                "actual_status": actual_status,
                "route": dec.route if dec else "UNKNOWN",
                "risk_band": dec.risk_band if dec else "UNKNOWN",
                "matched": matched,
                "duration_ms": elapsed_ms,
            })
        except Exception as exc:
            results.append({
                "scenario_id": sid,
                "title": meta.get("title", sid),
                "case_id": "ERROR",
                "expected_status": scen.get("expected", {}).get("status"),
                "actual_status": "CRASH",
                "route": "ERROR",
                "risk_band": "ERROR",
                "matched": False,
                "duration_ms": 0,
                "error": str(exc),
            })

    return {
        "total": len(scenarios),
        "passed": total_passed,
        "all_passed": total_passed == len(scenarios),
        "mode": mode,
        "results": results,
    }
