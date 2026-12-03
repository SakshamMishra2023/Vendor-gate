"""Unit tests for comms linter (seeded leaky email), overrides, near-match bank, and simulated clock."""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient

from app.comms.linter import lint_vendor_email
from app.core import db as db_mod
from app.core.clock import sim_now
from app.intel.fingerprints import find_near_match_bank_accounts, store_case_identifiers
from app.intel.sanctions import load_sanctions_index, screen_sanctions
from app.main import app
from app.models.contracts import CommunicationItem, CommunicationPlan, Email
from app.models.orm import CaseORM, RunORM


def test_linter_blocks_seeded_leaky_emails_and_unmasked_identifiers() -> None:
    plan = CommunicationPlan(
        case_id="VG-LEAK-1",
        vendor_display_name="Acme Supplies",
        status="PENDING",
        route="human",
        items=[
            CommunicationItem(
                finding_code="R-REC-002",
                disclosure="SPECIFIC",
                vendor_instruction="Please confirm your bank account holder name.",
                internal_note="Mismatch",
            )
        ],
        magic_link_url="http://localhost:8000/vendor/reply?token=abc",
    )

    leaky_fraud = Email(
        subject="Update",
        vendor_body=(
            "Hello Acme, your account was flagged for fraud and matched our sanctions watchlist "
            "via R-INT-001. Please confirm your bank account holder name at http://localhost:8000/vendor/reply?token=abc"
        ),
        internal_body="internal",
        template_used="w1",
    )
    rep1 = lint_vendor_email(leaky_fraud, plan, raw_sensitive_values=["918273645501"])
    assert rep1.passed is False
    assert "flagged" in rep1.banned_hits
    assert "fraud" in rep1.banned_hits
    assert "watchlist" in rep1.banned_hits
    assert "R-INT-001" in rep1.banned_hits

    leaky_raw_acct = Email(
        subject="Update",
        vendor_body=(
            "Please confirm bank account 918273645501 and holder name via "
            "http://localhost:8000/vendor/reply?token=abc"
        ),
        internal_body="internal",
        template_used="w1",
    )
    rep2 = lint_vendor_email(leaky_raw_acct, plan, raw_sensitive_values=["918273645501"])
    assert rep2.passed is False
    assert len(rep2.unmasked_identifiers) == 1

    clean = Email(
        subject="Update",
        vendor_body=(
            "Hello Acme, please confirm your bank account holder name (ending 5501) via "
            "http://localhost:8000/vendor/reply?token=abc"
        ),
        internal_body="internal",
        template_used="w1",
    )
    assert lint_vendor_email(clean, plan, raw_sensitive_values=["918273645501"]).passed is True


def test_symmetric_delete_near_match_bank_and_fictional_sanctions(db_session) -> None:
    store_case_identifiers(
        db_session,
        ref_id="VND-SEED-1",
        identifiers={"bank_account": "918273645501"},
        hmac_key="test-hmac",
        include_bank_variants=True,
    )
    db_session.commit()

    # 1-digit substitution / transposition detected without plaintext storage
    hits_swap = find_near_match_bank_accounts(
        db_session,
        raw_account="918273645510",
        hmac_key="test-hmac",
        exclude_refs={"VG-NEW-1"},
    )
    assert len(hits_swap) == 1
    assert hits_swap[0]["vendor_or_case_ref"] == "VND-SEED-1"

    hits_del = find_near_match_bank_accounts(
        db_session,
        raw_account="91827364501",
        hmac_key="test-hmac",
        exclude_refs={"VG-NEW-1"},
    )
    assert len(hits_del) == 1

    # Fictional sanctions exact & fuzzy hit
    idx = load_sanctions_index()
    exact_hits = screen_sanctions(
        names=["Boreal Crimson Logistics Ltd"],
        identifiers=["DE999888771"],
        index=idx,
    )
    assert exact_hits and exact_hits[0].match_type == "EXACT"


def test_overrides_and_simulated_clock_api(tmp_path, monkeypatch) -> None:
    test_db = tmp_path / "step3_api.db"
    engine = db_mod.build_engine(f"sqlite:///{test_db.as_posix()}")
    db_mod.init_db(engine)
    factory = db_mod.sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    monkeypatch.setattr(db_mod, "_engine", engine)
    monkeypatch.setattr(db_mod, "_SessionLocal", factory)

    with factory() as s:
        now = sim_now(s)
        s.add(
            CaseORM(
                case_id="VG-OVR-1",
                vendor_name="Hold Corp",
                country="US",
                current_status="UNDER_REVIEW",
                route="human",
                risk_band="HIGH",
            )
        )
        s.add(
            CaseORM(
                case_id="VG-SLA-1",
                vendor_name="Pending Corp",
                country="US",
                current_status="PENDING",
                route="vendor",
                risk_band="MEDIUM",
                sla_due=now + timedelta(days=14),
            )
        )
        s.add(RunORM(run_id="run_ovr", case_id="VG-OVR-1", status="COMPLETED", mode="REPLAY"))
        s.add(RunORM(run_id="run_sla", case_id="VG-SLA-1", status="COMPLETED", mode="REPLAY"))
        s.commit()

    with TestClient(app) as client:
        # Second approver required for UNDER_REVIEW -> approve
        bad_ovr = client.post(
            "/api/cases/VG-OVR-1/override",
            json={"actor": "alice", "role": "Reviewer", "action": "approve", "reason": "Verified call-back"},
        )
        assert bad_ovr.status_code == 400

        ok_ovr = client.post(
            "/api/cases/VG-OVR-1/override",
            json={
                "actor": "alice",
                "role": "Reviewer",
                "action": "approve",
                "reason": "Verified call-back",
                "second_approver": "bob",
            },
        )
        assert ok_ovr.status_code == 200
        assert ok_ovr.json()["current_status"] == "APPROVED"

        # Advance clock 7 days -> reminder; advance another 8 days -> expired WITHDRAWN
        c1 = client.post("/api/clock/advance", json={"days": 7}).json()
        assert "VG-SLA-1" in c1["reminders_sent"]
        c2 = client.post("/api/clock/advance", json={"days": 8}).json()
        assert "VG-SLA-1" in c2["expired_withdrawn"]

        # Rulebook lists full catalog
        rb = client.get("/api/rulebook").json()
        assert rb["count"] >= 25
        rule_ids = {r["id"] for r in rb["rules"]}
        assert {"R-IN-001", "R-US-001", "R-DE-001", "R-REC-001", "R-INT-001", "R-LIF-001"} <= rule_ids
    engine.dispose()
