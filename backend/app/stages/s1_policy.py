"""S1 Completeness gate and policy pack selection (deterministic, never short-circuits)."""

from __future__ import annotations

import time
from typing import Any, ClassVar

from sqlalchemy import select

from app.core.settings import get_settings
from app.decision.policy import PolicyStore
from app.engine.stage import EmitFn, RunContext
from app.models.contracts import Finding, StageResult
from app.models.orm import PolicyVersionORM
from app.rules.common.completeness import (
    check_conditional_documents,
    check_required_documents,
    check_required_fields,
)
from app.rules.registry import RuleContext


class S1PolicyStage:
    name = "S1"
    reads: ClassVar[set[str]] = {"canonical_submission", "documents"}
    writes: ClassVar[set[str]] = {"policy", "completeness"}

    async def run(self, ctx: RunContext, emit: EmitFn) -> StageResult:
        t0 = time.perf_counter()
        settings = get_settings()
        store = PolicyStore(settings.resolve_path(settings.policy_dir))
        sub: dict[str, Any] = ctx.state.get("canonical_submission", ctx.state.get("raw_submission", {}))
        entity = sub.get("entity", {})
        country = str(entity.get("country", "IN"))
        entity_type = str(entity.get("entity_type", "company"))
        paying_entity = str(sub.get("paying_entity", ""))

        policy = store.select(country=country, entity_type=entity_type, paying_entity=paying_entity)
        ctx.state["policy"] = policy

        # Persist PolicyVersion snapshot if unseen
        existing = ctx.session.execute(
            select(PolicyVersionORM).where(PolicyVersionORM.sha256 == policy.sha256)
        ).scalar_one_or_none()
        if existing is None:
            ctx.session.add(
                PolicyVersionORM(
                    policy_id=policy.policy_id,
                    version=policy.version,
                    yaml_text=policy.raw_yaml,
                    sha256=policy.sha256,
                )
            )
            ctx.session.flush()

        await emit(
            "policy.selected",
            {
                "policy_id": policy.policy_id,
                "version": policy.version,
                "policy_hash": policy.sha256[:16],
                "country": country,
                "entity_type": entity_type,
            },
            None,
        )

        policy_params = {
            "required_fields": policy.required_fields,
            "required_documents": policy.required_documents,
            "spend_threshold_good_standing_usd": policy.parameters.spend_threshold_good_standing_usd,
        }
        r_ctx = RuleContext(case_id=ctx.case_id, submission=sub, policy_params=policy_params)

        checks = [
            check_required_fields(r_ctx),
            check_required_documents(r_ctx),
            check_conditional_documents(r_ctx),
        ]
        passed = 0
        failed = 0
        missing_all: list[str] = []
        for chk in checks:
            ctx.checks.append(chk)
            await emit("check.result", chk.model_dump(), None)
            if chk.outcome == "PASS":
                passed += 1
            else:
                failed += 1
                for k in ("missing_fields", "missing_documents", "missing_conditional"):
                    if k in chk.measured:
                        missing_all.extend(chk.measured[k])
                f = Finding(
                    code=chk.rule_id,
                    klass="FIX",
                    disclosure="SPECIFIC",
                    evidence=chk.evidence,
                    remediation=chk.reason_plain,
                    reason_plain=chk.reason_plain,
                    params_used=policy_params,
                )
                ctx.findings.append(f)
                await emit("finding.raised", f.model_dump(), None)

        await emit(
            "completeness.reported",
            {
                "policy_id": policy.policy_id,
                "checks_passed": passed,
                "checks_failed": failed,
                "missing": missing_all,
            },
            None,
        )

        ms = max(1, int((time.perf_counter() - t0) * 1000))
        return StageResult(
            stage=self.name,
            status="warning" if failed else "passed",
            summary=f"Policy {policy.policy_id}@{policy.version}; {passed}/{len(checks)} completeness checks passed",
            checks_passed=passed,
            checks_failed=failed,
            duration_ms=ms,
            artifacts={"policy_id": policy.policy_id, "missing": missing_all},
        )
