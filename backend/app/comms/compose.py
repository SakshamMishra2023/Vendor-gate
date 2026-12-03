"""Least-privilege W1 vendor email composer with deterministic template fallback."""

from __future__ import annotations

from pydantic import BaseModel

from app.comms.linter import lint_vendor_email
from app.gateway.router import GatewayUnavailableError, LLMGateway
from app.gateway.slots import Slot
from app.models.contracts import CommunicationPlan, Email, LintReport, LLMInputs, LLMMode


class W1EmailDraft(BaseModel):
    subject: str
    body: str


def render_template_email(plan: CommunicationPlan) -> Email:
    vendor = plan.vendor_display_name
    internal_lines = [
        f"Case: {plan.case_id} | External Status: {plan.status} | Route: {plan.route}",
        "Internal Findings Breakdown:",
    ]
    for it in plan.items:
        internal_lines.append(f"- [{it.disclosure}] {it.internal_note}")

    if plan.status == "APPROVED":
        subject = f"Vendor Onboarding Approved - {plan.case_id}"
        vendor_body = (
            f"Hello {vendor} team,\n\n"
            f"Your vendor onboarding submission ({plan.case_id}) has been approved. "
            "Our Accounts Payable team will now finalize your vendor profile for upcoming transactions.\n\n"
            "If you have any questions, please reply to our procurement support desk.\n\n"
            "Regards,\nVendor Onboarding Team"
        )
        tpl = "approval_v2"
    elif plan.status == "REJECTED":
        subject = f"Vendor Onboarding Update - {plan.case_id}"
        vendor_body = (
            f"Hello {vendor} team,\n\n"
            f"Thank you for your submission ({plan.case_id}). "
            "We are unable to proceed with onboarding at this time.\n\n"
            "Regards,\nVendor Onboarding Team"
        )
        tpl = "closure_neutral_v1"
    else:
        subject = f"Action Required: Vendor Onboarding ({plan.case_id})"
        disclosable_lines = [
            f"- {it.vendor_instruction}"
            for it in plan.items
            if it.disclosure in {"SPECIFIC", "GENERIC"} and it.vendor_instruction
        ]
        bullet_block = "\n".join(disclosable_lines) if disclosable_lines else (
            "- We are completing an additional verification on your submission."
        )
        reply_line = (
            f"\nPlease submit any requested updates via your secure reply link:\n{plan.magic_link_url}\n"
            if plan.magic_link_url
            else "\nPlease contact our procurement team if you need assistance.\n"
        )
        vendor_body = (
            f"Hello {vendor} team,\n\n"
            f"Regarding your vendor onboarding submission ({plan.case_id}):\n"
            f"{bullet_block}\n"
            f"{reply_line}\n"
            "Regards,\nVendor Onboarding Team"
        )
        tpl = "pending_request_v1"

    return Email(
        subject=subject,
        vendor_body=vendor_body,
        internal_body="\n".join(internal_lines),
        template_used=tpl,
        mode="TEMPLATE",
        provider="template",
        model="deterministic",
        latency_ms=0,
    )


async def compose_and_lint(
    *,
    plan: CommunicationPlan,
    gateway: LLMGateway | None,
    mode: LLMMode,
    raw_sensitive_values: list[str] | None = None,
) -> tuple[Email, LintReport]:
    template_email = render_template_email(plan)

    # Neutral rejections and template-only safety never need an LLM call
    if plan.status == "REJECTED" or gateway is None:
        return template_email, lint_vendor_email(template_email, plan, raw_sensitive_values=raw_sensitive_values)

    # Least-privilege prompting: W1 receives ONLY SPECIFIC & GENERIC vendor instructions, NEVER SILENT or internal notes!
    safe_bullets = [
        it.vendor_instruction
        for it in plan.items
        if it.disclosure in {"SPECIFIC", "GENERIC"} and it.vendor_instruction
    ]
    user_prompt = (
        f"Vendor Display Name: {plan.vendor_display_name}\n"
        f"Case Reference: {plan.case_id}\n"
        f"Outcome Category: {plan.status}\n"
        f"Approved Items to Communicate:\n"
        + ("\n".join(f"- {b}" for b in safe_bullets) if safe_bullets else "- Onboarding approved.")
        + (f"\nMagic Reply Link: {plan.magic_link_url}" if plan.magic_link_url else "")
        + "\nWrite a concise, polite email under 180 words including all approved items and the reply link if given."
    )

    try:
        res = await gateway.call(
            Slot.W1,
            W1EmailDraft,
            LLMInputs(
                prompt_version="s8-compose-v1",
                system_prompt=(
                    "You write concise, polite vendor onboarding emails. "
                    "Never speculate or use words like fraud, sanction, blacklist, watchlist, suspicious, flagged, or risk score. "
                    "Only include the approved items provided."
                ),
                user_prompt=user_prompt,
                temperature=0.0,
            ),
            mode=mode,
        )
        draft = W1EmailDraft.model_validate(res.data)
        candidate = Email(
            subject=draft.subject,
            vendor_body=draft.body,
            internal_body=template_email.internal_body,
            template_used="w1_composed",
            mode=res.mode,
            provider=res.provider,
            model=res.model,
            latency_ms=res.latency_ms,
        )
        lint = lint_vendor_email(candidate, plan, raw_sensitive_values=raw_sensitive_values)
        if lint.passed:
            return candidate, lint
    except GatewayUnavailableError:
        pass

    return template_email, lint_vendor_email(template_email, plan, raw_sensitive_values=raw_sensitive_values)
