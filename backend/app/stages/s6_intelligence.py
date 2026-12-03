"""S6 External & internal intelligence stage: sanctions, sandbox registries, fingerprints, identity graph."""

from __future__ import annotations

import time
from typing import Any, ClassVar

from app.core.security import mask_identifier
from app.core.settings import get_settings
from app.engine.stage import EmitFn, RunContext
from app.gateway.chaos import get_chaos_state
from app.intel.fingerprints import find_near_match_bank_accounts
from app.intel.graph import find_identity_links
from app.intel.registries import lookup_sandbox_registry
from app.intel.sanctions import load_sanctions_index, screen_sanctions
from app.models.contracts import CheckResult, EvidenceRef, Finding, StageResult
from app.rules.registry import RuleContext, rule
from app.validators.reference import load_free_mail_domains


@rule(
    id="R-INT-001",
    stage="S6",
    jurisdictions=["ALL"],
    plain="Exact sanctions identifier and name match against dated watchlist snapshots",
    on_fail="BLOCK",
    disclosure="SILENT",
    required=True,
)
def _meta_int_001(ctx: RuleContext) -> CheckResult:
    return CheckResult(rule_id="R-INT-001", outcome="PASS")


@rule(
    id="R-INT-002",
    stage="S6",
    jurisdictions=["ALL"],
    plain="Fuzzy watchlist name hit requiring human compliance review",
    on_fail="HOLD",
    disclosure="GENERIC",
    required=True,
)
def _meta_int_002(ctx: RuleContext) -> CheckResult:
    return CheckResult(rule_id="R-INT-002", outcome="PASS")


@rule(
    id="R-INT-003",
    stage="S6",
    jurisdictions=["ALL"],
    plain="Identity graph link to a case previously rejected for forged documents or sanctions",
    on_fail="BLOCK",
    disclosure="SILENT",
    required=True,
)
def _meta_int_003(ctx: RuleContext) -> CheckResult:
    return CheckResult(rule_id="R-INT-003", outcome="PASS")


@rule(
    id="R-INT-004",
    stage="S6",
    jurisdictions=["ALL"],
    plain="Identity graph link to a case previously rejected for non-fraud reasons (e.g. incomplete paperwork)",
    on_fail="HOLD",
    disclosure="GENERIC",
    required=True,
)
def _meta_int_004(ctx: RuleContext) -> CheckResult:
    return CheckResult(rule_id="R-INT-004", outcome="PASS")


@rule(
    id="R-INT-005",
    stage="S6",
    jurisdictions=["ALL"],
    plain="Privacy-preserving bank account near-match (within 1 edit) against another vendor",
    on_fail="HOLD",
    disclosure="GENERIC",
    required=True,
)
def _meta_int_005(ctx: RuleContext) -> CheckResult:
    return CheckResult(rule_id="R-INT-005", outcome="PASS")


@rule(
    id="R-INT-006",
    stage="S6",
    jurisdictions=["ALL"],
    plain="Exact identifier duplicate of an already active vendor",
    on_fail="HOLD",
    disclosure="GENERIC",
    required=True,
)
def _meta_int_006(ctx: RuleContext) -> CheckResult:
    return CheckResult(rule_id="R-INT-006", outcome="PASS")


@rule(
    id="R-INT-007",
    stage="S6",
    jurisdictions=["ALL"],
    plain="External registry enrichment (sandbox/cached; never blocks approval)",
    on_fail="WARN",
    disclosure="SILENT",
    required=False,
)
def _meta_int_007(ctx: RuleContext) -> CheckResult:
    return CheckResult(rule_id="R-INT-007", outcome="PASS")


@rule(
    id="R-INT-008",
    stage="S6",
    jurisdictions=["ALL"],
    plain="AP contact email domain differs from declared website or changed on resubmission",
    on_fail="WARN",
    disclosure="SILENT",
    required=False,
)
def _meta_int_008(ctx: RuleContext) -> CheckResult:
    return CheckResult(rule_id="R-INT-008", outcome="PASS")


@rule(
    id="R-INT-009",
    stage="S6",
    jurisdictions=["ALL"],
    plain="AP contact uses a free webmail provider instead of a corporate domain",
    on_fail="WARN",
    disclosure="SILENT",
    required=False,
)
def _meta_int_009(ctx: RuleContext) -> CheckResult:
    return CheckResult(rule_id="R-INT-009", outcome="PASS")


@rule(
    id="R-INT-010",
    stage="S6",
    jurisdictions=["ALL"],
    plain="Required sanctions screening index must be loaded and available",
    on_fail="HOLD",
    disclosure="GENERIC",
    required=True,
)
def _meta_int_010(ctx: RuleContext) -> CheckResult:
    return CheckResult(rule_id="R-INT-010", outcome="PASS")


class S6IntelligenceStage:
    name = "S6"
    reads: ClassVar[set[str]] = {"canonical_submission", "policy"}
    writes: ClassVar[set[str]] = {"sanctions", "graph", "registries"}

    async def run(self, ctx: RunContext, emit: EmitFn) -> StageResult:
        t0 = time.perf_counter()
        settings = get_settings()
        chaos = get_chaos_state(ctx.session)
        sub: dict[str, Any] = ctx.state.get("canonical_submission", ctx.state.get("raw_submission", {}))
        policy = ctx.state.get("policy")
        block_reasons = set(
            policy.parameters.graph_block_reasons if policy else ["FORGED_DOCUMENTS", "SANCTIONS"]
        )

        entity = sub.get("entity", {})
        bank = sub.get("bank", {})
        people = sub.get("people", {})
        legal_name = str(entity.get("legal_name", "")).strip()
        trade_name = str(entity.get("trade_name") or "").strip()
        country = str(entity.get("country", "IN")).upper()
        sig_name = str((people.get("authorized_signatory") or {}).get("name") or "").strip()
        sig_phone = str((people.get("authorized_signatory") or {}).get("phone") or "").strip()
        owners = [str(o) for o in people.get("beneficial_owners", []) if o]
        ap_email = str((people.get("ap_contact") or {}).get("email") or "").strip()
        website = str(entity.get("website") or "").strip()
        tax_list = sub.get("tax", [])
        tax_vals = [str(t.get("value", "")) for t in tax_list if t.get("value")]

        passed = 0
        failed = 0

        # 1. Sanctions screening (R-INT-010, R-INT-001, R-INT-002)
        if chaos.sanctions_unavailable:
            chk10 = CheckResult(
                rule_id="R-INT-010",
                outcome="FAIL",
                evidence=[EvidenceRef(source="sanctions", snippet="Sanctions index unavailable")],
                required=True,
                reason_plain="Required sanctions screening index is unavailable",
            )
            ctx.checks.append(chk10)
            await emit("check.result", chk10.model_dump(), None)
            failed += 1
            f10 = Finding(
                code="R-INT-010",
                klass="HOLD",
                disclosure="GENERIC",
                evidence=chk10.evidence,
                reason_plain=chk10.reason_plain,
            )
            ctx.findings.append(f10)
            await emit("finding.raised", f10.model_dump(), None)
        else:
            idx = load_sanctions_index()
            names_to_screen = [n for n in [legal_name, trade_name, sig_name, *owners] if n]
            hits = screen_sanctions(names=names_to_screen, identifiers=tax_vals, index=idx)
            if not hits:
                passed += 1
                chk_sanc = CheckResult(
                    rule_id="R-INT-001",
                    outcome="PASS",
                    measured={"entries_screened": len(idx.entries), "snapshots": idx.snapshot_dates},
                    evidence=[EvidenceRef(source="sanctions", snippet=f"0 hits across {len(idx.entries)} watchlist entries")],
                    required=True,
                    reason_plain="No sanctions or watchlist hits against dated snapshots",
                )
                ctx.checks.append(chk_sanc)
                await emit("check.result", chk_sanc.model_dump(), None)
            else:
                top = hits[0]
                if top.match_type == "EXACT":
                    failed += 1
                    chk_sanc = CheckResult(
                        rule_id="R-INT-001",
                        outcome="FAIL",
                        measured={"entry_id": top.entry.entry_id, "source": top.entry.source},
                        evidence=[EvidenceRef(source="sanctions", snippet=f"Exact hit {top.entry.entry_id} ({top.matched_on})")],
                        required=True,
                        reason_plain=f"Exact sanctions match against {top.entry.source} ({top.entry.entry_id})",
                    )
                    ctx.checks.append(chk_sanc)
                    await emit("check.result", chk_sanc.model_dump(), None)
                    f_sanc = Finding(
                        code="R-INT-001",
                        klass="BLOCK",
                        disclosure="SILENT",
                        evidence=chk_sanc.evidence,
                        reason_plain=chk_sanc.reason_plain,
                    )
                    ctx.findings.append(f_sanc)
                    await emit("finding.raised", f_sanc.model_dump(), None)
                else:
                    failed += 1
                    chk_sanc = CheckResult(
                        rule_id="R-INT-002",
                        outcome="FAIL",
                        measured={"entry_id": top.entry.entry_id, "score": top.score},
                        evidence=[EvidenceRef(source="sanctions", snippet=f"Fuzzy hit {top.entry.entry_id} (score={top.score})")],
                        required=True,
                        reason_plain=f"Fuzzy sanctions match ({top.score:.2f}) requiring human review",
                    )
                    ctx.checks.append(chk_sanc)
                    await emit("check.result", chk_sanc.model_dump(), None)
                    f_sanc = Finding(
                        code="R-INT-002",
                        klass="HOLD",
                        disclosure="GENERIC",
                        evidence=chk_sanc.evidence,
                        reason_plain=chk_sanc.reason_plain,
                    )
                    ctx.findings.append(f_sanc)
                    await emit("finding.raised", f_sanc.model_dump(), None)

        # 2. Registry enrichment (R-INT-007: NEVER required, UNKNOWN never blocks)
        reg_results = lookup_sandbox_registry(
            country=country,
            legal_name=legal_name,
            tax_ids=tax_list,
            registries_off=chaos.registries_off,
        )
        for reg in reg_results:
            await emit(
                "registry.sandbox" if reg.source == "sandbox" else "check.result",
                {"registry": reg.registry, "outcome": reg.outcome, "source": reg.source, "detail": reg.detail},
                None,
            )
            chk_reg = CheckResult(
                rule_id="R-INT-007",
                outcome=reg.outcome,
                measured={"registry": reg.registry, "source": reg.source},
                evidence=[EvidenceRef(source=f"registry:{reg.source}", snippet=reg.detail)],
                required=False,
                reason_plain=reg.detail,
            )
            ctx.checks.append(chk_reg)

        # 3. Identity graph & vendor master dedupe (R-INT-003, R-INT-004, R-INT-006)
        tax_by_scheme = {str(t.get("scheme", "")).upper(): str(t.get("value", "")) for t in tax_list}
        addr_obj = entity.get("registered_address", {}) or {}
        addr_str = f"{addr_obj.get('line1', '')} {addr_obj.get('city', '')} {addr_obj.get('state', '')} {addr_obj.get('postal_code', '')}".strip()
        email_domain = ap_email.split("@")[-1].lower() if "@" in ap_email else ""
        acct_raw = str(bank.get("account_number_or_iban") or "")

        id_map: dict[str, str | None] = {
            "bank_account": acct_raw or None,
            "pan": tax_by_scheme.get("PAN"),
            "gstin": tax_by_scheme.get("GSTIN"),
            "ein": tax_by_scheme.get("EIN"),
            "vat_id": tax_by_scheme.get("VAT_ID"),
            "phone": sig_phone or str((people.get("ap_contact") or {}).get("phone") or "") or None,
            "signatory": sig_name or None,
            "email_domain": email_domain or None,
            "address": addr_str or None,
        }
        links, graph_payload = find_identity_links(
            ctx.session,
            case_id=ctx.case_id,
            identifiers=id_map,
            hmac_key=settings.hmac_key,
        )
        ctx.state["graph_payload"] = graph_payload

        rej_links = [lk for lk in links if lk.target_status == "REJECTED" and lk.strong_or_medium_count >= 2]
        act_links = [lk for lk in links if lk.target_status == "ACTIVE" and lk.total_weight >= 1.4]

        if rej_links:
            for lk in rej_links:
                await emit(
                    "graph.linked",
                    {
                        "target_ref": lk.target_ref,
                        "status": lk.target_status,
                        "reason": lk.rejection_reason,
                        "matched_kinds": lk.matched_kinds,
                    },
                    None,
                )
            top_lk = rej_links[0]
            is_block = (top_lk.rejection_reason or "").upper() in block_reasons
            r_id = "R-INT-003" if is_block else "R-INT-004"
            failed += 1
            chk_g = CheckResult(
                rule_id=r_id,
                outcome="FAIL",
                measured={
                    "target_ref": top_lk.target_ref,
                    "rejection_reason": top_lk.rejection_reason,
                    "matched_kinds": top_lk.matched_kinds,
                },
                evidence=[
                    EvidenceRef(
                        source="graph",
                        snippet=f"Linked to rejected {top_lk.target_ref} (reason={top_lk.rejection_reason}) via {', '.join(top_lk.matched_kinds)}",
                    )
                ],
                required=True,
                reason_plain=(
                    f"Exact identifiers link this submission to previously rejected case {top_lk.target_ref} "
                    f"(earlier reason: {top_lk.rejection_reason})"
                ),
            )
            ctx.checks.append(chk_g)
            await emit("check.result", chk_g.model_dump(), None)
            fg = Finding(
                code=r_id,
                klass="BLOCK" if is_block else "HOLD",
                disclosure="SILENT" if is_block else "GENERIC",
                evidence=chk_g.evidence,
                reason_plain=chk_g.reason_plain,
                params_used={"earlier_reason": top_lk.rejection_reason},
            )
            ctx.findings.append(fg)
            await emit("finding.raised", fg.model_dump(), None)
        elif act_links:
            top_act = act_links[0]
            failed += 1
            chk_dup = CheckResult(
                rule_id="R-INT-006",
                outcome="FAIL",
                measured={"target_ref": top_act.target_ref, "matched_kinds": top_act.matched_kinds},
                evidence=[EvidenceRef(source="graph", snippet=f"Matches active vendor {top_act.target_ref}")],
                required=True,
                reason_plain=f"Strong identifier match against existing active vendor {top_act.target_ref}",
            )
            ctx.checks.append(chk_dup)
            await emit("check.result", chk_dup.model_dump(), None)
            fd = Finding(
                code="R-INT-006",
                klass="HOLD",
                disclosure="GENERIC",
                evidence=chk_dup.evidence,
                reason_plain=chk_dup.reason_plain,
            )
            ctx.findings.append(fd)
            await emit("finding.raised", fd.model_dump(), None)
        else:
            passed += 1
            chk_iso = CheckResult(
                rule_id="R-INT-003",
                outcome="PASS",
                evidence=[EvidenceRef(source="graph", snippet="Isolated node; no links to rejected or duplicate vendors")],
                required=True,
                reason_plain="No identity graph links to rejected or duplicate vendors",
            )
            ctx.checks.append(chk_iso)
            await emit("check.result", chk_iso.model_dump(), None)

        # 4. Privacy-preserving symmetric-delete bank near-match (R-INT-005)
        exclude_refs = {ctx.case_id} | {lk.target_ref for lk in links}
        near_hits = (
            find_near_match_bank_accounts(
                ctx.session,
                raw_account=acct_raw,
                hmac_key=settings.hmac_key,
                exclude_refs=exclude_refs,
            )
            if acct_raw
            else []
        )
        if near_hits:
            failed += 1
            hit_ref = near_hits[0]["vendor_or_case_ref"]
            chk_nm = CheckResult(
                rule_id="R-INT-005",
                outcome="FAIL",
                measured={"near_ref": hit_ref, "last4": mask_identifier(acct_raw)},
                evidence=[EvidenceRef(source="fingerprints", snippet=f"Bank account within 1 edit of {hit_ref}")],
                required=True,
                reason_plain=f"Bank account is within one digit/transposition of existing vendor {hit_ref}",
            )
            ctx.checks.append(chk_nm)
            await emit("check.result", chk_nm.model_dump(), None)
            fnm = Finding(
                code="R-INT-005",
                klass="HOLD",
                disclosure="GENERIC",
                evidence=chk_nm.evidence,
                reason_plain=chk_nm.reason_plain,
            )
            ctx.findings.append(fnm)
            await emit("finding.raised", fnm.model_dump(), None)

        # 5. Soft email enrichment (R-INT-008, R-INT-009)
        if email_domain:
            free_domains = load_free_mail_domains()
            if email_domain in free_domains:
                w_free = CheckResult(
                    rule_id="R-INT-009",
                    outcome="FAIL",
                    evidence=[EvidenceRef(source="form", snippet=f"Free-mail domain: {email_domain}")],
                    required=False,
                    reason_plain=f"AP contact uses free-mail domain '{email_domain}'",
                )
                ctx.checks.append(w_free)
                ctx.findings.append(
                    Finding(
                        code="R-INT-009",
                        klass="WARN",
                        disclosure="SILENT",
                        evidence=w_free.evidence,
                        reason_plain=w_free.reason_plain,
                    )
                )
            elif website:
                web_host = website.lower().replace("https://", "").replace("http://", "").split("/")[0].lstrip("www.")
                if web_host and email_domain != web_host and not email_domain.endswith(f".{web_host}"):
                    w_dom = CheckResult(
                        rule_id="R-INT-008",
                        outcome="FAIL",
                        evidence=[EvidenceRef(source="form", snippet=f"Email domain {email_domain} != website {web_host}")],
                        required=False,
                        reason_plain=f"Contact email domain '{email_domain}' differs from website '{web_host}'",
                    )
                    ctx.checks.append(w_dom)
                    ctx.findings.append(
                        Finding(
                            code="R-INT-008",
                            klass="WARN",
                            disclosure="SILENT",
                            evidence=w_dom.evidence,
                            reason_plain=w_dom.reason_plain,
                        )
                    )

        ms = max(1, int((time.perf_counter() - t0) * 1000))
        return StageResult(
            stage=self.name,
            status="warning" if failed else "passed",
            summary=f"Intelligence checks complete: {passed} passed, {failed} flagged",
            checks_passed=passed,
            checks_failed=failed,
            duration_ms=ms,
            artifacts={"graph_payload": graph_payload},
        )
