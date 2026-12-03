"""S5 Reconciliation stage: cross-field, cross-document, and entity-type-aware checks."""

from __future__ import annotations

import time
from typing import Any, ClassVar

from app.engine.stage import EmitFn, RunContext
from app.extraction.schemas.documents import ExtractedFieldRecord
from app.gateway.router import LLMGateway
from app.models.contracts import CheckResult, EvidenceRef, Finding, StageResult
from app.reconcile.addresses import reconcile_address
from app.reconcile.bank import reconcile_bank_cross_source
from app.reconcile.cross_border import reconcile_cross_border
from app.reconcile.declared import (
    check_declared_third_party_payee,
    check_entity_type_vs_legal_suffix,
)
from app.reconcile.names import judge_borderline_names, score_company_names
from app.rules.registry import RuleContext, rule


def _register_s5_metadata() -> None:
    # Register S5 rule metadata once via @rule decorators below
    pass


@rule(
    id="R-REC-001",
    stage="S5",
    jurisdictions=["ALL"],
    plain="Legal name must match consistently across the submission form and extracted documents",
    on_fail="HOLD",
    disclosure="GENERIC",
    required=True,
    ai_dependent=True,
)
def _meta_rec_001(ctx: RuleContext) -> CheckResult:
    return CheckResult(rule_id="R-REC-001", outcome="PASS")


@rule(
    id="R-REC-002",
    stage="S5",
    jurisdictions=["ALL"],
    plain="Bank account holder name must match legal name (or corroborated trade name for sole proprietors)",
    on_fail="FIX",
    disclosure="SPECIFIC",
    required=True,
)
def _meta_rec_002(ctx: RuleContext) -> CheckResult:
    return CheckResult(rule_id="R-REC-002", outcome="PASS")


@rule(
    id="R-REC-003",
    stage="S5",
    jurisdictions=["ALL"],
    plain="Registered address components (postal code / PIN prefix and state) must be consistent",
    on_fail="WARN",
    disclosure="SPECIFIC",
    required=False,
)
def _meta_rec_003(ctx: RuleContext) -> CheckResult:
    return CheckResult(rule_id="R-REC-003", outcome="PASS")


@rule(
    id="R-REC-004",
    stage="S5",
    jurisdictions=["ALL"],
    plain="Bank country should match incorporation country for domestic onboarding",
    on_fail="WARN",
    disclosure="GENERIC",
    required=False,
)
def _meta_rec_004(ctx: RuleContext) -> CheckResult:
    return CheckResult(rule_id="R-REC-004", outcome="PASS")


@rule(
    id="R-REC-005",
    stage="S5",
    jurisdictions=["ALL"],
    plain="Declared third-party payee status must match observed bank beneficiary",
    on_fail="HOLD",
    disclosure="GENERIC",
    required=True,
)
def _meta_rec_005(ctx: RuleContext) -> CheckResult:
    return CheckResult(rule_id="R-REC-005", outcome="PASS")


@rule(
    id="R-REC-006",
    stage="S5",
    jurisdictions=["ALL"],
    plain="Bank account number and IFSC/routing/BIC must match across form, cheque, and bank letter",
    on_fail="FIX",
    disclosure="SPECIFIC",
    required=True,
)
def _meta_rec_006(ctx: RuleContext) -> CheckResult:
    return CheckResult(rule_id="R-REC-006", outcome="PASS")


@rule(
    id="R-REC-007",
    stage="S5",
    jurisdictions=["ALL"],
    plain="Declared entity type must match legal-form suffix (Pvt Ltd, LLP, GmbH, Inc, LLC)",
    on_fail="FIX",
    disclosure="SPECIFIC",
    required=True,
)
def _meta_rec_007(ctx: RuleContext) -> CheckResult:
    return CheckResult(rule_id="R-REC-007", outcome="PASS")


@rule(
    id="R-US-006",
    stage="S5",
    jurisdictions=["US"],
    plain="Corporate trade name (DBA) on bank account must be corroborated by W-9 line 2 or assumed-name certificate",
    on_fail="FIX",
    disclosure="SPECIFIC",
    required=True,
)
def _meta_us_006(ctx: RuleContext) -> CheckResult:
    return CheckResult(rule_id="R-US-006", outcome="PASS")


class S5ReconcileStage:
    name = "S5"
    reads: ClassVar[set[str]] = {"canonical_submission", "extractions", "policy"}
    writes: ClassVar[set[str]] = {"reconcile_checks"}

    async def run(self, ctx: RunContext, emit: EmitFn) -> StageResult:
        t0 = time.perf_counter()
        sub: dict[str, Any] = ctx.state.get("canonical_submission", ctx.state.get("raw_submission", {}))
        extractions: list[ExtractedFieldRecord] = ctx.state.get("extractions", [])
        policy = ctx.state.get("policy")
        nm_params = policy.parameters.name_match if policy else None
        exact_min = nm_params.exact_min if nm_params else 0.93
        band_low, band_high = nm_params.judge_band if nm_params else (0.82, 0.93)

        entity = sub.get("entity", {})
        bank = sub.get("bank", {})
        legal_name = str(entity.get("legal_name", "")).strip()
        trade_name = str(entity.get("trade_name") or "").strip()
        entity_type = str(entity.get("entity_type", "company")).lower().strip()
        form_holder = str(bank.get("account_holder_name", "")).strip()

        gateway = ctx.gateway or LLMGateway(session=ctx.session)

        # 1. R-REC-001: Legal name consistency across form vs documents
        doc_legal_names = [
            (r.slot, r.value)
            for r in extractions
            if r.field == "legal_name" and r.value
        ]
        rec1_outcome = "PASS"
        rec1_score = 1.0
        rec1_rule = "exact"
        rec1_ai = False
        rec1_ev = [EvidenceRef(source="form", snippet=f"Legal name: {legal_name}")]

        for dslot, dname in doc_legal_names:
            comp = score_company_names(legal_name, dname, use_embedder=False)
            rec1_score = min(rec1_score, comp.score)
            rec1_ev.append(EvidenceRef(source=f"doc:{dslot}", snippet=f"{dname} (sim={comp.score})"))
            if comp.score >= exact_min:
                continue
            if band_low <= comp.score < band_high:
                rec1_ai = True
                judgment, prov = await judge_borderline_names(gateway, legal_name, dname, mode=ctx.mode)
                if judgment is None:
                    rec1_outcome = "UNKNOWN"
                    rec1_rule = prov
                    break
                if not judgment.same_entity:
                    rec1_outcome = "FAIL"
                    rec1_rule = f"{prov}:{judgment.rule_cited}"
                    break
                rec1_rule = f"{prov}:{judgment.rule_cited}"
            else:
                rec1_outcome = "FAIL"
                rec1_rule = "below_threshold"
                break

        chk1 = CheckResult(
            rule_id="R-REC-001",
            outcome=rec1_outcome,  # type: ignore[arg-type]
            measured={"name_score": rec1_score, "exact_min": exact_min, "band": [band_low, band_high]},
            evidence=rec1_ev,
            required=True,
            ai_dependent=rec1_ai,
            reason_plain=(
                "Legal name matches across form and documents"
                if rec1_outcome == "PASS"
                else (
                    "Borderline legal name match could not be resolved (T1 unavailable)"
                    if rec1_outcome == "UNKNOWN"
                    else f"Legal name mismatch across form and documents (score={rec1_score:.2f}, {rec1_rule})"
                )
            ),
        )
        ctx.checks.append(chk1)
        await emit("check.result", chk1.model_dump(), None)
        if rec1_outcome == "FAIL":
            f1 = Finding(
                code="R-REC-001",
                klass="HOLD" if rec1_score < band_low else "FIX",
                disclosure="GENERIC" if rec1_score < band_low else "SPECIFIC",
                evidence=chk1.evidence,
                remediation=None if rec1_score < band_low else "Please confirm your registered legal name across documents",
                reason_plain=chk1.reason_plain,
                params_used={"name_score": rec1_score, "exact_min": exact_min},
            )
            ctx.findings.append(f1)
            await emit("finding.raised", f1.model_dump(), None)

        # 2. Cross-border (R-REC-004) evaluated early so EC1 corroboration is visible
        chk4 = reconcile_cross_border(sub)
        ctx.checks.append(chk4)
        await emit("check.result", chk4.model_dump(), None)
        cross_border_anomaly = chk4.outcome == "FAIL"

        # 3. Entity-type-aware Bank Beneficiary vs Legal/DBA Name (R-REC-002 & EC2 / R-US-006)
        observed_holders = [r.value for r in extractions if r.field == "account_holder_name" and r.value]
        effective_holder = observed_holders[0] if observed_holders else form_holder

        w9_line2 = next(
            (r.value for r in extractions if r.field == "w9_line2_business_name" and r.value),
            None,
        )
        has_assumed_name_doc = any(d.get("slot") == "us_assumed_name_certificate" for d in sub.get("documents", []))
        comp_legal = score_company_names(legal_name, effective_holder)
        beneficiary_matches_legal = comp_legal.score >= exact_min

        # Check DBA / trade name path
        beneficiary_matches_dba = False
        dba_corroborated = False
        if not beneficiary_matches_legal:
            dba_target = w9_line2 or trade_name
            if dba_target:
                comp_dba = score_company_names(dba_target, effective_holder)
                if comp_dba.score >= exact_min:
                    beneficiary_matches_dba = True
                    # Corroborated if authoritative doc (W-9 line 2 or assumed-name cert) supports it
                    if w9_line2 and score_company_names(w9_line2, effective_holder).score >= exact_min:
                        dba_corroborated = True
                    elif has_assumed_name_doc:
                        dba_corroborated = True

        beneficiary_ok = beneficiary_matches_legal or (beneficiary_matches_dba and dba_corroborated)
        _ = beneficiary_ok

        # Declared third-party payee (R-REC-005): not contradicted when holder is vendor's own legal or declared DBA
        chk5 = check_declared_third_party_payee(sub, beneficiary_matches_legal or beneficiary_matches_dba)
        ctx.checks.append(chk5)
        await emit("check.result", chk5.model_dump(), None)
        declared_contradicted = chk5.outcome == "FAIL"

        # EC2 Pair A vs Pair B vs EC1
        if beneficiary_matches_legal:
            chk2 = CheckResult(
                rule_id="R-REC-002",
                outcome="PASS",
                measured={"name_score": comp_legal.score, "mode": "legal_name"},
                evidence=[EvidenceRef(source="reconcile:bank", snippet=f"Beneficiary '{effective_holder}' matches legal name")],
                required=True,
                reason_plain="Bank account holder matches registered legal name",
            )
            ctx.checks.append(chk2)
            await emit("check.result", chk2.model_dump(), None)
        elif beneficiary_matches_dba and dba_corroborated and entity_type in {"sole_proprietor", "individual"}:
            # EC2 Pair A: APPROVED with WARN note
            chk2 = CheckResult(
                rule_id="R-REC-002",
                outcome="PASS",
                measured={"name_score": comp_legal.score, "mode": "corroborated_sole_prop_dba"},
                evidence=[
                    EvidenceRef(
                        source="doc:us_w9",
                        snippet=f"Sole proprietor bank account '{effective_holder}' corroborated by W-9 line 2",
                    )
                ],
                required=True,
                reason_plain="Bank account titled with corroborated sole-proprietor trade name",
            )
            ctx.checks.append(chk2)
            await emit("check.result", chk2.model_dump(), None)
            warn_dba = Finding(
                code="WARN-CORROBORATED-DBA",
                klass="WARN",
                disclosure="SPECIFIC",
                evidence=chk2.evidence,
                reason_plain="Bank account titled with corroborated trade name",
            )
            ctx.findings.append(warn_dba)
            await emit("finding.raised", warn_dba.model_dump(), None)
        elif beneficiary_matches_dba and not dba_corroborated:
            # EC2 Pair B: Corporation using uncorroborated trade name -> PENDING (FIX) via R-US-006
            chk_dba = CheckResult(
                rule_id="R-US-006",
                outcome="FAIL",
                measured={"trade_name": trade_name, "holder": effective_holder, "corroborated": False},
                evidence=[
                    EvidenceRef(
                        source="reconcile:bank",
                        snippet=f"Account '{effective_holder}' matches form DBA '{trade_name}' with no W-9 line 2 or assumed-name cert",
                    )
                ],
                required=True,
                reason_plain=(
                    f"The account is titled '{effective_holder}', which is not your registered legal name "
                    "and has no corroborating assumed-name certificate or W-9 line 2 entry."
                ),
            )
            ctx.checks.append(chk_dba)
            await emit("check.result", chk_dba.model_dump(), None)
            f_dba = Finding(
                code="R-US-006",
                klass="FIX",
                disclosure="SPECIFIC",
                evidence=chk_dba.evidence,
                remediation="Please send an assumed-name certificate, or a bank letter in the registered legal name.",
                reason_plain=chk_dba.reason_plain,
            )
            ctx.findings.append(f_dba)
            await emit("finding.raised", f_dba.model_dump(), None)
        else:
            # Beneficiary name mismatch (EC1 or standalone mismatch)
            corroborated = cross_border_anomaly or declared_contradicted
            chk2 = CheckResult(
                rule_id="R-REC-002",
                outcome="FAIL",
                measured={"name_score": comp_legal.score, "corroborated": corroborated},
                evidence=[
                    EvidenceRef(
                        source="reconcile:bank",
                        snippet=f"Beneficiary '{effective_holder}' differs from legal name '{legal_name}' (score={comp_legal.score:.2f})",
                    )
                ],
                required=True,
                reason_plain="The account holder on the bank confirmation differs from the registered legal name",
            )
            ctx.checks.append(chk2)
            await emit("check.result", chk2.model_dump(), None)
            f2 = Finding(
                code="R-REC-002",
                klass="HOLD" if corroborated else "FIX",
                disclosure="SPECIFIC",
                evidence=chk2.evidence,
                remediation="Please provide a bank confirmation in the registered legal name or a signed payment-authorization letter.",
                reason_plain=chk2.reason_plain,
                params_used={"name_score": comp_legal.score, "corroborated": corroborated},
            )
            ctx.findings.append(f2)
            await emit("finding.raised", f2.model_dump(), None)

        # Emit findings for R-REC-004 (WARN) and R-REC-005 (HOLD) if failed
        if cross_border_anomaly:
            f4 = Finding(
                code="R-REC-004",
                klass="WARN",
                disclosure="GENERIC",
                evidence=chk4.evidence,
                reason_plain=chk4.reason_plain,
            )
            ctx.findings.append(f4)
            await emit("finding.raised", f4.model_dump(), None)

        if declared_contradicted:
            f5 = Finding(
                code="R-REC-005",
                klass=policy.parameters.third_party_payee_class if policy else "HOLD",
                disclosure="GENERIC",
                evidence=chk5.evidence,
                reason_plain=chk5.reason_plain,
            )
            ctx.findings.append(f5)
            await emit("finding.raised", f5.model_dump(), None)

        # 4. Address (R-REC-003), Bank cross-source (R-REC-006), Entity vs suffix (R-REC-007)
        chk3 = reconcile_address(sub)
        chk6 = reconcile_bank_cross_source(sub, extractions)
        chk7 = check_entity_type_vs_legal_suffix(sub)

        for chk, fail_klass, disc in (
            (chk3, "WARN", "SPECIFIC"),
            (chk6, "FIX", "SPECIFIC"),
            (chk7, "FIX", "SPECIFIC"),
        ):
            ctx.checks.append(chk)
            await emit("check.result", chk.model_dump(), None)
            if chk.outcome == "FAIL":
                ff = Finding(
                    code=chk.rule_id,
                    klass=fail_klass,  # type: ignore[arg-type]
                    disclosure=disc,  # type: ignore[arg-type]
                    evidence=chk.evidence,
                    remediation=chk.reason_plain if fail_klass == "FIX" else None,
                    reason_plain=chk.reason_plain,
                )
                ctx.findings.append(ff)
                await emit("finding.raised", ff.model_dump(), None)

        passed = sum(1 for c in ctx.checks if c.outcome == "PASS")
        failed = sum(1 for c in ctx.checks if c.outcome == "FAIL")
        ms = max(1, int((time.perf_counter() - t0) * 1000))
        return StageResult(
            stage=self.name,
            status="warning" if failed else "passed",
            summary=f"Reconciliation completed ({passed} total PASS, {failed} total FAIL)",
            checks_passed=passed,
            checks_failed=failed,
            duration_ms=ms,
        )
