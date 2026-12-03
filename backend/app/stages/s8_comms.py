"""S8 Disclosure-aware vendor communication stage."""

from __future__ import annotations

import json
import time
import uuid
from typing import Any, ClassVar

from app.comms.compose import compose_and_lint
from app.comms.plan import build_communication_plan
from app.engine.stage import EmitFn, RunContext
from app.gateway.router import LLMGateway
from app.models.contracts import Decision, StageResult
from app.models.orm import CommunicationORM


class S8CommsStage:
    name = "S8"
    reads: ClassVar[set[str]] = {"decision", "canonical_submission", "policy"}
    writes: ClassVar[set[str]] = {"communication"}

    async def run(self, ctx: RunContext, emit: EmitFn) -> StageResult:
        t0 = time.perf_counter()
        decision: Decision = ctx.state["decision"]
        sub: dict[str, Any] = ctx.state.get("canonical_submission", ctx.state.get("raw_submission", {}))
        policy = ctx.state.get("policy")

        plan = build_communication_plan(
            case_id=ctx.case_id,
            submission_id=ctx.submission_id,
            submission=sub,
            decision=decision,
            findings=ctx.findings,
            policy=policy,
        )
        await emit(
            "comm.planned",
            {
                "status": plan.status,
                "specific_count": sum(1 for i in plan.items if i.disclosure == "SPECIFIC"),
                "generic_count": sum(1 for i in plan.items if i.disclosure == "GENERIC"),
                "silent_count": sum(1 for i in plan.items if i.disclosure == "SILENT"),
            },
            None,
        )

        raw_sensitive = [str(sub.get("bank", {}).get("account_number_or_iban") or "")]
        raw_sensitive.extend(str(t.get("value", "")) for t in sub.get("tax", []) if t.get("value"))

        gateway = ctx.gateway or LLMGateway(session=ctx.session)
        email, lint = await compose_and_lint(
            plan=plan,
            gateway=gateway,
            mode=ctx.mode,
            raw_sensitive_values=raw_sensitive,
        )

        if email.mode in {"LIVE", "CACHED", "REPLAY"}:
            await emit(
                "llm.call",
                {
                    "slot": "W1",
                    "provider": email.provider,
                    "model": email.model,
                    "mode": email.mode,
                    "latency_ms": email.latency_ms,
                },
                email.latency_ms,
            )

        await emit("comm.linted", lint.model_dump(), None)

        comm_id = f"comm_{uuid.uuid4().hex[:12]}"
        ctx.session.add(
            CommunicationORM(
                comm_id=comm_id,
                case_id=ctx.case_id,
                run_id=ctx.run_id,
                template=email.template_used,
                vendor_text=email.vendor_body,
                internal_text=email.internal_body,
                lint_result_json=json.dumps(lint.model_dump()),
            )
        )
        ctx.session.flush()
        ctx.state["communication"] = {"comm_id": comm_id, "email": email.model_dump(), "lint": lint.model_dump()}

        await emit(
            "comm.sent",
            {
                "comm_id": comm_id,
                "template": email.template_used,
                "lint_passed": lint.passed,
                "vendor_visible": True,
                "mode": email.mode,
            },
            None,
        )

        ms = max(1, int((time.perf_counter() - t0) * 1000))
        return StageResult(
            stage=self.name,
            status="passed" if lint.passed else "warning",
            summary=f"Communication {email.template_used} ({email.mode}), lint={'PASS' if lint.passed else 'FAIL'}",
            checks_passed=1 if lint.passed else 0,
            checks_failed=0 if lint.passed else 1,
            duration_ms=ms,
        )
