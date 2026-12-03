"""Completeness rules R-CMP-001..R-CMP-004."""

from __future__ import annotations

from typing import Any

from app.models.contracts import CheckResult, EvidenceRef
from app.rules.registry import RuleContext, rule


def _get_nested(data: dict[str, Any], dotted: str) -> Any:
    cur: Any = data
    for part in dotted.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


@rule(
    id="R-CMP-001",
    stage="S1",
    jurisdictions=["ALL"],
    plain="All policy-required form fields must be present and non-empty",
    on_fail="FIX",
    disclosure="SPECIFIC",
    required=True,
)
def check_required_fields(ctx: RuleContext) -> CheckResult:
    required_fields: list[str] = ctx.policy_params.get("required_fields", [])
    missing: list[str] = []
    for path in required_fields:
        val = _get_nested(ctx.submission, path)
        if val is None or (isinstance(val, str) and not val.strip()):
            missing.append(path)
    if missing:
        return CheckResult(
            rule_id="R-CMP-001",
            outcome="FAIL",
            measured={"missing_fields": missing},
            evidence=[EvidenceRef(source="form", snippet=f"Missing: {', '.join(missing)}")],
            required=True,
            ai_dependent=False,
            reason_plain=f"Required form fields missing: {', '.join(missing)}",
        )
    return CheckResult(
        rule_id="R-CMP-001",
        outcome="PASS",
        measured={"checked_count": len(required_fields)},
        evidence=[EvidenceRef(source="form", snippet=f"{len(required_fields)} required fields present")],
        required=True,
        ai_dependent=False,
        reason_plain="All required form fields are present",
    )


@rule(
    id="R-CMP-002",
    stage="S1",
    jurisdictions=["ALL"],
    plain="All policy-required documents for the jurisdiction and entity type must be uploaded",
    on_fail="FIX",
    disclosure="SPECIFIC",
    required=True,
)
def check_required_documents(ctx: RuleContext) -> CheckResult:
    required_docs: list[str] = list(ctx.policy_params.get("required_documents", []))
    decl = ctx.submission.get("declarations", {})
    if (ctx.submission.get("entity", {}).get("country") or "").upper() == "IN" and decl.get("gst_exempt_declaration"):
        required_docs = [
            "gst_exempt_declaration" if d == "gst_certificate" else d for d in required_docs
        ]

    uploaded_slots = {d.get("slot") for d in ctx.submission.get("documents", []) if d.get("slot")}
    missing = [doc for doc in required_docs if doc not in uploaded_slots]
    if "cancelled_cheque" in missing and "bank_letter" in uploaded_slots:
        missing.remove("cancelled_cheque")

    if missing:
        return CheckResult(
            rule_id="R-CMP-002",
            outcome="FAIL",
            measured={"missing_documents": missing, "required_documents": required_docs},
            evidence=[EvidenceRef(source="form", snippet=f"Missing documents: {', '.join(missing)}")],
            required=True,
            ai_dependent=False,
            reason_plain=f"Required documents missing: {', '.join(missing)}",
        )
    return CheckResult(
        rule_id="R-CMP-002",
        outcome="PASS",
        measured={"required_documents": required_docs, "present": len(required_docs)},
        evidence=[EvidenceRef(source="form", snippet=f"All {len(required_docs)} required documents uploaded")],
        required=True,
        ai_dependent=False,
        reason_plain="All required documents are attached",
    )


@rule(
    id="R-CMP-003",
    stage="S1",
    jurisdictions=["ALL"],
    plain="Conditional documents (high-spend good standing) must be provided when triggered",
    on_fail="FIX",
    disclosure="SPECIFIC",
    required=True,
)
def check_conditional_documents(ctx: RuleContext) -> CheckResult:
    entity = ctx.submission.get("entity", {})
    country = (entity.get("country") or "").upper()
    spend = float(entity.get("estimated_annual_spend_usd") or 0.0)
    threshold = float(ctx.policy_params.get("spend_threshold_good_standing_usd", 100000.0))
    uploaded_slots = {d.get("slot") for d in ctx.submission.get("documents", []) if d.get("slot")}

    missing_cond: list[str] = []
    if country == "US" and spend >= threshold and "us_good_standing" not in uploaded_slots:
        missing_cond.append("us_good_standing")

    if missing_cond:
        return CheckResult(
            rule_id="R-CMP-003",
            outcome="FAIL",
            measured={"missing_conditional": missing_cond, "spend_usd": spend, "threshold": threshold},
            evidence=[EvidenceRef(source="form", snippet=f"Spend ${spend:,.0f} >= ${threshold:,.0f}")],
            required=True,
            ai_dependent=False,
            reason_plain=f"Conditional document required for spend >= ${threshold:,.0f}: {', '.join(missing_cond)}",
        )
    return CheckResult(
        rule_id="R-CMP-003",
        outcome="PASS",
        measured={"spend_usd": spend, "threshold": threshold},
        evidence=[EvidenceRef(source="form", snippet="No unfulfilled conditional document triggers")],
        required=True,
        ai_dependent=False,
        reason_plain="All applicable conditional document requirements satisfied",
    )


@rule(
    id="R-CMP-004",
    stage="S0",
    jurisdictions=["ALL"],
    plain="Uploaded files must be valid PDF/PNG/JPG, unencrypted, <= 10 MB, and <= 12 pages",
    on_fail="FIX",
    disclosure="SPECIFIC",
    required=True,
)
def check_file_hygiene(ctx: RuleContext) -> CheckResult:
    bad_files: list[dict[str, Any]] = ctx.extra.get("bad_files", [])
    if bad_files:
        desc = "; ".join(f"{b['filename']}: {b['reason']}" for b in bad_files)
        return CheckResult(
            rule_id="R-CMP-004",
            outcome="FAIL",
            measured={"bad_files": bad_files},
            evidence=[EvidenceRef(source="intake", snippet=desc)],
            required=True,
            ai_dependent=False,
            reason_plain=f"File hygiene check failed: {desc}",
        )
    return CheckResult(
        rule_id="R-CMP-004",
        outcome="PASS",
        measured={"file_count": len(ctx.extra.get("stored_docs", []))},
        evidence=[EvidenceRef(source="intake", snippet="All files passed magic-byte, size, encryption, and page limits")],
        required=True,
        ai_dependent=False,
        reason_plain="All uploaded files passed format, size, encryption, and page-count limits",
    )
