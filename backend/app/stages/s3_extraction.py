"""S3 Tiered extraction with cross-source agreement on critical fields (R-EXT-001, R-EXT-002)."""

from __future__ import annotations

import json
import re
import time
from typing import Any, ClassVar

from app.core.settings import get_settings
from app.core.storage import FilesystemObjectStore
from app.engine.stage import EmitFn, RunContext
from app.extraction.schemas.documents import ExtractedFieldRecord
from app.extraction.tier_a import extract_by_rules
from app.extraction.tier_b import extract_via_vision
from app.extraction.tier_c import extract_tier_c
from app.gateway.router import GatewayUnavailableError, LLMGateway
from app.gateway.slots import Slot
from app.models.contracts import CheckResult, EvidenceRef, Finding, StageResult
from app.models.orm import ExtractionORM

CRITICAL_FIELDS = ("legal_name", "account_holder_name", "account_number_or_iban")
TAX_SCHEME_FIELDS = {"GSTIN": "gstin", "PAN": "pan", "EIN": "ein", "VAT_ID": "de_vat"}


def _norm_compare(field: str, value: str) -> str:
    v = value.strip().upper()
    if field in {"account_number_or_iban", "gstin", "pan", "ein", "de_vat", "tax_id", "ifsc_or_routing_or_bic"}:
        return re.sub(r"[^A-Z0-9]", "", v)
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9\s]", " ", v)).strip()


class S3ExtractionStage:
    name = "S3"
    reads: ClassVar[set[str]] = {"doc_profiles", "clean_texts", "canonical_submission"}
    writes: ClassVar[set[str]] = {"extractions", "quorum_summary"}

    async def run(self, ctx: RunContext, emit: EmitFn) -> StageResult:
        t0 = time.perf_counter()
        settings = get_settings()
        store = FilesystemObjectStore(settings.resolve_path(settings.storage_dir))
        gateway = ctx.gateway or LLMGateway(settings=settings, session=ctx.session)

        stored_docs: list[dict[str, Any]] = ctx.state.get("stored_docs", [])
        profiles: dict[str, dict[str, Any]] = ctx.state.get("doc_profiles", {})
        clean_texts: dict[str, str] = ctx.state.get("clean_texts", {})
        text_boxes: dict[str, list[dict[str, Any]]] = ctx.state.get("text_boxes", {})
        ocr_boxes: dict[str, list[dict[str, Any]]] = ctx.state.get("ocr_boxes", {})
        sub: dict[str, Any] = ctx.state.get("canonical_submission", {})

        all_records: list[ExtractedFieldRecord] = []

        for doc in stored_docs:
            doc_id = doc["doc_id"]
            slot = doc["slot"]
            mime = doc["mime"]
            prof = profiles.get(doc_id, {})
            has_text_layer = bool(prof.get("has_text_layer", False))
            doc_type = str(prof.get("detected_type", "UNKNOWN"))
            text = clean_texts.get(doc_id, "")

            if has_text_layer:
                recs = extract_by_rules(
                    doc_id=doc_id,
                    slot=slot,
                    text=text,
                    boxes=text_boxes.get(doc_id, []),
                    tier="TIER_A_TEXT",
                )
                all_records.extend(recs)
            else:
                # Image-only or scanned PDF -> try Tier B (V1 vision) then Tier C (local OCR)
                raw_bytes = store.get_bytes(doc["sha256"])
                used_vision = False
                try:
                    v_recs, llm_res = await extract_via_vision(
                        gateway=gateway,
                        slot_enum=Slot.V1,
                        doc_id=doc_id,
                        doc_slot=slot,
                        doc_type=doc_type,
                        raw_bytes=raw_bytes,
                        mime=mime,
                        clean_text_hint=text,
                        mode=ctx.mode,
                    )
                    used_vision = True
                    all_records.extend(v_recs)
                    await emit(
                        "llm.call",
                        {
                            "slot": "V1",
                            "doc_id": doc_id,
                            "provider": llm_res.provider,
                            "model": llm_res.model,
                            "mode": llm_res.mode,
                            "latency_ms": llm_res.latency_ms,
                        },
                        llm_res.latency_ms,
                    )
                    # Optional Q1 independent verifier on scanned critical bank/tax docs
                    if doc_type in {"CANCELLED_CHEQUE", "PAN_CARD", "BANK_LETTER"}:
                        try:
                            q_recs, q_res = await extract_via_vision(
                                gateway=gateway,
                                slot_enum=Slot.Q1,
                                doc_id=doc_id,
                                doc_slot=slot,
                                doc_type=doc_type,
                                raw_bytes=raw_bytes,
                                mime=mime,
                                clean_text_hint=text,
                                mode=ctx.mode,
                            )
                            all_records.extend(q_recs)
                            await emit(
                                "llm.call",
                                {
                                    "slot": "Q1",
                                    "doc_id": doc_id,
                                    "provider": q_res.provider,
                                    "model": q_res.model,
                                    "mode": q_res.mode,
                                    "latency_ms": q_res.latency_ms,
                                },
                                q_res.latency_ms,
                            )
                        except GatewayUnavailableError:
                            pass
                except GatewayUnavailableError:
                    pass

                if not used_vision:
                    c_recs = extract_tier_c(
                        doc_id=doc_id,
                        slot=slot,
                        ocr_text=text,
                        ocr_boxes=ocr_boxes.get(doc_id, []),
                    )
                    all_records.extend(c_recs)

        # Persist ExtractionORM rows and emit extract.field
        for rec in all_records:
            ctx.session.add(
                ExtractionORM(
                    doc_id=rec.doc_id,
                    field=rec.field,
                    value=rec.value,
                    tier=rec.tier,
                    confidence=rec.confidence,
                    bbox_json=json.dumps(rec.evidence.bbox if rec.evidence and rec.evidence.bbox else []),
                    quorum_status=rec.quorum_status,
                )
            )
            await emit(
                "extract.field",
                {
                    "doc_id": rec.doc_id,
                    "slot": rec.slot,
                    "field": rec.field,
                    "tier": rec.tier,
                    "confidence": rec.confidence,
                    # Do not log raw bank/tax digits in events
                    "has_value": bool(rec.value),
                },
                None,
            )

        # Cross-source agreement on critical fields (form + documents)
        form_sources: dict[str, str] = {}
        entity = sub.get("entity", {})
        bank = sub.get("bank", {})
        if entity.get("legal_name"):
            form_sources["legal_name"] = str(entity["legal_name"])
        if bank.get("account_holder_name"):
            form_sources["account_holder_name"] = str(bank["account_holder_name"])
        if bank.get("account_number_or_iban"):
            form_sources["account_number_or_iban"] = str(bank["account_number_or_iban"])

        tax_fields_to_check: list[str] = []
        for tax_item in sub.get("tax", []):
            scheme_u = str(tax_item.get("scheme", "")).upper()
            mapped = TAX_SCHEME_FIELDS.get(scheme_u)
            if mapped and tax_item.get("value"):
                form_sources[mapped] = str(tax_item["value"])
                if mapped not in tax_fields_to_check:
                    tax_fields_to_check.append(mapped)

        quorum_summary: dict[str, str] = {}
        passed = 0
        failed = 0

        for crit in list(CRITICAL_FIELDS) + tax_fields_to_check:
            sources: list[tuple[str, str]] = []
            if crit in form_sources:
                sources.append(("form", form_sources[crit]))
            for rec in all_records:
                if rec.field == crit and rec.value:
                    sources.append((f"{rec.slot}:{rec.tier}", rec.value))
                elif crit in TAX_SCHEME_FIELDS.values() and rec.field == "tax_id" and rec.value:
                    # Match generic Vision tax_id by scheme length heuristic
                    val_len = len(_norm_compare(crit, rec.value))
                    if (crit == "gstin" and val_len == 15) or (crit == "pan" and val_len == 10) or (
                        crit in {"ein", "de_vat"} and val_len in {9, 11}
                    ):
                        sources.append((f"{rec.slot}:{rec.tier}", rec.value))

            if len(sources) == 0:
                quorum_summary[crit] = "UNVERIFIED"
                continue
            if len(sources) == 1:
                quorum_summary[crit] = "SINGLE_SOURCE"
                chk = CheckResult(
                    rule_id="R-EXT-001",
                    outcome="FAIL",
                    measured={"field": crit, "source_count": 1},
                    evidence=[EvidenceRef(source=sources[0][0], snippet="Only 1 independent source found")],
                    required=True,
                    ai_dependent=False,
                    reason_plain=f"Critical field '{crit}' only appears in a single source and lacks corroboration",
                )
                ctx.checks.append(chk)
                await emit("check.result", chk.model_dump(), None)
                failed += 1
                f = Finding(
                    code="R-EXT-001",
                    klass="FIX",
                    disclosure="SPECIFIC",
                    evidence=chk.evidence,
                    remediation=f"Please upload a supporting document clearly showing '{crit.replace('_', ' ')}'",
                    reason_plain=chk.reason_plain,
                )
                ctx.findings.append(f)
                await emit("finding.raised", f.model_dump(), None)
                continue

            # For account numbers and tax IDs, require exact normalized agreement across document sources
            doc_vals = [_norm_compare(crit, val) for src, val in sources if src != "form"]
            distinct_doc_vals = set(doc_vals)
            if len(distinct_doc_vals) > 1 and crit in {"account_number_or_iban", *TAX_SCHEME_FIELDS.values()}:
                quorum_summary[crit] = "DISAGREED"
                chk = CheckResult(
                    rule_id="R-EXT-002",
                    outcome="FAIL",
                    measured={"field": crit, "distinct_values": len(distinct_doc_vals)},
                    evidence=[EvidenceRef(source=src, snippet="Value conflict across documents") for src, _ in sources],
                    required=True,
                    ai_dependent=False,
                    reason_plain=f"Cross-source disagreement detected across documents for '{crit}'",
                )
                ctx.checks.append(chk)
                await emit("check.result", chk.model_dump(), None)
                failed += 1
                f = Finding(
                    code="R-EXT-002",
                    klass="FIX",
                    disclosure="SPECIFIC",
                    evidence=chk.evidence,
                    remediation=f"Please provide a clearer document confirming '{crit.replace('_', ' ')}'",
                    reason_plain=chk.reason_plain,
                )
                ctx.findings.append(f)
                await emit("finding.raised", f.model_dump(), None)
            else:
                quorum_summary[crit] = "AGREED"
                passed += 1
                await emit("extract.agree", {"field": crit, "sources": len(sources), "status": "AGREED"}, None)

        ctx.session.flush()
        ctx.state["extractions"] = all_records
        ctx.state["quorum_summary"] = quorum_summary

        ms = max(1, int((time.perf_counter() - t0) * 1000))
        return StageResult(
            stage=self.name,
            status="warning" if failed else "passed",
            summary=f"Extracted {len(all_records)} fields; quorum passed={passed}, flagged={failed}",
            checks_passed=passed,
            checks_failed=failed,
            duration_ms=ms,
            artifacts={"quorum_summary": quorum_summary, "extraction_count": len(all_records)},
        )
