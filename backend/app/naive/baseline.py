"""Deterministic naive onboarding baseline pipeline for comparison view.

Simulates the standard legacy / naive vendor onboarding system:
- Regex and basic checksum on identifiers
- Document presence check
- Simple fuzzy string matching (score >= 0.80) on declared vs document name
- No cross-document correlation, no identity graph, no delta engine, no prompt injection checks.
"""

from __future__ import annotations

from difflib import SequenceMatcher
from typing import Any

from app.validators.aba import validate_aba
from app.validators.cin import validate_cin
from app.validators.ein import validate_ein
from app.validators.gstin import validate_gstin
from app.validators.iban import validate_iban
from app.validators.ifsc import validate_ifsc
from app.validators.pan import validate_pan
from app.validators.vat_de import validate_de_vat


def _fuzzy_score(s1: str, s2: str) -> float:
    if not s1 or not s2:
        return 0.0
    return SequenceMatcher(None, s1.strip().lower(), s2.strip().lower()).ratio()


def run_naive_baseline(submission_payload: dict[str, Any], documents: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Run naive baseline checks over a submission payload and return verdict and findings."""
    checks: list[dict[str, Any]] = []
    entity = submission_payload.get("entity", {})
    bank = submission_payload.get("bank", {})
    tax_list = submission_payload.get("tax", [])
    country = str(entity.get("country", "")).upper()
    legal_name = str(entity.get("legal_name", "")).strip()

    # 1. Document presence check
    docs = documents or []
    doc_check_pass = len(docs) >= 1
    checks.append({
        "check": "DOCUMENTS_PRESENT",
        "description": "At least one supporting document uploaded",
        "passed": doc_check_pass,
        "detail": f"{len(docs)} documents provided",
    })

    # 2. Check identifier regex / checksums
    id_checks_passed = True
    for tax in tax_list:
        scheme = str(tax.get("scheme", "")).upper()
        val = str(tax.get("value", "")).strip()
        if not val:
            continue
        v_res = False
        if scheme == "GSTIN":
            v_res = validate_gstin(val).valid
        elif scheme == "PAN":
            v_res = validate_pan(val).valid
        elif scheme == "CIN":
            v_res = validate_cin(val).valid
        elif scheme == "EIN":
            v_res = validate_ein(val).valid
        elif scheme in ("VAT_ID", "UST_ID"):
            v_res = validate_de_vat(val).valid
        else:
            v_res = len(val) >= 5

        checks.append({
            "check": f"VALID_{scheme}",
            "description": f"Validate structure of {scheme}",
            "passed": v_res,
            "detail": f"{scheme}={val} -> valid={v_res}",
        })
        if not v_res:
            id_checks_passed = False

    # Bank identifier
    routing = str(bank.get("routing_code", "")).strip()
    acct = str(bank.get("account_number_or_iban", "")).strip()
    bank_pass = True
    if routing:
        if country == "IN":
            b_val = validate_ifsc(routing).valid
            checks.append({"check": "VALID_IFSC", "description": "Validate IFSC routing", "passed": b_val, "detail": routing})
            if not b_val:
                bank_pass = False
        elif country == "US":
            b_val = validate_aba(routing).valid
            checks.append({"check": "VALID_ABA", "description": "Validate ABA routing", "passed": b_val, "detail": routing})
            if not b_val:
                bank_pass = False
    if acct:
        if acct.startswith(("DE", "FR", "GB", "NL", "ES", "IT")):
            iban_val = validate_iban(acct).valid
            checks.append({"check": "VALID_IBAN", "description": "Validate IBAN format/checksum", "passed": iban_val, "detail": acct[:4] + "..."})
            if not iban_val:
                bank_pass = False
        else:
            checks.append({"check": "ACCOUNT_STRUCTURE", "description": "Account number has digits", "passed": len(acct) >= 6, "detail": acct[-4:]})

    # 3. Fuzzy Name Match on bank / documents (naive uses 0.80 cutoff)
    beneficiary = str(bank.get("beneficiary_name", "")).strip()
    name_score = _fuzzy_score(legal_name, beneficiary) if (legal_name and beneficiary) else 1.0
    name_pass = name_score >= 0.80
    checks.append({
        "check": "FUZZY_NAME_MATCH",
        "description": "Fuzzy string match between legal name and bank beneficiary >= 0.80",
        "passed": name_pass,
        "detail": f"Score {name_score:.3f} (legal: '{legal_name}' vs bank: '{beneficiary}')",
    })

    all_passed = doc_check_pass and id_checks_passed and bank_pass and name_pass
    naive_status = "APPROVED" if all_passed else "REJECTED"
    naive_route = "AUTO" if all_passed else "MANUAL"

    return {
        "status": naive_status,
        "route": naive_route,
        "checks": checks,
        "all_passed": all_passed,
        "passed_count": sum(1 for c in checks if c["passed"]),
        "total_checks": len(checks),
        "name_score": round(name_score, 3),
        "pipeline": "Naive Baseline (Regex + Doc Present + Fuzzy >= 0.80)",
    }
