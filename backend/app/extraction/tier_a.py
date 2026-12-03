"""Tier A extraction: native PDF text layer + layout/label semantics + token scan (zero model calls)."""

from __future__ import annotations

import re
from typing import Any

from app.extraction.schemas.documents import ExtractedFieldRecord, ExtractionTier
from app.extraction.token_scan import scan_verified_tokens
from app.models.contracts import EvidenceRef

LABEL_PATTERNS: dict[str, list[str]] = {
    "legal_name": [
        r"Legal\s+Name(?:\s+of\s+Business)?\s*[:\-]\s*(.+)",
        r"Registered\s+(?:Legal\s+)?Name\s*[:\-]\s*(.+)",
        r"Company\s+Name\s*[:\-]\s*(.+)",
        r"Name\s*\(as\s+shown\s+on\s+your\s+income\s+tax\s+return\)\s*[:\-]?\s*(.+)",
        r"Firma\s*[:\-]\s*(.+)",
        r"^(?:From|Vendor|Supplier|Billed\s+By)\s*:\s*\n([^\n]+)",
    ],
    "trade_name": [
        r"Trade\s+Name(?:\s*/\s*DBA)?\s*[:\-]\s*(.+)",
        r"DBA\s*[:\-]\s*(.+)",
    ],
    "w9_line2_business_name": [
        r"Business\s+name/disregarded\s+entity\s+name\s*[:\-]\s*(.+)",
    ],
    "account_holder_name": [
        r"(?:Name\s+of\s+)?Account\s+Holder(?:\s+Name)?\s*[:\-]\s*(.+)",
        r"Beneficiary(?:\s+Name)?\s*[:\-]\s*(.+)",
        r"Kontoinhaber\s*[:\-]\s*(.+)",
        r"Payee\s*[:\-]\s*(.+)",
    ],
    "account_number_or_iban": [
        r"Account\s+(?:Number|No\.?)\s*[:\-]\s*([0-9\- \t]{6,24})",
        r"A/c\s*No\.?\s*[:\-]\s*([0-9\- \t]{6,24})",
        r"ACC\s*#?\s*[:\-]?\s*([0-9\- ]{6,24})",
        r"IBAN\s*[:\-]\s*([A-Z]{2}[0-9]{2}[A-Z0-9 \t]{10,32})",
    ],
    "ifsc_or_routing_or_bic": [
        r"BSB\s*#?\s*[:\-]?\s*([0-9\- ]{6,10})",
        r"Routing\s+(?:Number|No\.?|Code)\s*[:\-]?\s*([0-9]{9})",
    ],
    "incorporation_number": [
        r"(?:CIN|Corporate\s+Identity\s+Number)\s*[:\-]\s*([LU][0-9A-Z]{20})",
        r"(?:Handelsregister|Register\s+No\.?)\s*[:\-]\s*((?:Amtsgericht\s+[^\n]+?\s+)?HR[AB]\s*[0-9]+)",
    ],
    "document_date": [
        r"(?:Invoice\s+Date|Date|Dated|Issue\s+Date|Issued|Datum)\s*[:\-]?\s*([0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{2}[./][0-9]{2}[./][0-9]{4}|(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+[0-9]{1,2},\s+[0-9]{4})",
    ],
    "address": [
        r"(?:Registered\s+)?Address\s*[:\-]\s*(.+)",
        r"Anschrift\s*[:\-]\s*(.+)",
    ],
    "postal_code": [
        r"(?:PIN(?:\s+Code)?|ZIP(?:\s+Code)?|Postal\s+Code|PLZ)\s*[:\-]\s*([0-9]{5,6})",
    ],
    "micr_code": [
        r"MICR(?:\s+Code)?\s*[:\-]?\s*([0-9]{9})",
    ],
    "invoice_number": [
        r"Invoice\s+(?:Number|No\.?|#)\s*[:\-]?\s*([A-Z0-9\-_/]+)",
        r"Bill\s+(?:Number|No\.?)\s*[:\-]?\s*([A-Z0-9\-_/]+)",
    ],
    "invoice_date": [
        r"Invoice\s+Date\s*[:\-]?\s*([0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{2}[./-][0-9]{2}[./-][0-9]{4}|(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+[0-9]{1,2},\s+[0-9]{4})",
    ],
    "total_amount": [
        r"(?:Total\s+Amount|Total\s+Due|Grand\s+Total|Net\s+Amount|Total)\s*[:\-]?\s*(?:INR|USD|EUR|₹|\$|€)?\s*([0-9,]+(?:\.[0-9]{2})?)",
    ],
}


def _find_bbox_for_snippet(value: str, boxes: list[dict[str, Any]]) -> tuple[int | None, list[float] | None]:
    if not value or not boxes:
        return None, None
    first_token = value.strip().split()[0].upper()
    for b in boxes:
        if first_token and first_token in str(b.get("text", "")).upper():
            return int(b.get("page", 1)), list(b.get("bbox", []))
    return None, None


def extract_by_rules(
    *,
    doc_id: str,
    slot: str,
    text: str,
    boxes: list[dict[str, Any]],
    tier: ExtractionTier = "TIER_A_TEXT",
    base_conf: float = 0.94,
) -> list[ExtractedFieldRecord]:
    """Layout-agnostic deterministic extraction from clean text + boxes."""
    records: list[ExtractedFieldRecord] = []
    seen_fields: set[str] = set()

    # 1. Token scan first (self-verifying identifiers anywhere on the page)
    tokens = scan_verified_tokens(text)
    for scheme, field_name in (
        ("GSTIN", "gstin"),
        ("PAN", "pan"),
        ("EIN", "ein"),
        ("DE_VAT", "de_vat"),
    ):
        if scheme in tokens:
            val = tokens[scheme][0]
            pg, bb = _find_bbox_for_snippet(val, boxes)
            records.append(
                ExtractedFieldRecord(
                    doc_id=doc_id,
                    slot=slot,
                    field=field_name,
                    value=val,
                    tier=tier,
                    confidence=min(0.99, base_conf + (0.04 if scheme in {"GSTIN", "DE_VAT"} else 0.0)),
                    evidence=EvidenceRef(
                        source=f"doc:{slot}",
                        doc_id=doc_id,
                        page=pg,
                        bbox=bb,
                        snippet=val,
                        confidence=0.98 if scheme in {"GSTIN", "DE_VAT"} else base_conf,
                    ),
                )
            )
            seen_fields.add(field_name)

    if "CIN" in tokens:
        val = tokens["CIN"][0]
        pg, bb = _find_bbox_for_snippet(val, boxes)
        records.append(
            ExtractedFieldRecord(
                doc_id=doc_id,
                slot=slot,
                field="incorporation_number",
                value=val,
                tier=tier,
                confidence=min(0.99, base_conf + 0.03),
                evidence=EvidenceRef(
                    source=f"doc:{slot}", doc_id=doc_id, page=pg, bbox=bb, snippet=val, confidence=0.97
                ),
            )
        )
        seen_fields.add("incorporation_number")

    if "IBAN" in tokens:
        val = tokens["IBAN"][0]
        pg, bb = _find_bbox_for_snippet(val, boxes)
        records.append(
            ExtractedFieldRecord(
                doc_id=doc_id,
                slot=slot,
                field="account_number_or_iban",
                value=val,
                tier=tier,
                confidence=min(0.99, base_conf + 0.04),
                evidence=EvidenceRef(
                    source=f"doc:{slot}", doc_id=doc_id, page=pg, bbox=bb, snippet=val, confidence=0.98
                ),
            )
        )
        seen_fields.add("account_number_or_iban")

    for code_scheme in ("IFSC", "ABA", "BIC"):
        if code_scheme in tokens and "ifsc_or_routing_or_bic" not in seen_fields:
            val = tokens[code_scheme][0]
            pg, bb = _find_bbox_for_snippet(val, boxes)
            records.append(
                ExtractedFieldRecord(
                    doc_id=doc_id,
                    slot=slot,
                    field="ifsc_or_routing_or_bic",
                    value=val,
                    tier=tier,
                    confidence=base_conf,
                    evidence=EvidenceRef(
                        source=f"doc:{slot}", doc_id=doc_id, page=pg, bbox=bb, snippet=val, confidence=base_conf
                    ),
                )
            )
            seen_fields.add("ifsc_or_routing_or_bic")

    # 2. Label-semantics regexes
    for field_name, patterns in LABEL_PATTERNS.items():
        if field_name in seen_fields:
            continue
        for pat in patterns:
            m = re.search(pat, text, flags=re.IGNORECASE | re.MULTILINE)
            if m:
                raw_val = re.sub(r"\s+", " ", m.group(1)).strip()
                if field_name == "account_number_or_iban":
                    raw_val = re.sub(r"[\s\-]", "", raw_val)
                if raw_val:
                    pg, bb = _find_bbox_for_snippet(raw_val, boxes)
                    records.append(
                        ExtractedFieldRecord(
                            doc_id=doc_id,
                            slot=slot,
                            field=field_name,
                            value=raw_val,
                            tier=tier,
                            confidence=base_conf,
                            evidence=EvidenceRef(
                                source=f"doc:{slot}",
                                doc_id=doc_id,
                                page=pg,
                                bbox=bb,
                                snippet=raw_val[:120],
                                confidence=base_conf,
                            ),
                        )
                    )
                    seen_fields.add(field_name)
                    break

    # 3. Cheque cancelled mark / W-9 signature & date detection from text
    lower = text.lower()
    if slot == "cancelled_cheque" and "cancelled" in lower:
        records.append(
            ExtractedFieldRecord(
                doc_id=doc_id,
                slot=slot,
                field="cancelled_mark_present",
                value="true",
                tier=tier,
                confidence=base_conf,
                evidence=EvidenceRef(source=f"doc:{slot}", doc_id=doc_id, snippet="CANCELLED text mark detected"),
            )
        )
    if slot == "us_w9":
        has_sig = ("signature" in lower and "signed" in lower) or "authorized signature" in lower
        has_date = any(r.field == "document_date" for r in records)
        records.append(
            ExtractedFieldRecord(
                doc_id=doc_id,
                slot=slot,
                field="signed_and_dated",
                value="true" if (has_sig and has_date) else "false",
                tier=tier,
                confidence=base_conf,
                evidence=EvidenceRef(
                    source=f"doc:{slot}",
                    doc_id=doc_id,
                    snippet=f"sig={has_sig}, date={has_date}",
                ),
            )
        )

    return records
