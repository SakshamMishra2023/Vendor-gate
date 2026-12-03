"""Germany (DE) S4 deterministic identifier rules R-DE-001..R-DE-004."""

from __future__ import annotations

from typing import Any

from app.core.security import mask_identifier
from app.models.contracts import CheckResult, EvidenceRef
from app.rules.registry import RuleContext, rule
from app.validators.bic import validate_bic
from app.validators.commercial_reg_de import de_legal_form_matches_entity, validate_commercial_reg_de
from app.validators.iban import validate_iban
from app.validators.vat_de import validate_de_vat


def _get_tax(sub: dict[str, Any], scheme: str) -> str | None:
    for item in sub.get("tax", []):
        if str(item.get("scheme", "")).upper() in {scheme.upper(), "UST_IDNR", "VAT"}:
            val = str(item.get("value", "")).strip()
            return val or None
    return None


@rule(
    id="R-DE-001",
    stage="S4",
    jurisdictions=["DE"],
    plain="IBAN must match country-specific length and pass mod-97 checksum",
    on_fail="FIX",
    disclosure="SPECIFIC",
    required=True,
)
def rule_de_001_iban(ctx: RuleContext) -> CheckResult:
    iban = str(ctx.submission.get("bank", {}).get("account_number_or_iban") or "").strip()
    if not iban:
        return CheckResult(rule_id="R-DE-001", outcome="UNKNOWN", required=True, reason_plain="IBAN missing")
    res = validate_iban(iban)
    return CheckResult(
        rule_id="R-DE-001",
        outcome="PASS" if res.valid else "FAIL",
        measured={"iban_country": res.country, "valid": res.valid},
        evidence=[EvidenceRef(source="form", snippet=f"IBAN {mask_identifier(res.normalized)}: {res.reason}")],
        required=True,
        reason_plain=res.reason,
    )


@rule(
    id="R-DE-002",
    stage="S4",
    jurisdictions=["DE"],
    plain="SWIFT/BIC must pass structure and its country letters must match the IBAN country",
    on_fail="FIX",
    disclosure="SPECIFIC",
    required=True,
)
def rule_de_002_bic(ctx: RuleContext) -> CheckResult:
    bic = str(ctx.submission.get("bank", {}).get("swift_bic") or "").strip()
    iban = str(ctx.submission.get("bank", {}).get("account_number_or_iban") or "").strip()
    if not bic:
        return CheckResult(rule_id="R-DE-002", outcome="UNKNOWN", required=True, reason_plain="SWIFT/BIC missing")
    b_res = validate_bic(bic)
    if not b_res.valid:
        return CheckResult(rule_id="R-DE-002", outcome="FAIL", required=True, reason_plain=b_res.reason)
    i_res = validate_iban(iban)
    if i_res.valid and i_res.country and b_res.country != i_res.country:
        return CheckResult(
            rule_id="R-DE-002",
            outcome="FAIL",
            measured={"bic_country": b_res.country, "iban_country": i_res.country},
            evidence=[EvidenceRef(source="form", snippet=f"BIC country {b_res.country} != IBAN country {i_res.country}")],
            required=True,
            reason_plain=f"BIC country '{b_res.country}' does not match IBAN country '{i_res.country}'",
        )
    return CheckResult(
        rule_id="R-DE-002",
        outcome="PASS",
        measured={"bic_country": b_res.country},
        evidence=[EvidenceRef(source="form", snippet=f"Valid BIC matching IBAN country {b_res.country}")],
        required=True,
        reason_plain="Valid BIC structure and country matches IBAN",
    )


@rule(
    id="R-DE-003",
    stage="S4",
    jurisdictions=["DE"],
    plain="German VAT ID (USt-IdNr) must match DE + 9 digits and pass ISO 7064 checksum",
    on_fail="FIX",
    disclosure="SPECIFIC",
    required=True,
)
def rule_de_003_vat(ctx: RuleContext) -> CheckResult:
    vat = _get_tax(ctx.submission, "VAT_ID")
    if not vat:
        return CheckResult(rule_id="R-DE-003", outcome="UNKNOWN", required=True, reason_plain="German VAT ID missing")
    res = validate_de_vat(vat)
    return CheckResult(
        rule_id="R-DE-003",
        outcome="PASS" if res.valid else "FAIL",
        evidence=[EvidenceRef(source="form", snippet=f"VAT {mask_identifier(res.normalized)}: {res.reason}")],
        required=True,
        reason_plain=res.reason,
    )


@rule(
    id="R-DE-004",
    stage="S4",
    jurisdictions=["DE"],
    plain="Commercial register (HRA/HRB) format and legal-form suffix (GmbH, UG, AG) must align with entity type",
    on_fail="FIX",
    disclosure="SPECIFIC",
    required=True,
)
def rule_de_004_commercial_reg(ctx: RuleContext) -> CheckResult:
    entity = ctx.submission.get("entity", {})
    hr = str(entity.get("incorporation_number") or "").strip()
    legal_name = str(entity.get("legal_name") or "").strip()
    entity_type = str(entity.get("entity_type") or "company").strip()

    hr_res = validate_commercial_reg_de(hr)
    form_ok = de_legal_form_matches_entity(legal_name, entity_type)
    if hr_res.valid and form_ok:
        return CheckResult(
            rule_id="R-DE-004",
            outcome="PASS",
            measured={"register": hr_res.register_type, "form_ok": True},
            evidence=[EvidenceRef(source="form", snippet=f"{hr_res.reason}; legal form matches {entity_type}")],
            required=True,
            reason_plain="German commercial register and legal form match entity type",
        )
    reason = hr_res.reason if not hr_res.valid else f"Legal form in '{legal_name}' does not match '{entity_type}'"
    return CheckResult(
        rule_id="R-DE-004",
        outcome="FAIL",
        measured={"hr_valid": hr_res.valid, "form_ok": form_ok},
        evidence=[EvidenceRef(source="form", snippet=reason)],
        required=True,
        reason_plain=reason,
    )
