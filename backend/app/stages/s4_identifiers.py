"""S4 Deterministic identifier verification stage."""

from __future__ import annotations

import time
from typing import Any, ClassVar

from app.engine.stage import EmitFn, RunContext
from app.models.contracts import Finding, StageResult
from app.rules.de import rules as _de_rules  # noqa: F401
from app.rules.in_ import rules as _in_rules  # noqa: F401
from app.rules.registry import REGISTRY, RuleContext
from app.rules.us import rules as _us_rules  # noqa: F401


class S4IdentifiersStage:
    name = "S4"
    reads: ClassVar[set[str]] = {"canonical_submission", "extractions", "policy"}
    writes: ClassVar[set[str]] = {"identifier_checks"}

    async def run(self, ctx: RunContext, emit: EmitFn) -> StageResult:
        t0 = time.perf_counter()
        sub: dict[str, Any] = ctx.state.get("canonical_submission", ctx.state.get("raw_submission", {}))
        country = str(sub.get("entity", {}).get("country", "IN")).upper()
        extractions = ctx.state.get("extractions", [])

        extracted_map: dict[str, Any] = {}
        for rec in extractions:
            if rec.field == "micr_code" and rec.value:
                extracted_map["cheque_micr"] = rec.value
                extracted_map["cheque_micr_conf"] = rec.confidence
            elif rec.field == "cancelled_mark_present" and rec.value is not None:
                extracted_map["cancelled_mark_present"] = rec.value
            elif rec.field == "signed_and_dated" and rec.slot == "us_w9" and rec.value is not None:
                extracted_map["w9_signed_and_dated"] = rec.value

        # Also check if W-9 was flagged as W-8 in S2
        w8_detected = any(c.rule_id == "R-US-004" and c.outcome == "FAIL" for c in ctx.checks)

        r_ctx = RuleContext(
            case_id=ctx.case_id,
            submission=sub,
            extracted=extracted_map,
            extra={"w8_detected_in_w9_slot": w8_detected},
        )

        specs = REGISTRY.for_stage("S4", jurisdiction=country)
        passed = 0
        failed = 0
        unknown = 0

        for spec in specs:
            chk = spec.fn(r_ctx)
            ctx.checks.append(chk)
            await emit("check.result", chk.model_dump(), None)

            if chk.outcome == "PASS":
                passed += 1
            elif chk.outcome == "UNKNOWN":
                unknown += 1
            else:
                failed += 1
                f = Finding(
                    code=spec.id,
                    klass=spec.on_fail,
                    disclosure=spec.disclosure,
                    evidence=chk.evidence,
                    remediation=chk.reason_plain if spec.on_fail == "FIX" else None,
                    reason_plain=chk.reason_plain,
                    params_used=chk.measured,
                )
                ctx.findings.append(f)
                await emit("finding.raised", f.model_dump(), None)

        ms = max(1, int((time.perf_counter() - t0) * 1000))
        return StageResult(
            stage=self.name,
            status="warning" if (failed or unknown) else "passed",
            summary=f"Ran {len(specs)} {country} identifier checks: {passed} passed, {failed} failed, {unknown} unknown",
            checks_passed=passed,
            checks_failed=failed,
            checks_unknown=unknown,
            duration_ms=ms,
        )
