"""Seed the database with the 30 synthetic vendors and HMAC-fingerprinted identifiers."""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.db import init_db, session_scope  # noqa: E402
from app.core.security import hmac_fingerprint  # noqa: E402
from app.core.settings import get_settings  # noqa: E402
from app.models.orm import CaseORM, IdentifierORM, VendorORM  # noqa: E402


def seed_vendor_master() -> int:
    settings = get_settings()
    init_db()
    seed_files = sorted((settings.resolve_path(settings.data_dir) / "vendor_master_seed").glob("vendor_master_seed__*.json"))
    if not seed_files:
        raise FileNotFoundError("Missing vendor_master_seed JSON; run scripts/build_reference_data.py first.")
    payload = json.loads(seed_files[-1].read_text(encoding="utf-8"))
    vendors = payload["vendors"]

    with session_scope() as session:
        for v in vendors:
            existing = session.get(VendorORM, v["vendor_id"])
            if existing is None:
                session.add(
                    VendorORM(
                        vendor_id=v["vendor_id"],
                        legal_name=v["legal_name"],
                        country=v["country"],
                        entity_type=v["entity_type"],
                        status=v["status"],
                        rejection_reason=v.get("rejection_reason"),
                    )
                )
            # Also seed historical rejected CaseORM rows so EC4 graph links show real case metadata
            if v["status"] == "REJECTED" and session.get(CaseORM, v["case_ref"]) is None:
                rej_dt = datetime.fromisoformat(v["rejected_at"].replace("Z", "+00:00"))
                session.add(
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

            # Seed privacy-preserving HMAC fingerprints for identifiers
            ref = v["case_ref"] if v["status"] == "REJECTED" else v["vendor_id"]
            existing_ids = session.query(IdentifierORM).filter(IdentifierORM.vendor_or_case_ref == ref).count()
            if existing_ids == 0:
                ids = v.get("identifiers", {})
                key = settings.hmac_key
                mapping = [
                    ("bank_account", ids.get("bank_account") or ids.get("iban"), 1.0),
                    ("pan", ids.get("pan"), 0.9),
                    ("gstin", ids.get("gstin"), 0.9),
                    ("ein", ids.get("ein"), 0.9),
                    ("vat_id", ids.get("vat_id"), 0.9),
                    ("phone", ids.get("phone"), 0.6),
                    ("email_domain", ids.get("email_domain"), 0.3),
                    ("signatory", ids.get("signatory"), 0.4),
                    ("address", ids.get("address"), 0.3),
                ]
                for kind, val, weight in mapping:
                    if not val:
                        continue
                    fp = hmac_fingerprint(str(val), key)
                    last4 = str(val)[-4:] if kind in {"bank_account", "iban", "pan", "gstin", "ein", "vat_id"} else ""
                    session.add(
                        IdentifierORM(
                            kind=kind,
                            fingerprint=fp,
                            last4=last4,
                            vendor_or_case_ref=ref,
                            weight=weight,
                            is_variant=False,
                        )
                    )
    return len(vendors)


if __name__ == "__main__":
    count = seed_vendor_master()
    print(f"Seeded {count} synthetic vendors and HMAC-fingerprinted identifiers.")
