"""Cross-source bank account and routing/IFSC consistency reconciler (R-REC-006)."""

from __future__ import annotations

import re
from typing import Any

from app.core.security import mask_identifier
from app.extraction.schemas.documents import ExtractedFieldRecord
from app.models.contracts import CheckResult, EvidenceRef


def _norm(val: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", val.upper().strip())


def reconcile_bank_cross_source(sub: dict[str, Any], extractions: list[ExtractedFieldRecord]) -> CheckResult:
    bank = sub.get("bank", {})
    form_acct = _norm(str(bank.get("account_number_or_iban", "")))
    form_code = _norm(str(bank.get("national_code") or bank.get("swift_bic") or ""))

    doc_accts = {
        _norm(r.value)
        for r in extractions
        if r.field == "account_number_or_iban" and r.value
    }
    doc_codes = {
        _norm(r.value)
        for r in extractions
        if r.field == "ifsc_or_routing_or_bic" and r.value
    }

    acct_mismatch = bool(form_acct and doc_accts and (form_acct not in doc_accts or len(doc_accts) > 1))
    code_mismatch = bool(form_code and doc_codes and (form_code not in doc_codes or len(doc_codes) > 1))

    if acct_mismatch or code_mismatch:
        return CheckResult(
            rule_id="R-REC-006",
            outcome="FAIL",
            measured={
                "acct_mismatch": acct_mismatch,
                "code_mismatch": code_mismatch,
                "form_acct_masked": mask_identifier(form_acct),
            },
            evidence=[
                EvidenceRef(
                    source="reconcile:bank",
                    snippet=f"Bank cross-source conflict (acct_mismatch={acct_mismatch}, code_mismatch={code_mismatch})",
                )
            ],
            required=True,
            reason_plain="Bank account number or routing/IFSC code differs across submitted form and bank documents",
        )

    return CheckResult(
        rule_id="R-REC-006",
        outcome="PASS",
        measured={"doc_account_sources": len(doc_accts), "doc_code_sources": len(doc_codes)},
        evidence=[
            EvidenceRef(
                source="reconcile:bank",
                snippet=f"Bank account ({mask_identifier(form_acct)}) and routing code agree across sources",
            )
        ],
        required=True,
        reason_plain="Bank account number and routing/IFSC code agree across form and documents",
    )
