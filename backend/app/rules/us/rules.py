"""United States (US) S4 deterministic identifier rules R-US-001..R-US-005."""

from __future__ import annotations

from typing import Any

from app.core.security import mask_identifier
from app.models.contracts import CheckResult, EvidenceRef
from app.rules.registry import RuleContext, rule
from app.validators.aba import validate_aba
from app.validators.ein import validate_ein


def _get_tax(sub: dict[str, Any], scheme: str) -> str | None:
    for item in sub.get("tax", []):
        if str(item.get("scheme", "")).upper() == scheme.upper():
            val = str(item.get("value", "")).strip()
            return val or None
    return None


@rule(
    id="R-US-001",
    stage="S4",
    jurisdictions=["US"],
    plain="ABA routing number must be 9 digits passing the 3-7-1 weighted checksum",
    on_fail="FIX",
    disclosure="SPECIFIC",
    required=True,
)
def rule_us_001_aba(ctx: RuleContext) -> CheckResult:
    aba = str(ctx.submission.get("bank", {}).get("national_code") or "").strip()
    if not aba:
        return CheckResult(rule_id="R-US-001", outcome="UNKNOWN", required=True, reason_plain="ABA routing number missing")
    res = validate_aba(aba)
    return CheckResult(
        rule_id="R-US-001",
        outcome="PASS" if res.valid else "FAIL",
        evidence=[EvidenceRef(source="form", snippet=res.reason)],
        required=True,
        reason_plain=res.reason,
    )


@rule(
    id="R-US-002",
    stage="S4",
    jurisdictions=["US"],
    plain="US EIN must follow NN-NNNNNNN format with a valid IRS prefix",
    on_fail="FIX",
    disclosure="SPECIFIC",
    required=True,
)
def rule_us_002_ein(ctx: RuleContext) -> CheckResult:
    ein = _get_tax(ctx.submission, "EIN")
    entity_type = str(ctx.submission.get("entity", {}).get("entity_type", "company")).lower()
    if not ein and entity_type in {"sole_proprietor", "individual"}:
        return CheckResult(rule_id="R-US-002", outcome="PASS", required=True, reason_plain="Sole proprietor may use SSN/EIN")
    if not ein:
        return CheckResult(rule_id="R-US-002", outcome="UNKNOWN", required=True, reason_plain="EIN missing")
    res = validate_ein(ein)
    return CheckResult(
        rule_id="R-US-002",
        outcome="PASS" if res.valid else "FAIL",
        evidence=[EvidenceRef(source="form", snippet=f"EIN {mask_identifier(res.normalized)}: {res.reason}")],
        required=True,
        reason_plain=res.reason,
    )


@rule(
    id="R-US-003",
    stage="S4",
    jurisdictions=["US"],
    plain="Form W-9 must be both signed and dated",
    on_fail="FIX",
    disclosure="SPECIFIC",
    required=True,
)
def rule_us_003_w9_signed_dated(ctx: RuleContext) -> CheckResult:
    signed_dated = ctx.extracted.get("w9_signed_and_dated")
    if signed_dated is None:
        return CheckResult(
            rule_id="R-US-003",
            outcome="UNKNOWN",
            evidence=[EvidenceRef(source="doc:us_w9", snippet="Could not determine W-9 signature/date")],
            required=True,
            reason_plain="Could not verify whether Form W-9 is signed and dated",
        )
    ok = str(signed_dated).lower() == "true"
    return CheckResult(
        rule_id="R-US-003",
        outcome="PASS" if ok else "FAIL",
        evidence=[EvidenceRef(source="doc:us_w9", snippet=f"w9_signed_and_dated={ok}")],
        required=True,
        reason_plain="Form W-9 is signed and dated" if ok else "Form W-9 is missing signature or signature date",
    )


@rule(
    id="R-US-004",
    stage="S2",
    jurisdictions=["US"],
    plain="Domestic US vendors must submit Form W-9 (not foreign W-8 series)",
    on_fail="FIX",
    disclosure="SPECIFIC",
    required=True,
)
def rule_us_004_no_w8(ctx: RuleContext) -> CheckResult:
    w8_flagged = bool(ctx.extra.get("w8_detected_in_w9_slot", False))
    return CheckResult(
        rule_id="R-US-004",
        outcome="FAIL" if w8_flagged else "PASS",
        evidence=[EvidenceRef(source="doc:us_w9", snippet="W-8 series detected" if w8_flagged else "Domestic W-9 present")],
        required=True,
        reason_plain="W-8 series submitted where W-9 is required" if w8_flagged else "Correct domestic Form W-9 slot",
    )


@rule(
    id="R-US-005",
    stage="S4",
    jurisdictions=["US"],
    plain="W-9 tax classification must align with declared entity type",
    on_fail="FIX",
    disclosure="SPECIFIC",
    required=True,
)
def rule_us_005_tax_class(ctx: RuleContext) -> CheckResult:
    tax_cls = str(ctx.submission.get("declarations", {}).get("tax_classification") or "").lower().strip()
    entity_type = str(ctx.submission.get("entity", {}).get("entity_type", "company")).lower().strip()
    if not tax_cls:
        return CheckResult(rule_id="R-US-005", outcome="PASS", required=True, reason_plain="No conflicting tax classification")
    compat = {
        "sole_proprietor": {"individual", "sole_proprietor", "individual/sole proprietor"},
        "individual": {"individual", "sole_proprietor", "individual/sole proprietor"},
        "company": {"c_corp", "s_corp", "c corporation", "s corporation", "corporation", "llc"},
        "corporation": {"c_corp", "s_corp", "c corporation", "s corporation", "corporation"},
        "llc": {"llc", "c_corp", "s_corp", "partnership"},
        "partnership": {"partnership", "llc"},
    }
    allowed = compat.get(entity_type, {entity_type})
    ok = tax_cls in allowed
    return CheckResult(
        rule_id="R-US-005",
        outcome="PASS" if ok else "FAIL",
        evidence=[EvidenceRef(source="form", snippet=f"tax_classification={tax_cls}, entity_type={entity_type}")],
        required=True,
        reason_plain=(
            f"Tax classification '{tax_cls}' matches '{entity_type}'"
            if ok
            else f"Tax classification '{tax_cls}' conflicts with entity type '{entity_type}'"
        ),
    )
