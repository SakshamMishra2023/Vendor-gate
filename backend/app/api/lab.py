"""Extraction Lab endpoint for isolated document analysis.

Allows drag-and-drop analysis of any PDF or image:
- Runs magic bytes validation and mime sniffing
- Runs integrity inspection (hidden text, white text, prompt injection)
- Classifies document type via keywords/patterns
- Runs token scan for self-verifying identifiers (GSTIN, PAN, IFSC, IBAN, EIN, etc.)
- Runs Tier A rule/layout extraction and Tier C OCR extraction
- Emits detected type, fields with tiers/confidence, abstentions, and integrity flags
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, File, UploadFile
from pydantic import BaseModel

from app.core.settings import get_settings
from app.extraction.integrity import probe_pdf_integrity
from app.extraction.local_ocr import get_local_ocr
from app.extraction.tier_a import extract_by_rules
from app.extraction.token_scan import scan_verified_tokens
from app.gateway.router import GatewayUnavailableError, LLMGateway
from app.gateway.slots import Slot
from app.models.contracts import LLMInputs
from app.stages.s0_intake import inspect_uploaded_file
from app.stages.s2_triage import DOC_KEYWORDS

router = APIRouter(prefix="/api/lab", tags=["lab"])


def _classify_from_text(text: str) -> tuple[str, float]:
    lower = text.lower()
    best_type = "UNKNOWN_DOCUMENT"
    max_score = 0
    for dtype, keywords in DOC_KEYWORDS.items():
        score = sum(1 for kw in keywords if kw.lower() in lower)
        if score > max_score:
            max_score = score
            best_type = dtype
    conf = min(0.98, 0.60 + 0.10 * max_score) if max_score > 0 else 0.40
    return best_type, conf


@router.post("/extract")
async def extract_document_lab(file: UploadFile = File(...)) -> dict[str, Any]:
    content = await file.read()
    filename = file.filename or "upload.pdf"

    mime, page_count, err = inspect_uploaded_file(content)
    if err:
        return {
            "filename": filename,
            "detected_type": "UNKNOWN",
            "integrity_flags": [{"code": "INTAKE_ERROR", "severity": "CRITICAL", "detail": err}],
            "extracted_fields": {},
            "abstentions": ["ALL"],
            "token_scan_matches": [],
            "raw_text_length": 0,
            "has_native_text_layer": False,
        }

    clean_text = ""
    has_text_layer = False
    integrity_flags: list[dict[str, str]] = []

    if mime == "application/pdf":
        rep = probe_pdf_integrity(content)
        clean_text = rep.clean_text
        has_text_layer = rep.has_text_layer
        if rep.imperative_injection_detected:
            integrity_flags.append({
                "code": "PROMPT_INJECTION_DETECTED",
                "severity": "CRITICAL",
                "detail": "Imperative prompt injection patterns detected in document (e.g. SYSTEM OVERRIDE / IGNORE PREVIOUS).",
            })
        if rep.hidden_text_detected:
            integrity_flags.append({
                "code": "HIDDEN_TEXT_STRIPPED",
                "severity": "HIGH",
                "detail": "White, microscopic, or off-page text layers detected and stripped from content.",
            })
        if rep.metadata_anomaly:
            integrity_flags.append({
                "code": "SUSPICIOUS_METADATA",
                "severity": "MEDIUM",
                "detail": f"Suspicious PDF generator metadata: {rep.metadata.get('producer', '')}",
            })

    # If no text layer or image, run local OCR (RapidOCR)
    if not clean_text.strip():
        ocr_engine = get_local_ocr()
        if ocr_engine is not None:
            ocr_res = ocr_engine.read_image_bytes(content)
            clean_text = ocr_res.full_text

    doc_type, conf = _classify_from_text(clean_text)

    # Token scan
    token_dict_raw = scan_verified_tokens(clean_text)
    token_matches = []
    for scheme, toks in token_dict_raw.items():
        for tk in toks:
            token_matches.append({"scheme": scheme, "token": tk})

    # Tier A rule extraction
    rule_fields = extract_by_rules(
        doc_id="lab",
        slot="upload",
        text=clean_text,
        boxes=[],
    )
    extracted_fields: dict[str, Any] = {}
    for rf in rule_fields:
        extracted_fields[rf.field] = {
            "value": rf.value,
            "tier": "A",
            "confidence": rf.confidence,
            "snippet": rf.evidence.snippet if rf.evidence else rf.value,
        }

    # Merge token scan matches
    for m in token_matches:
        s_lower = m["scheme"].lower()
        if s_lower not in extracted_fields:
            extracted_fields[s_lower] = {
                "value": m["token"],
                "tier": "A",
                "confidence": 0.99,
                "snippet": f"Self-verifying {m['scheme']} token detected",
            }

    # Optional Tier B (LLM/Vision) fallback when key fields are still missing and live gateway is enabled
    expected_keys = ["legal_name", "account_number_or_iban", "ifsc_or_routing_or_bic", "tax_id", "document_date"]
    missing_before_b = [k for k in expected_keys if k not in extracted_fields]
    settings = get_settings()
    if missing_before_b and settings.llm_mode != "REPLAY" and clean_text.strip():
        class LabExtractSchema(BaseModel):
            legal_name: str | None = None
            account_number_or_iban: str | None = None
            ifsc_or_routing_or_bic: str | None = None
            tax_id: str | None = None
            document_date: str | None = None

        try:
            gw = LLMGateway(settings=settings)
            res = await gw.call(
                Slot.V1,
                LabExtractSchema,
                LLMInputs(
                    prompt_version="lab-v1",
                    system_prompt=(
                        "Extract only explicitly present vendor fields from the document text. "
                        "Return null for any field not clearly present. Never guess."
                    ),
                    user_prompt=f"Missing fields: {', '.join(missing_before_b)}\n\nDocument text:\n{clean_text[:4000]}",
                    temperature=0.0,
                    max_tokens=400,
                ),
                mode=settings.llm_mode,
            )
            for k in missing_before_b:
                val = res.data.get(k)
                if val and str(val).strip():
                    extracted_fields[k] = {
                        "value": str(val).strip(),
                        "tier": "B",
                        "confidence": 0.85,
                        "snippet": f"Extracted via {res.provider} ({res.model})",
                    }
        except GatewayUnavailableError:
            pass
        except Exception:
            pass

    abstentions = [
        k
        for k in expected_keys
        if k not in extracted_fields
        and not (k == "tax_id" and any(t in extracted_fields for t in ("gstin", "pan", "ein", "de_vat")))
    ]

    return {
        "filename": filename,
        "detected_type": doc_type,
        "confidence": conf,
        "has_native_text_layer": has_text_layer,
        "integrity_flags": integrity_flags,
        "extracted_fields": extracted_fields,
        "abstentions": abstentions,
        "token_scan_matches": token_matches,
        "raw_text_length": len(clean_text),
    }
