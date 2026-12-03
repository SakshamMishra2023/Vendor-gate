"""S7 Decision engine stage: persists findings & immutable DecisionORM."""

from __future__ import annotations

import json
import time
import uuid
from typing import ClassVar

from app.decision.engine import DecisionEngine
from app.decision.policy import PolicyPack
from app.engine.stage import EmitFn, RunContext
from app.models.contracts import StageResult
from app.models.orm import DecisionORM, FindingORM


class S7DecisionStage:
    name = "S7"
    reads: ClassVar[set[str]] = {
        "policy",
        "completeness",
        "doc_profiles",
        "extractions",
        "identifier_checks",
        "reconcile_checks",
        "sanctions",
        "graph",
    }
    writes: ClassVar[set[str]] = {"decision"}

    async def run(self, ctx: RunContext, emit: EmitFn) -> StageResult:
        t0 = time.perf_counter()
        policy: PolicyPack = ctx.state["policy"]
        engine = DecisionEngine()
        decision = engine.decide(ctx.findings, ctx.checks, policy)
        ctx.state["decision"] = decision
        ctx.state["final_status"] = decision.internal_status
        ctx.state["final_route"] = decision.route

        for f in ctx.findings:
            ctx.session.add(
                FindingORM(
                    finding_id=f"fnd_{uuid.uuid4().hex[:12]}",
                    run_id=ctx.run_id,
                    case_id=ctx.case_id,
                    code=f.code,
                    klass=f.klass,
                    evidence_refs_json=json.dumps([e.model_dump() for e in f.evidence]),
                    confidence=1.0,
                    disclosure_class=f.disclosure,
                    remediation=f.remediation,
                    reason_plain=f.reason_plain,
                    params_used_json=json.dumps(f.params_used),
                )
            )

        existing_dec = ctx.session.get(DecisionORM, ctx.run_id)
        if existing_dec is None:
            ctx.session.add(
                DecisionORM(
                    run_id=ctx.run_id,
                    case_id=ctx.case_id,
                    status=decision.status,
                    internal_status=decision.internal_status,
                    route=decision.route,
                    risk_band=decision.risk_band,
                    coverage=decision.coverage,
                    remediation_set_json=json.dumps(decision.remediation_set),
                    reason_cards_json=json.dumps([c.model_dump() for c in decision.reason_cards]),
                    policy_id=decision.policy_id,
                    policy_version=decision.policy_version,
                    policy_hash=decision.policy_hash,
                    engine_version=decision.engine_version,
                )
            )
        ctx.session.flush()

        await emit("decision.made", decision.model_dump(), None)

        ms = max(1, int((time.perf_counter() - t0) * 1000))
        return StageResult(
            stage=self.name,
            status="passed",
            summary=f"Decision={decision.internal_status} (vendor={decision.status}), risk={decision.risk_band}, {decision.coverage}",
            checks_passed=decision.passed_required_checks,
            duration_ms=ms,
            artifacts={"decision": decision.model_dump()},
        )
