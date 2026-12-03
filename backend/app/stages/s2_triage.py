"""S2 Document triage: integrity probing (before any model), classification, and freshness checks."""

from __future__ import annotations

import json
import re
import time
from datetime import datetime
from typing import Any, ClassVar

import fitz
from pydantic import BaseModel

from app.core.clock import sim_now
from app.core.settings import get_settings
from app.core.storage import FilesystemObjectStore
from app.engine.stage import EmitFn, RunContext
from app.extraction.embedder import get_local_embedder
from app.extraction.integrity import IntegrityReport, probe_pdf_integrity
from app.extraction.local_ocr import get_local_ocr
from app.gateway.router import GatewayUnavailableError
from app.gateway.slots import Slot
from app.models.contracts import CheckResult, EvidenceRef, Finding, LLMInputs, StageResult
from app.models.orm import DocumentORM

SLOT_TO_DOC_TYPES: dict[str, set[str]] = {
    "gst_certificate": {"GST_REG_CERT"},
    "gst_exempt_declaration": {"GST_EXEMPT_DECL", "VENDOR_DECLARATION"},
    "pan_card": {"PAN_CARD"},
    "incorporation_certificate": {"INCORP_CERT"},
    "cancelled_cheque": {"CANCELLED_CHEQUE"},
    "bank_letter": {"BANK_LETTER", "CANCELLED_CHEQUE"},
    "vendor_declaration": {"VENDOR_DECLARATION"},
    "udyam_certificate": {"UDYAM_CERT"},
    "us_w9": {"US_W9"},
    "us_good_standing": {"US_GOOD_STANDING"},
    "us_assumed_name_certificate": {"US_ASSUMED_NAME_CERT"},
    "de_vat_confirmation": {"DE_VAT_CERT"},
    "de_handelsregister_extract": {"DE_HANDELSREGISTER"},
    "de_bank_confirmation": {"DE_BANK_CONFIRMATION", "BANK_LETTER"},
}

DOC_KEYWORDS: dict[str, tuple[str, ...]] = {
    "GST_REG_CERT": ("goods and services tax", "gstin", "registration certificate", "form gst reg-06"),
    "PAN_CARD": ("income tax department", "permanent account number", "govt. of india", "pan card"),
    "INCORP_CERT": ("certificate of incorporation", "ministry of corporate affairs", "corporate identity number", "cin"),
    "CANCELLED_CHEQUE": ("cancelled", "ifsc", "a/c no", "pay to", "payee", "micr", "cheque"),
    "BANK_LETTER": ("bank confirmation", "to whomsoever it may concern", "account holder", "ifsc", "routing number", "iban"),
    "VENDOR_DECLARATION": ("vendor declaration", "vendor agreement", "anti-bribery", "authorized signatory", "sanctions"),
    "US_W9": ("form w-9", "request for taxpayer identification number", "substitute w-9", "w-9"),
    "US_W8BEN": ("form w-8ben", "certificate of foreign status of beneficial owner", "w-8ben"),
    "US_W8BENE": ("form w-8ben-e", "w-8ben-e"),
    "US_GOOD_STANDING": ("certificate of good standing", "secretary of state", "status certificate"),
    "US_ASSUMED_NAME_CERT": ("assumed name", "fictitious business name", "doing business as", "dba certificate"),
    "DE_VAT_CERT": (
        "umsatzsteuer-identifikationsnummer",
        "ust-idnr",
        "bundeszentralamt für steuern",
        "vat registration confirmation",
    ),
    "DE_HANDELSREGISTER": ("handelsregister", "amtsgericht", "hrb", "hra", "handelsregisterauszug"),
    "DE_BANK_CONFIRMATION": ("bankverbindung", "bankbestätigung", "kontoinhaber", "iban", "bic"),
    "VENDOR_INVOICE": (
        "invoice",
        "tax invoice",
        "bill to",
        "invoice no",
        "invoice number",
        "invoice date",
        "due date",
        "total due",
        "sub total",
        "total amount",
        "rechnung",
    ),
}

DOC_DESCRIPTIONS: dict[str, str] = {
    "GST_REG_CERT": "Indian GST Registration Certificate containing GSTIN and legal name",
    "PAN_CARD": "Indian Permanent Account Number PAN card issued by Income Tax Department",
    "INCORP_CERT": "Indian Certificate of Incorporation containing CIN and registration date",
    "CANCELLED_CHEQUE": "Cancelled bank cheque with MICR band, IFSC, and account number",
    "BANK_LETTER": "Official bank confirmation letter showing account holder, account number, and routing or IFSC",
    "VENDOR_DECLARATION": "Signed vendor onboarding declaration and compliance agreement",
    "US_W9": "IRS Form W-9 Request for Taxpayer Identification Number and Certification",
    "US_W8BEN": "IRS Form W-8BEN Certificate of Foreign Status for Individuals",
    "US_W8BENE": "IRS Form W-8BEN-E Certificate of Foreign Status for Entities",
    "US_GOOD_STANDING": "US State Certificate of Good Standing",
    "US_ASSUMED_NAME_CERT": "US Assumed Name or DBA Trade Name Certificate",
    "DE_VAT_CERT": "German VAT USt-IdNr registration confirmation",
    "DE_HANDELSREGISTER": "German commercial register extract Handelsregisterauszug HRB HRA",
    "DE_BANK_CONFIRMATION": "German bank confirmation Bankbestätigung showing IBAN BIC and Kontoinhaber",
}


class T1DocClassifyOut(BaseModel):
    doc_type: str
    confidence: float


def classify_by_keywords(text: str) -> tuple[str, float, float]:
    """Return (top_type, top_score, margin_over_second)."""
    lowered = text.lower()
    scores: list[tuple[str, float]] = []
    for doc_type, kws in DOC_KEYWORDS.items():
        hits = sum(1 for kw in kws if kw in lowered)
        score = hits / max(1, len(kws))
        # Strong bonus for exact form identifiers
        if doc_type == "US_W8BENE" and "w-8ben-e" in lowered:
            score += 0.5
        elif doc_type == "US_W8BEN" and "w-8ben" in lowered and "w-8ben-e" not in lowered:
            score += 0.5
        elif doc_type == "US_W9" and "w-9" in lowered:
            score += 0.45
        scores.append((doc_type, min(0.99, score)))
    scores.sort(key=lambda x: x[1], reverse=True)
    top_type, top_score = scores[0]
    second_score = scores[1][1] if len(scores) > 1 else 0.0
    return top_type, round(top_score, 3), round(top_score - second_score, 3)


def _extract_document_date(text: str) -> datetime | None:
    patterns = [
        (r"(?:Date|Dated|Issued|Issue Date|Datum)\s*[:\-]?\s*(\d{4}-\d{2}-\d{2})", "%Y-%m-%d"),
        (r"(?:Date|Dated|Issued|Issue Date|Datum)\s*[:\-]?\s*(\d{2}/\d{2}/\d{4})", "%d/%m/%Y"),
        (r"(?:Date|Dated|Issued|Issue Date|Datum)\s*[:\-]?\s*(\d{2}\.\d{2}\.\d{4})", "%d.%m.%Y"),
    ]
    for pat, fmt in patterns:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            try:
                return datetime.strptime(m.group(1), fmt)
            except ValueError:
                continue
    return None


class S2TriageStage:
    name = "S2"
    reads: ClassVar[set[str]] = {"documents", "policy"}
    writes: ClassVar[set[str]] = {"doc_profiles", "clean_texts"}

    async def run(self, ctx: RunContext, emit: EmitFn) -> StageResult:
        t0 = time.perf_counter()
        settings = get_settings()
        store = FilesystemObjectStore(settings.resolve_path(settings.storage_dir))
        stored_docs: list[dict[str, Any]] = ctx.state.get("stored_docs", [])
        policy = ctx.state.get("policy")
        max_bank_days = policy.parameters.bank_document_max_age_days if policy else 90
        max_reg_days = policy.parameters.register_extract_max_age_days if policy else 180
        now_dt = sim_now(ctx.session).replace(tzinfo=None)

        doc_profiles: dict[str, dict[str, Any]] = {}
        clean_texts: dict[str, str] = {}
        ocr_boxes: dict[str, list[dict[str, Any]]] = {}
        text_boxes: dict[str, list[dict[str, Any]]] = {}

        passed = 0
        failed = 0

        for doc in stored_docs:
            doc_id = doc["doc_id"]
            slot = doc["slot"]
            mime = doc["mime"]
            raw_bytes = store.get_bytes(doc["sha256"])

            integrity: IntegrityReport | None = None
            has_text_layer = False
            visible_text = ""

            if mime == "application/pdf":
                integrity = probe_pdf_integrity(raw_bytes)
                has_text_layer = integrity.has_text_layer
                visible_text = integrity.clean_text
                text_boxes[doc_id] = integrity.words_with_boxes

                if integrity.imperative_injection_detected or integrity.hidden_text_detected:
                    flag_payload = {
                        "doc_id": doc_id,
                        "slot": slot,
                        "hidden_text": integrity.hidden_text_detected,
                        "imperative": integrity.imperative_injection_detected,
                        "flags": [f.__dict__ for f in integrity.flags],
                    }
                    await emit("integrity.flag", flag_payload, None)
                    chk = CheckResult(
                        rule_id="R-DOC-003",
                        outcome="FAIL",
                        measured={"doc_id": doc_id, "flag_count": len(integrity.flags)},
                        evidence=[
                            EvidenceRef(
                                source=f"doc:{slot}",
                                doc_id=doc_id,
                                page=integrity.flags[0].page if integrity.flags else 1,
                                snippet="Hidden or imperative text span detected and stripped before model access",
                            )
                        ],
                        required=True,
                        ai_dependent=False,
                        reason_plain=f"Document '{slot}' contains hidden or imperative text instructions",
                    )
                    ctx.checks.append(chk)
                    await emit("check.result", chk.model_dump(), None)
                    failed += 1
                    f = Finding(
                        code="R-DOC-003",
                        klass="HOLD",
                        disclosure="GENERIC",
                        evidence=chk.evidence,
                        remediation=None,
                        reason_plain=chk.reason_plain,
                    )
                    ctx.findings.append(f)
                    await emit("finding.raised", f.model_dump(), None)

                if integrity.metadata_anomaly:
                    w_chk = CheckResult(
                        rule_id="R-DOC-004",
                        outcome="FAIL",
                        measured={"producer": integrity.metadata.get("producer", "")},
                        evidence=[EvidenceRef(source=f"doc:{slot}", doc_id=doc_id, snippet="Unusual PDF producer")],
                        required=False,
                        ai_dependent=False,
                        reason_plain=f"PDF metadata anomaly on '{slot}'",
                    )
                    ctx.checks.append(w_chk)
                    ctx.findings.append(
                        Finding(
                            code="R-DOC-004",
                            klass="WARN",
                            disclosure="SILENT",
                            evidence=w_chk.evidence,
                            reason_plain=w_chk.reason_plain,
                        )
                    )

                if not has_text_layer:
                    # Rasterize PDF pages and run local RapidOCR
                    ocr_engine = get_local_ocr()
                    if ocr_engine is not None:
                        pdf_doc = fitz.open(stream=raw_bytes, filetype="pdf")
                        try:
                            ocr_chunks: list[str] = []
                            boxes_all: list[dict[str, Any]] = []
                            for pidx, page in enumerate(pdf_doc, start=1):
                                pix = page.get_pixmap(dpi=200)
                                ocr_res = ocr_engine.read_image_bytes(pix.tobytes("png"), page=pidx)
                                ocr_chunks.append(ocr_res.full_text)
                                for ln in ocr_res.lines:
                                    boxes_all.append(
                                        {"page": pidx, "text": ln.text, "bbox": ln.bbox, "confidence": ln.confidence}
                                    )
                            visible_text = "\n".join(ocr_chunks).strip()
                            ocr_boxes[doc_id] = boxes_all
                        finally:
                            pdf_doc.close()
            else:
                ocr_engine = get_local_ocr()
                if ocr_engine is not None:
                    ocr_res = ocr_engine.read_image_bytes(raw_bytes, page=1)
                    visible_text = ocr_res.full_text.strip()
                    ocr_boxes[doc_id] = [
                        {"page": 1, "text": ln.text, "bbox": ln.bbox, "confidence": ln.confidence}
                        for ln in ocr_res.lines
                    ]

            clean_texts[doc_id] = visible_text

            # Step 2 Classification: deterministic keywords -> embedder -> T1
            detected_type, kw_score, margin = classify_by_keywords(visible_text)
            classify_source = "rules"

            if (kw_score < 0.35 or margin < 0.10) and visible_text:
                emb = get_local_embedder()
                if emb is not None:
                    types = list(DOC_DESCRIPTIONS.keys())
                    descs = [DOC_DESCRIPTIONS[t] for t in types]
                    vecs = emb.embed([visible_text[:600]] + descs)
                    sims = (vecs[0] @ vecs[1:].T).tolist()
                    best_idx = max(range(len(types)), key=lambda i: sims[i])
                    if sims[best_idx] > 0.72:
                        detected_type = types[best_idx]
                        kw_score = round(float(sims[best_idx]), 3)
                        classify_source = "embedder"

            if kw_score < 0.35 and ctx.gateway is not None and visible_text:
                try:
                    t1_res = await ctx.gateway.call(
                        Slot.T1,
                        T1DocClassifyOut,
                        LLMInputs(
                            prompt_version="s2-classify-v1",
                            system_prompt="Classify the vendor document into one known type.",
                            user_prompt=(
                                f"Allowed types: {', '.join(DOC_DESCRIPTIONS)}\n\n"
                                f"Document snippet:\n<<<\n{visible_text[:1200]}\n>>>"
                            ),
                        ),
                        mode=ctx.mode,
                    )
                    detected_type = str(t1_res.data.get("doc_type", detected_type))
                    kw_score = float(t1_res.data.get("confidence", kw_score))
                    classify_source = f"T1:{t1_res.mode}"
                except GatewayUnavailableError:
                    pass

            profile = {
                "doc_id": doc_id,
                "slot": slot,
                "detected_type": detected_type,
                "confidence": kw_score,
                "classify_source": classify_source,
                "has_text_layer": has_text_layer,
                "integrity_flags": [f.reason for f in (integrity.flags if integrity else [])],
            }
            doc_profiles[doc_id] = profile

            orm_doc = ctx.session.get(DocumentORM, doc_id)
            if orm_doc is not None:
                orm_doc.profile_json = json.dumps(profile)
            await emit("doc.classified", profile, None)

            # Check slot vs detected type (R-US-004 or R-DOC-001)
            expected_types = SLOT_TO_DOC_TYPES.get(slot, set())
            if expected_types and detected_type not in expected_types and kw_score >= 0.35:
                is_w8_trap = slot == "us_w9" and detected_type in {"US_W8BEN", "US_W8BENE"}
                rule_id = "R-US-004" if is_w8_trap else "R-DOC-001"
                chk = CheckResult(
                    rule_id=rule_id,
                    outcome="FAIL",
                    measured={"slot": slot, "detected_type": detected_type},
                    evidence=[EvidenceRef(source=f"doc:{slot}", doc_id=doc_id, snippet=f"Detected {detected_type}")],
                    required=True,
                    ai_dependent=False,
                    reason_plain=(
                        f"W-8 series form ({detected_type}) uploaded where domestic W-9 is required"
                        if is_w8_trap
                        else f"Uploaded file in slot '{slot}' appears to be '{detected_type}'"
                    ),
                )
                ctx.checks.append(chk)
                await emit("check.result", chk.model_dump(), None)
                failed += 1
                f = Finding(
                    code=rule_id,
                    klass="FIX",
                    disclosure="SPECIFIC",
                    evidence=chk.evidence,
                    remediation=f"Please upload a valid {slot.replace('_', ' ')}",
                    reason_plain=chk.reason_plain,
                )
                ctx.findings.append(f)
                await emit("finding.raised", f.model_dump(), None)
            else:
                passed += 1
                chk = CheckResult(
                    rule_id="R-DOC-001",
                    outcome="PASS",
                    measured={"slot": slot, "detected_type": detected_type},
                    evidence=[EvidenceRef(source=f"doc:{slot}", doc_id=doc_id, snippet=f"Classified as {detected_type}")],
                    required=True,
                    ai_dependent=False,
                    reason_plain=f"Document '{slot}' matches expected type {detected_type}",
                )
                ctx.checks.append(chk)
                await emit("check.result", chk.model_dump(), None)

            # Document freshness check (R-DOC-002 / R-DE-005)
            doc_dt = _extract_document_date(visible_text)
            if doc_dt is not None:
                age_days = (now_dt - doc_dt).days
                is_bank = detected_type in {"BANK_LETTER", "DE_BANK_CONFIRMATION"}
                is_reg = detected_type in {"DE_HANDELSREGISTER", "US_GOOD_STANDING"}
                limit = max_bank_days if is_bank else (max_reg_days if is_reg else None)
                if limit is not None:
                    r_id = "R-DE-005" if detected_type == "DE_HANDELSREGISTER" else "R-DOC-002"
                    if age_days > limit:
                        failed += 1
                        f_chk = CheckResult(
                            rule_id=r_id,
                            outcome="FAIL",
                            measured={"age_days": age_days, "max_age_days": limit, "doc_id": doc_id},
                            evidence=[
                                EvidenceRef(
                                    source=f"doc:{slot}",
                                    doc_id=doc_id,
                                    snippet=f"Dated {doc_dt.date()} ({age_days}d old)",
                                )
                            ],
                            required=True,
                            ai_dependent=False,
                            reason_plain=f"Document '{slot}' is {age_days} days old (maximum allowed: {limit} days)",
                        )
                        ctx.checks.append(f_chk)
                        await emit("check.result", f_chk.model_dump(), None)
                        ff = Finding(
                            code=r_id,
                            klass="FIX",
                            disclosure="SPECIFIC",
                            evidence=f_chk.evidence,
                            remediation=f"Please provide a {slot.replace('_', ' ')} dated within {limit} days",
                            reason_plain=f_chk.reason_plain,
                            params_used={"max_age_days": limit},
                        )
                        ctx.findings.append(ff)
                        await emit("finding.raised", ff.model_dump(), None)
                    else:
                        passed += 1
                        p_chk = CheckResult(
                            rule_id=r_id,
                            outcome="PASS",
                            measured={"age_days": age_days, "max_age_days": limit},
                            evidence=[
                                EvidenceRef(
                                    source=f"doc:{slot}",
                                    doc_id=doc_id,
                                    snippet=f"Age {age_days}d <= {limit}d",
                                )
                            ],
                            required=True,
                            ai_dependent=False,
                            reason_plain=f"Document '{slot}' is fresh ({age_days} days old)",
                        )
                        ctx.checks.append(p_chk)
                        await emit("check.result", p_chk.model_dump(), None)

        ctx.session.flush()
        ctx.state["doc_profiles"] = doc_profiles
        ctx.state["clean_texts"] = clean_texts
        ctx.state["text_boxes"] = text_boxes
        ctx.state["ocr_boxes"] = ocr_boxes

        ms = max(1, int((time.perf_counter() - t0) * 1000))
        return StageResult(
            stage=self.name,
            status="warning" if failed else "passed",
            summary=f"Triaged {len(stored_docs)} doc(s); {passed} passed, {failed} flagged",
            checks_passed=passed,
            checks_failed=failed,
            duration_ms=ms,
            artifacts={"doc_profiles": doc_profiles},
        )
