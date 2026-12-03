"""Tier C offline fallback extraction: local RapidOCR text + layout-agnostic rules."""

from __future__ import annotations

from typing import Any

from app.extraction.schemas.documents import ExtractedFieldRecord
from app.extraction.tier_a import extract_by_rules


def extract_tier_c(
    *,
    doc_id: str,
    slot: str,
    ocr_text: str,
    ocr_boxes: list[dict[str, Any]],
) -> list[ExtractedFieldRecord]:
    return extract_by_rules(
        doc_id=doc_id,
        slot=slot,
        text=ocr_text,
        boxes=ocr_boxes,
        tier="TIER_C_OCR",
        base_conf=0.76,
    )
