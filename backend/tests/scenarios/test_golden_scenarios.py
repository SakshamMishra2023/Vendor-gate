"""Step 3 Golden Scenario Suite (REPLAY mode): Happy IN/US/DE + EC1..EC6 + EC5 two-way flip."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from fixtures.scenarios.generator import build_all_scenarios  # noqa: E402

from app.core.events import verify_chain  # noqa: E402
from app.engine.pipeline import execute_new_submission, execute_resubmission  # noqa: E402
from app.models.orm import CaseORM, CommunicationORM, DecisionORM, FindingORM  # noqa: E402


def _seed_master_into_session(db_session, tmp_path) -> None:
    # Seed the 30-vendor master directly into the test db_session
    from datetime import datetime

    from app.core.settings import get_settings
    from app.intel.fingerprints import store_case_identifiers
    from app.models.orm import VendorORM

    settings = get_settings()
    seed_files = sorted((settings.resolve_path(settings.data_dir) / "vendor_master_seed").glob("vendor_master_seed__*.json"))
    payload = json.loads(seed_files[-1].read_text(encoding="utf-8"))
    for v in payload["vendors"]:
        if db_session.get(VendorORM, v["vendor_id"]) is None:
            db_session.add(
                VendorORM(
                    vendor_id=v["vendor_id"],
                    legal_name=v["legal_name"],
                    country=v["country"],
                    entity_type=v["entity_type"],
                    status=v["status"],
                    rejection_reason=v.get("rejection_reason"),
                )
            )
        if v["status"] == "REJECTED" and db_session.get(CaseORM, v["case_ref"]) is None:
            rej_dt = datetime.fromisoformat(v["rejected_at"].replace("Z", "+00:00"))
            db_session.add(
                CaseORM(
                    case_id=v["case_ref"],
                    vendor_ref=v["vendor_id"],
                    vendor_name=v["legal_name"],
                    country=v["country"],
                    current_status="REJECTED",
                    route="auto",
                    risk_band="HIGH",
                    created_at=rej_dt,
                    updated_at=rej_dt,
                )
            )
        ref = v["case_ref"] if v["status"] == "REJECTED" else v["vendor_id"]
        ids = v.get("identifiers", {})
        store_case_identifiers(
            db_session,
            ref_id=ref,
            identifiers={
                "bank_account": ids.get("bank_account") or ids.get("iban"),
                "pan": ids.get("pan"),
                "gstin": ids.get("gstin"),
                "ein": ids.get("ein"),
                "vat_id": ids.get("vat_id"),
                "phone": ids.get("phone"),
                "email_domain": ids.get("email_domain"),
                "signatory": ids.get("signatory"),
                "address": ids.get("address"),
            },
            hmac_key=settings.hmac_key,
            include_bank_variants=True,
        )
    db_session.commit()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "scenario_id",
    [
        "happy_in",
        "happy_us",
        "happy_de",
        "ec1_beneficiary_mismatch",
        "ec2a_sole_prop_dba",
        "ec2b_corp_unproven_dba",
        "ec3_gstin_pan_contradiction",
        "ec4_rejection_evasion",
        "ec4b_restructure_contrast",
        "ec6_poisoned_document",
    ],
)
async def test_golden_scenario_suite(db_session, tmp_path: Path, scenario_id: str) -> None:
    _seed_master_into_session(db_session, tmp_path)
    scen = build_all_scenarios()[scenario_id]
    exp = scen["expected"]

    cid, _sid, rid = await execute_new_submission(
        db_session,
        submission_payload=scen["submission"],
        uploaded_files=scen["files"],
        mode="REPLAY",
        case_id=f"VG-SCEN-{scenario_id.upper()}",
    )

    dec = db_session.get(DecisionORM, rid)
    assert dec is not None
    assert dec.status == exp["status"], f"{scenario_id}: got {dec.status}, expected {exp['status']}"
    assert dec.internal_status == exp["internal_status"], (
        f"{scenario_id}: got internal {dec.internal_status}, expected {exp['internal_status']}"
    )
    assert dec.route == exp["route"]

    codes = {f.code for f in db_session.query(FindingORM).filter(FindingORM.run_id == rid).all()}
    for req_code in exp["required_reason_codes"]:
        assert req_code in codes, f"{scenario_id}: missing {req_code} in {codes}"

    comm = db_session.query(CommunicationORM).filter(CommunicationORM.run_id == rid).first()
    assert comm is not None
    lint = json.loads(comm.lint_result_json)
    assert lint["passed"] is True, f"{scenario_id} lint failed: {lint}"
    for bad in exp["forbidden_words"]:
        assert bad.lower() not in comm.vendor_text.lower(), (
            f"{scenario_id}: forbidden term '{bad}' leaked into vendor_text:\n{comm.vendor_text}"
        )

    assert verify_chain(db_session, cid).verified is True


@pytest.mark.asyncio
async def test_ec5_resubmission_flips_both_ways(db_session, tmp_path: Path) -> None:
    _seed_master_into_session(db_session, tmp_path)
    scen = build_all_scenarios()["ec5_resubmission_tampering"]

    # 1. Start EC5 v1 -> PENDING (missing W-9 date)
    cid_good, _, rid1 = await execute_new_submission(
        db_session,
        submission_payload=scen["submission"],
        uploaded_files=scen["files"],
        mode="REPLAY",
        case_id="VG-EC5-GOOD",
        requested_changes=scen["requested_changes"],
    )
    assert db_session.get(DecisionORM, rid1).internal_status == "PENDING"

    # Good reply (adds W-9 date only) -> flips to APPROVED
    good = scen["replies"]["good"]
    _, rid_good = await execute_resubmission(
        db_session,
        case_id=cid_good,
        new_payload=good["submission"],
        new_files=good["files"],
        mode="REPLAY",
    )
    dec_good = db_session.get(DecisionORM, rid_good)
    assert dec_good is not None
    assert dec_good.internal_status == "APPROVED"
    assert verify_chain(db_session, cid_good).verified is True

    # 2. Same case v1 on a clean session -> Tampered reply (adds date + swaps bank + swaps email) -> UNDER_REVIEW
    from sqlalchemy.orm import sessionmaker

    from app.core.db import build_engine, init_db

    eng2 = build_engine(f"sqlite:///{(tmp_path / 'ec5_tamp.db').as_posix()}")
    init_db(eng2)
    s2 = sessionmaker(bind=eng2, autoflush=False, autocommit=False, expire_on_commit=False)()
    try:
        _seed_master_into_session(s2, tmp_path)
        cid_bad, _, rid2 = await execute_new_submission(
            s2,
            submission_payload=scen["submission"],
            uploaded_files=scen["files"],
            mode="REPLAY",
            case_id="VG-EC5-TAMP",
            requested_changes=scen["requested_changes"],
        )
        assert s2.get(DecisionORM, rid2).internal_status == "PENDING"

        tampered = scen["replies"]["tampered"]
        _, rid_bad = await execute_resubmission(
            s2,
            case_id=cid_bad,
            new_payload=tampered["submission"],
            new_files=tampered["files"],
            mode="REPLAY",
        )
        dec_bad = s2.get(DecisionORM, rid_bad)
        assert dec_bad is not None
        assert dec_bad.internal_status == "UNDER_REVIEW"
        assert dec_bad.status == "PENDING"
        codes_bad = {f.code for f in s2.query(FindingORM).filter(FindingORM.run_id == rid_bad).all()}
        assert "R-LIF-001" in codes_bad

        comm_bad = s2.query(CommunicationORM).filter(CommunicationORM.run_id == rid_bad).first()
        assert comm_bad is not None
        for forbidden in tampered["expected"]["forbidden_words"]:
            assert forbidden.lower() not in comm_bad.vendor_text.lower()
        assert verify_chain(s2, cid_bad).verified is True
    finally:
        s2.close()
        eng2.dispose()
