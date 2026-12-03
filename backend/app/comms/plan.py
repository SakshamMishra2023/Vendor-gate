"""Deterministic CommunicationPlan assigning SPECIFIC / GENERIC / SILENT before any LLM writes."""

from __future__ import annotations

from typing import Any

from app.core.security import create_magic_token, mask_identifier
from app.core.settings import get_settings
from app.decision.policy import PolicyPack
from app.models.contracts import (
    CommunicationItem,
    CommunicationPlan,
    Decision,
    DisclosureClass,
    Finding,
)

GENERIC_SAFE_PHRASES: dict[str, str] = {
    "R-REC-005": "We need to complete an additional verification and may contact you using the details first provided.",
    "R-DOC-003": "We need to complete an additional document verification before finalizing onboarding.",
    "R-INT-002": "Your application is undergoing standard compliance verification.",
    "R-INT-004": "Your application requires an additional administrative review.",
    "R-INT-005": "We need to confirm your banking details through our standard verification process.",
    "R-INT-006": "Your application requires an additional account verification review.",
    "R-INT-010": "Your application is undergoing standard compliance verification.",
    "R-LIF-001": (
        "Because banking details were updated during onboarding, we need to complete an additional verification. "
        "Our team will contact you using the details first provided."
    ),
}


def build_communication_plan(
    *,
    case_id: str,
    submission_id: str,
    submission: dict[str, Any],
    decision: Decision,
    findings: list[Finding],
    policy: PolicyPack | None = None,
) -> CommunicationPlan:
    settings = get_settings()
    entity = submission.get("entity", {})
    vendor_name = str(entity.get("legal_name", "Vendor")).strip()

    masked_values: dict[str, str] = {}
    acct = str(submission.get("bank", {}).get("account_number_or_iban") or "")
    if acct:
        masked_values["account"] = mask_identifier(acct)
    for t in submission.get("tax", []):
        val = str(t.get("value", ""))
        if val:
            masked_values[str(t.get("scheme", "tax"))] = mask_identifier(val)

    magic_url: str | None = None
    if decision.status == "PENDING":
        token = create_magic_token(case_id, submission_id, settings.token_secret)
        magic_url = f"{settings.public_base_url.rstrip('/')}/vendor/reply?token={token}"

    items: list[CommunicationItem] = []

    if decision.status == "REJECTED":
        # Strict neutral closure with zero reasons disclosed
        for f in findings:
            items.append(
                CommunicationItem(
                    finding_code=f.code,
                    disclosure="SILENT",
                    vendor_instruction=None,
                    internal_note=f"[{f.klass}] {f.code}: {f.reason_plain}",
                )
            )
        return CommunicationPlan(
            case_id=case_id,
            vendor_display_name=vendor_name,
            status=decision.status,
            route=decision.route,
            items=items,
            masked_values=masked_values,
            magic_link_url=None,
        )

    overrides = policy.disclosure_overrides if policy else {}
    seen_generic: set[str] = set()
    seen_specific: set[str] = set()

    for f in findings:
        if f.klass in {"INFO", "WARN"}:
            items.append(
                CommunicationItem(
                    finding_code=f.code,
                    disclosure="SILENT",
                    vendor_instruction=None,
                    internal_note=f"[{f.klass}] {f.code}: {f.reason_plain}",
                )
            )
            continue

        disc: DisclosureClass = overrides.get(f.code, f.disclosure)
        if disc == "SILENT":
            items.append(
                CommunicationItem(
                    finding_code=f.code,
                    disclosure="SILENT",
                    vendor_instruction=None,
                    internal_note=f"[{f.klass}] {f.code}: {f.reason_plain}",
                )
            )
        elif disc == "GENERIC":
            phrase = GENERIC_SAFE_PHRASES.get(
                f.code,
                "We need to complete an additional verification and may contact you through the details first provided.",
            )
            vendor_msg = phrase if phrase not in seen_generic else None
            seen_generic.add(phrase)
            items.append(
                CommunicationItem(
                    finding_code=f.code,
                    disclosure="GENERIC",
                    vendor_instruction=vendor_msg,
                    internal_note=f"[{f.klass}] {f.code}: {f.reason_plain}",
                )
            )
        else:
            instr = f.remediation or f.reason_plain
            vendor_msg = instr if instr not in seen_specific else None
            seen_specific.add(instr)
            items.append(
                CommunicationItem(
                    finding_code=f.code,
                    disclosure="SPECIFIC",
                    vendor_instruction=vendor_msg,
                    internal_note=f"[{f.klass}] {f.code}: {f.reason_plain}",
                )
            )

    return CommunicationPlan(
        case_id=case_id,
        vendor_display_name=vendor_name,
        status=decision.status,
        route=decision.route,
        items=items,
        masked_values=masked_values,
        magic_link_url=magic_url,
        callback_note=(
            "Our team may reach out using your initially submitted contact details."
            if decision.route == "human"
            else None
        ),
    )
