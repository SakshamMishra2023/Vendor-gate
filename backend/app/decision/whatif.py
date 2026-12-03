"""What-If rule and policy counterfactual re-evaluator.

Recomputes findings and decisions purely against stored measurements without
mutating stored policies, cases, or event logs.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.core.settings import get_settings
from app.decision.engine import DecisionEngine
from app.decision.policy import PolicyStore
from app.models.contracts import CheckResult, Decision, Finding

LOCKED_RULES = {
    "R-SAN-001": "Sanctions screening is a non-negotiable regulatory block under OFAC / EU / UN sanctions regimes.",
    "R-SEC-001": "Document integrity and prompt injection defense cannot be relaxed.",
    "R-IN-001": "GSTIN checksum and structure is a statutory requirement.",
    "R-US-001": "W-9 TIN validity check cannot be waived.",
}


class WhatIfKnobs(BaseModel):
    bank_letter_max_age_days: int = Field(default=90, ge=30, le=730)
    name_auto_threshold: float = Field(default=0.93, ge=0.70, le=1.0)
    third_party_payee_class: str = Field(default="BLOCK")  # BLOCK | HOLD | FIX | WARN
    prior_rejection_block_reasons: list[str] = Field(
        default_factory=lambda: ["FORGED_DOCUMENTS", "SANCTIONS_EVASION", "FRAUD", "IDENTITY_THEFT"]
    )
    risk_appetite: str = Field(default="STANDARD")  # STRICT | STANDARD | RELAXED


class WhatIfResult(BaseModel):
    case_id: str
    original_decision: dict[str, Any]
    whatif_decision: dict[str, Any]
    findings_diff: list[dict[str, Any]]
    plain_diff: str
    locked_rules: list[dict[str, str]]
    applied_knobs: dict[str, Any]


def recompute_whatif(
    case_id: str,
    original_findings: list[Finding],
    original_checks: list[CheckResult],
    country: str,
    knobs: WhatIfKnobs,
) -> WhatIfResult:
    """Recomputes the decision under altered policy parameters without touching DB state."""
    settings = get_settings()
    store = PolicyStore(settings.resolve_path(settings.policy_dir))
    policy = store.select(country=country, entity_type="")
    engine = DecisionEngine()

    # 1. Pre-calculate original decision
    orig_dec: Decision = engine.decide(original_findings, original_checks, policy)

    # 2. Adjust findings according to knob overrides
    new_findings: list[Finding] = []
    findings_diff: list[dict[str, Any]] = []

    # Map preset adjustments if specified
    active_knobs = knobs.model_copy()
    if knobs.risk_appetite == "STRICT":
        active_knobs.bank_letter_max_age_days = min(active_knobs.bank_letter_max_age_days, 60)
        active_knobs.name_auto_threshold = max(active_knobs.name_auto_threshold, 0.95)
        active_knobs.third_party_payee_class = "BLOCK"
    elif knobs.risk_appetite == "RELAXED":
        active_knobs.bank_letter_max_age_days = max(active_knobs.bank_letter_max_age_days, 180)
        active_knobs.name_auto_threshold = min(active_knobs.name_auto_threshold, 0.85)
        if active_knobs.third_party_payee_class == "BLOCK":
            active_knobs.third_party_payee_class = "HOLD"

    for f in original_findings:
        modified = f.model_copy(deep=True)
        rule_id = f.code

        # Rule: Bank letter freshness (R-FRESH-001 or STALE_DOCUMENT)
        if "FRESH" in rule_id or "STALE" in rule_id:
            age_days = f.params_used.get("age_days") or f.params_used.get("measured_age_days")
            if age_days is not None and int(age_days) <= active_knobs.bank_letter_max_age_days:
                findings_diff.append({
                    "rule_id": rule_id,
                    "change": "REMOVED",
                    "from_class": f.klass,
                    "to_class": "PASS",
                    "reason": f"Bank proof age ({age_days}d) is within relaxed limit of {active_knobs.bank_letter_max_age_days}d.",
                })
                continue  # Finding removed!

        # Rule: Borderline / Low name match (R-REC-001 or NAME_MISMATCH)
        elif "REC-001" in rule_id or "NAME" in rule_id:
            score = f.params_used.get("name_score") or f.params_used.get("score")
            if score is not None and float(score) >= active_knobs.name_auto_threshold:
                findings_diff.append({
                    "rule_id": rule_id,
                    "change": "DOWNGRADED",
                    "from_class": f.klass,
                    "to_class": "PASS",
                    "reason": f"Name match score ({score}) exceeds new threshold {active_knobs.name_auto_threshold}.",
                })
                continue

        # Rule: Third-party payee beneficiary mismatch (R-REC-002, R-REC-003, R-REC-005 or BENEFICIARY_MISMATCH)
        elif any(term in rule_id for term in ("REC-002", "REC-003", "REC-005", "BENEFICIARY", "THIRD_PARTY")):
            if active_knobs.third_party_payee_class != f.klass:
                findings_diff.append({
                    "rule_id": rule_id,
                    "change": "CLASS_CHANGED",
                    "from_class": f.klass,
                    "to_class": active_knobs.third_party_payee_class,
                    "reason": f"Third-party payee / beneficiary mismatch policy class adjusted from {f.klass} to {active_knobs.third_party_payee_class}.",
                })
                modified.klass = active_knobs.third_party_payee_class  # type: ignore

        # Rule: Graph rejection link (R-INTEL-002 or GRAPH_REJECTED_LINK)
        elif "INTEL-002" in rule_id or "REJECTION" in rule_id:
            prev_reason = f.params_used.get("rejection_reason") or ""
            if prev_reason and prev_reason not in active_knobs.prior_rejection_block_reasons:
                new_k = "HOLD"
                findings_diff.append({
                    "rule_id": rule_id,
                    "change": "CLASS_CHANGED",
                    "from_class": f.klass,
                    "to_class": new_k,
                    "reason": f"Prior rejection reason '{prev_reason}' removed from hard BLOCK list; downgraded to {new_k}.",
                })
                modified.klass = new_k  # type: ignore

        new_findings.append(modified)

    # 3. Recompute decision
    whatif_dec: Decision = engine.decide(new_findings, original_checks, policy)

    # 4. Formulate plain-English diff narrative
    diff_parts = []
    if orig_dec.status != whatif_dec.status:
        diff_parts.append(f"Overall status changed from {orig_dec.status} to {whatif_dec.status}.")
    if orig_dec.route != whatif_dec.route:
        diff_parts.append(f"Onboarding route shifted from {orig_dec.route} to {whatif_dec.route}.")
    if orig_dec.risk_band != whatif_dec.risk_band:
        diff_parts.append(f"Risk band updated from {orig_dec.risk_band} to {whatif_dec.risk_band}.")

    for fd in findings_diff:
        diff_parts.append(f"[{fd['rule_id']}] {fd['reason']}")

    if not diff_parts:
        diff_narrative = "No status or findings changes under current what-if knob values."
    else:
        diff_narrative = " ".join(diff_parts)

    locked_list = [{"rule_id": k, "reason": v} for k, v in LOCKED_RULES.items()]

    return WhatIfResult(
        case_id=case_id,
        original_decision={
            "status": orig_dec.status,
            "route": orig_dec.route,
            "risk_band": orig_dec.risk_band,
            "coverage": orig_dec.coverage,
            "findings_count": len(original_findings),
            "remediation_set": orig_dec.remediation_set,
        },
        whatif_decision={
            "status": whatif_dec.status,
            "route": whatif_dec.route,
            "risk_band": whatif_dec.risk_band,
            "coverage": whatif_dec.coverage,
            "findings_count": len(new_findings),
            "remediation_set": whatif_dec.remediation_set,
        },
        findings_diff=findings_diff,
        plain_diff=diff_narrative,
        locked_rules=locked_list,
        applied_knobs=active_knobs.model_dump(),
    )
