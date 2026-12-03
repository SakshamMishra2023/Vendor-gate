"""Unit tests for the hash-chained event log and tampering detection."""

from __future__ import annotations

import json

from sqlalchemy import update

from app.core.events import GENESIS_HASH, append_event, verify_chain
from app.models.orm import CaseORM, EventORM, RunORM


def _seed_case_and_run(session, case_id: str = "VG-TEST-001", run_id: str = "run_test_001") -> None:
    session.add(CaseORM(case_id=case_id, vendor_name="Test Vendor Pvt Ltd", country="IN"))
    session.add(RunORM(run_id=run_id, case_id=case_id, status="RUNNING", mode="REPLAY"))
    session.commit()


def test_hash_chain_verifies_and_detects_tampering(db_session) -> None:
    _seed_case_and_run(db_session)

    ev1 = append_event(
        db_session,
        case_id="VG-TEST-001",
        run_id="run_test_001",
        stage="S0",
        event_type="submission.received",
        payload={"vendor": "Test Vendor Pvt Ltd"},
        mode="REPLAY",
    )
    ev2 = append_event(
        db_session,
        case_id="VG-TEST-001",
        run_id="run_test_001",
        stage="S1",
        event_type="policy.selected",
        payload={"policy_id": "IN-COMPANY-DOMESTIC"},
        mode="REPLAY",
    )
    ev3 = append_event(
        db_session,
        case_id="VG-TEST-001",
        run_id="run_test_001",
        stage="S2",
        event_type="doc.classified",
        payload={"slot": "gst_certificate", "type": "GST_REG_CERT"},
        mode="REPLAY",
    )
    db_session.commit()

    assert ev1.prev_hash == GENESIS_HASH
    assert ev2.prev_hash == ev1.hash
    assert ev3.prev_hash == ev2.hash

    res = verify_chain(db_session, "VG-TEST-001")
    assert res.verified is True
    assert res.event_count == 3
    assert res.head_hash == ev3.hash
    assert res.first_broken_seq is None

    # Tamper with event #2 payload directly in DB
    db_session.execute(
        update(EventORM)
        .where(EventORM.case_id == "VG-TEST-001", EventORM.seq == 2)
        .values(payload_json=json.dumps({"policy_id": "TAMPERED"}))
    )
    db_session.commit()

    broken = verify_chain(db_session, "VG-TEST-001")
    assert broken.verified is False
    assert broken.first_broken_seq == 2


def test_event_payload_redacts_raw_sensitive_fields(db_session) -> None:
    _seed_case_and_run(db_session, case_id="VG-TEST-002", run_id="run_test_002")
    ev = append_event(
        db_session,
        case_id="VG-TEST-002",
        run_id="run_test_002",
        stage="S0",
        event_type="submission.received",
        payload={"account_number": "918273645501", "gstin": "27AABCK1234F1ZZ"},
    )
    db_session.commit()

    assert "918273645501" not in ev.payload_json
    assert "5501" in ev.payload_json
    assert "27AABCK1234F1ZZ" not in ev.payload_json
    assert "F1ZZ" in ev.payload_json
