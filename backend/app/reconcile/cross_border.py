"""Cross-border bank vs incorporation/tax country reconciler (R-REC-004)."""

from __future__ import annotations

from typing import Any

from app.models.contracts import CheckResult, EvidenceRef


def reconcile_cross_border(sub: dict[str, Any]) -> CheckResult:
    inc_country = str(sub.get("entity", {}).get("country", "")).upper().strip()
    bank_country = str(sub.get("bank", {}).get("bank_country", "")).upper().strip()
    iban = str(sub.get("bank", {}).get("account_number_or_iban", "")).upper().strip()
    iban_country = iban[:2] if len(iban) >= 4 and iban[:2].isalpha() and iban[2:4].isdigit() else None

    effective_bank_country = iban_country or bank_country
    if not inc_country or not effective_bank_country:
        return CheckResult(
            rule_id="R-REC-004",
            outcome="UNKNOWN",
            required=False,
            reason_plain="Missing incorporation or bank country",
        )

    matches = inc_country == effective_bank_country
    return CheckResult(
        rule_id="R-REC-004",
        outcome="PASS" if matches else "FAIL",
        measured={
            "incorporation_country": inc_country,
            "bank_country": effective_bank_country,
        },
        evidence=[
            EvidenceRef(
                source="form",
                snippet=f"Incorporation country={inc_country}, bank country={effective_bank_country}",
            )
        ],
        required=False,
        reason_plain=(
            f"Bank country ({effective_bank_country}) matches incorporation country ({inc_country})"
            if matches
            else f"Foreign bank country ({effective_bank_country}) differs from incorporation country ({inc_country})"
        ),
    )
