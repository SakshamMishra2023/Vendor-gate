"""Step 1 (M1) dummy 3-stage pipeline to prove SSE, DB persistence, refresh survival, and hash chain."""

from __future__ import annotations

import time
from typing import ClassVar

from app.engine.stage import EmitFn, RunContext
from app.models.contracts import StageResult


class DummyS0IntakeStage:
    name = "S0"
    reads: ClassVar[set[str]] = {"submission"}
    writes: ClassVar[set[str]] = {"documents"}

    async def run(self, ctx: RunContext, emit: EmitFn) -> StageResult:
        t0 = time.perf_counter()
        vendor_name = ctx.state.get("vendor_name", "Kaveri Precision Tooling Private Limited")
        await emit(
            "submission.received",
            {"vendor_name": vendor_name, "version": 1, "channel": "demo_step1"},
            None,
        )
        await emit(
            "doc.stored",
            {"slot": "gst_certificate", "filename": "gst_cert.pdf", "sha256": "a1b2c3d4e5f6" * 5 + "abcd"},
            None,
        )
        await emit(
            "doc.stored",
            {"slot": "cancelled_cheque", "filename": "cheque_scan.png", "sha256": "f6e5d4c3b2a1" * 5 + "dcba"},
            None,
        )
        ms = max(1, int((time.perf_counter() - t0) * 1000))
        return StageResult(
            stage=self.name,
            status="passed",
            summary=f"Received submission for {vendor_name}; stored 2 synthetic files",
            checks_passed=2,
            duration_ms=ms,
        )


class DummyS1PolicyStage:
    name = "S1"
    reads: ClassVar[set[str]] = {"submission", "documents"}
    writes: ClassVar[set[str]] = {"policy"}

    async def run(self, ctx: RunContext, emit: EmitFn) -> StageResult:
        t0 = time.perf_counter()
        await emit(
            "policy.selected",
            {"policy_id": "IN-COMPANY-DOMESTIC", "version": "1.3", "policy_hash": "sha256:step1demo"},
            None,
        )
        await emit(
            "completeness.reported",
            {"required": 2, "present": 2, "missing": []},
            None,
        )
        ms = max(1, int((time.perf_counter() - t0) * 1000))
        return StageResult(
            stage=self.name,
            status="passed",
            summary="Applied policy IN-COMPANY-DOMESTIC@1.3 (2/2 items present)",
            checks_passed=2,
            duration_ms=ms,
        )


class DummyS2TriageStage:
    name = "S2"
    reads: ClassVar[set[str]] = {"documents"}
    writes: ClassVar[set[str]] = {"profiles"}

    async def run(self, ctx: RunContext, emit: EmitFn) -> StageResult:
        t0 = time.perf_counter()
        await emit(
            "doc.classified",
            {"slot": "gst_certificate", "detected_type": "GST_REG_CERT", "confidence": 0.98, "has_text_layer": True},
            None,
        )
        await emit(
            "doc.classified",
            {"slot": "cancelled_cheque", "detected_type": "CANCELLED_CHEQUE", "confidence": 0.92, "has_text_layer": False},
            None,
        )
        await emit(
            "check.result",
            {"rule_id": "R-DOC-003", "outcome": "PASS", "plain": "No hidden or off-page instructions detected"},
            None,
        )
        ctx.state["final_status"] = "APPROVED"
        ctx.state["final_route"] = "auto"
        ms = max(1, int((time.perf_counter() - t0) * 1000))
        return StageResult(
            stage=self.name,
            status="passed",
            summary="Classified 2 documents; integrity probes clean",
            checks_passed=3,
            duration_ms=ms,
        )


def build_dummy_stages():
    return [DummyS0IntakeStage(), DummyS1PolicyStage(), DummyS2TriageStage()]
