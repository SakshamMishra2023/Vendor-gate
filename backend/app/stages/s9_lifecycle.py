"""S9 Lifecycle, SLA scheduling, vendor master persistence, and audit-chain wrapup."""

from __future__ import annotations

import time
import uuid
from datetime import timedelta
from typing import Any, ClassVar

from app.core.clock import sim_now
from app.core.settings import get_settings
from app.engine.stage import EmitFn, RunContext
from app.intel.fingerprints import store_case_identifiers
from app.models.contracts import CheckResult, Decision, StageResult
from app.models.orm import CaseORM, VendorORM
from app.rules.registry import RuleContext, rule


@rule(
    id="R-LIF-001",
    stage="S9",
    jurisdictions=["ALL"],
    plain="Unsolicited change to a high-risk field (bank account, routing, contact email) on resubmission",
    on_fail="HOLD",
    disclosure="GENERIC",
    required=True,
)
def _meta_lif_001(ctx: RuleContext) -> CheckResult:
    return CheckResult(rule_id="R-LIF-001", outcome="PASS")


@rule(
    id="R-LIF-002",
    stage="S9",
    jurisdictions=["ALL"],
    plain="Pending case SLA expired after 14 days without vendor resolution",
    on_fail="FIX",
    disclosure="SPECIFIC",
    required=False,
)
def _meta_lif_002(ctx: RuleContext) -> CheckResult:
    return CheckResult(rule_id="R-LIF-002", outcome="PASS")


class S9LifecycleStage:
    name = "S9"
    reads: ClassVar[set[str]] = {"decision", "communication"}
    writes: ClassVar[set[str]] = {"lifecycle"}

    async def run(self, ctx: RunContext, emit: EmitFn) -> StageResult:
        t0 = time.perf_counter()
        settings = get_settings()
        decision: Decision = ctx.state["decision"]
        sub: dict[str, Any] = ctx.state.get("canonical_submission", ctx.state.get("raw_submission", {}))
        now_dt = sim_now(ctx.session)

        case_row = ctx.session.get(CaseORM, ctx.case_id)
        if case_row is not None:
            case_row.current_status = decision.internal_status
            case_row.route = decision.route
            case_row.risk_band = decision.risk_band
            if decision.status == "PENDING":
                case_row.sla_due = now_dt + timedelta(days=14)
            else:
                case_row.sla_due = None

        # Extract identifier map for master/rejection indexing
        entity = sub.get("entity", {})
        bank = sub.get("bank", {})
        people = sub.get("people", {})
        tax_by_scheme = {str(t.get("scheme", "")).upper(): str(t.get("value", "")) for t in sub.get("tax", [])}
        addr_obj = entity.get("registered_address", {}) or {}
        addr_str = f"{addr_obj.get('line1', '')} {addr_obj.get('city', '')} {addr_obj.get('state', '')} {addr_obj.get('postal_code', '')}".strip()
        ap_email = str((people.get("ap_contact") or {}).get("email") or "").strip()
        id_map = {
            "bank_account": str(bank.get("account_number_or_iban") or "") or None,
            "pan": tax_by_scheme.get("PAN"),
            "gstin": tax_by_scheme.get("GSTIN"),
            "ein": tax_by_scheme.get("EIN"),
            "vat_id": tax_by_scheme.get("VAT_ID"),
            "phone": str((people.get("authorized_signatory") or {}).get("phone") or "") or None,
            "signatory": str((people.get("authorized_signatory") or {}).get("name") or "") or None,
            "email_domain": ap_email.split("@")[-1].lower() if "@" in ap_email else None,
            "address": addr_str or None,
        }

        if decision.internal_status == "APPROVED":
            vendor_id = f"VND-{uuid.uuid4().hex[:8].upper()}"
            if case_row is not None and not case_row.vendor_ref:
                case_row.vendor_ref = vendor_id
                ctx.session.add(
                    VendorORM(
                        vendor_id=vendor_id,
                        legal_name=str(entity.get("legal_name", "")),
                        country=str(entity.get("country", "IN")),
                        entity_type=str(entity.get("entity_type", "company")),
                        status="ACTIVE",
                    )
                )
                store_case_identifiers(
                    ctx.session,
                    ref_id=vendor_id,
                    identifiers=id_map,
                    hmac_key=settings.hmac_key,
                )
        elif decision.internal_status == "REJECTED":
            # Index rejected case identifiers for future EC4 graph evasion detection
            store_case_identifiers(
                ctx.session,
                ref_id=ctx.case_id,
                identifiers=id_map,
                hmac_key=settings.hmac_key,
            )

        ctx.session.flush()
        ms = max(1, int((time.perf_counter() - t0) * 1000))
        return StageResult(
            stage=self.name,
            status="passed",
            summary=f"Lifecycle updated: status={decision.internal_status}, route={decision.route}",
            checks_passed=1,
            duration_ms=ms,
        )
