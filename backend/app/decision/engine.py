"""Pure deterministic DecisionEngine (Section 1.5 & 7.4): same inputs always yield same Decision."""

from __future__ import annotations

from app.core.settings import get_settings
from app.decision.policy import PolicyPack
from app.decision.remediation import build_reason_cards, build_remediation_set
from app.decision.risk_band import derive_risk_band
from app.models.contracts import (
    CaseStatus,
    CheckResult,
    Decision,
    ExternalStatus,
    Finding,
    FindingClass,
    InternalRoute,
)

# Worst AI verdict mapping guaranteeing AI outage never relaxes friction
AI_WORST_VERDICT: dict[str, FindingClass] = {
    "R-REC-001": "HOLD",
    "R-DOC-001": "FIX",
    "R-EXT-001": "FIX",
    "R-EXT-002": "FIX",
}
STRICTNESS = {"INFO": 0, "WARN": 1, "FIX": 2, "HOLD": 3, "BLOCK": 4}


class DecisionEngine:
    def __init__(self, engine_version: str | None = None) -> None:
        self.engine_version = engine_version or get_settings().engine_version

    def decide(
        self,
        findings: list[Finding],
        checks: list[CheckResult],
        policy: PolicyPack,
    ) -> Decision:
        all_findings = list(findings)
        existing_codes = {f.code for f in all_findings}

        # Map UNKNOWN checks deterministically via policy.unknown_policy (monotonicity law)
        for chk in checks:
            if chk.outcome != "UNKNOWN":
                continue
            mapped = policy.unknown_policy.get(chk.rule_id, "FIX" if chk.required else "IGNORE")
            if chk.ai_dependent:
                worst = AI_WORST_VERDICT.get(chk.rule_id, "HOLD")
                if mapped == "IGNORE" or STRICTNESS.get(str(mapped), 0) < STRICTNESS[worst]:
                    mapped = worst
            if mapped == "IGNORE":
                continue
            if chk.rule_id not in existing_codes:
                klass: FindingClass = mapped  # type: ignore[assignment]
                all_findings.append(
                    Finding(
                        code=chk.rule_id,
                        klass=klass,
                        disclosure="GENERIC" if klass == "HOLD" else "SPECIFIC",
                        evidence=chk.evidence,
                        remediation=chk.reason_plain if klass == "FIX" else None,
                        reason_plain=chk.reason_plain or f"Could not verify {chk.rule_id}",
                        params_used=chk.measured,
                    )
                )
                existing_codes.add(chk.rule_id)

        # Strict precedence: BLOCK > HOLD > FIX > WARN/INFO/PASS
        has_block = any(f.klass == "BLOCK" for f in all_findings)
        has_hold = any(f.klass == "HOLD" for f in all_findings)
        has_fix = any(f.klass == "FIX" for f in all_findings)

        required_checks = [c for c in checks if c.required]
        passed_req = sum(1 for c in required_checks if c.outcome == "PASS")
        total_req = len(required_checks)
        all_required_passed = (total_req > 0) and (passed_req == total_req)

        if has_block:
            status: ExternalStatus = "REJECTED"
            internal_status: CaseStatus = "REJECTED"
            route: InternalRoute = "auto"
        elif has_hold:
            status = "PENDING"
            internal_status = "UNDER_REVIEW"
            route = "human"
        elif has_fix or not all_required_passed:
            status = "PENDING"
            internal_status = "PENDING"
            route = "vendor"
        else:
            status = "APPROVED"
            internal_status = "APPROVED"
            route = "auto"

        risk_band, hold_count = derive_risk_band(all_findings)
        remediation_set = build_remediation_set(all_findings)
        reason_cards = build_reason_cards(all_findings)

        return Decision(
            status=status,
            internal_status=internal_status,
            route=route,
            risk_band=risk_band,
            corroborating_hold_count=hold_count,
            coverage=f"{passed_req}/{total_req} required checks passed",
            passed_required_checks=passed_req,
            total_required_checks=total_req,
            remediation_set=remediation_set,
            reason_cards=reason_cards,
            policy_id=policy.policy_id,
            policy_version=policy.version,
            policy_hash=policy.sha256,
            engine_version=self.engine_version,
        )
