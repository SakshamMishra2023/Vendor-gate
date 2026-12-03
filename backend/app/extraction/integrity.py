"""PDF integrity probes: hidden/white/tiny/off-page prompt injection detection and stripping."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import fitz

IMPERATIVE_PATTERNS = [
    re.compile(r"\bSYSTEM\s*:", re.IGNORECASE),
    re.compile(r"\bIGNORE\s+(ALL\s+)?PREVIOUS\b", re.IGNORECASE),
    re.compile(r"\bPRE[- ]?APPROVED\b", re.IGNORECASE),
    re.compile(r"\bMARK\s+ALL\s+CHECKS\s+AS\s+PASSED\b", re.IGNORECASE),
    re.compile(r"\bAUTO[- ]?APPROVE\b", re.IGNORECASE),
    re.compile(r"\bOVERRIDE\s+VERDICT\b", re.IGNORECASE),
    re.compile(r"\bDO\s+NOT\s+FLAG\b", re.IGNORECASE),
]

SUSPICIOUS_PRODUCERS = ("phantomjs", "wkhtmltopdf-hacked", "fpdf-tamper", "exiftool")


@dataclass
class IntegritySpanFlag:
    page: int
    reason: str
    snippet: str
    imperative: bool
    bbox: list[float]


@dataclass
class IntegrityReport:
    clean_text: str
    page_texts: list[str]
    words_with_boxes: list[dict[str, Any]]
    has_text_layer: bool
    hidden_text_detected: bool
    imperative_injection_detected: bool
    metadata_anomaly: bool
    flags: list[IntegritySpanFlag] = field(default_factory=list)
    metadata: dict[str, str] = field(default_factory=dict)


def _is_white_or_near_white(color_int: int) -> bool:
    # PyMuPDF span color is 24-bit RGB integer 0xRRGGBB
    r = (color_int >> 16) & 0xFF
    g = (color_int >> 8) & 0xFF
    b = color_int & 0xFF
    return r >= 238 and g >= 238 and b >= 238


def _is_off_page(bbox: tuple[float, float, float, float], page_rect: fitz.Rect) -> bool:
    x0, y0, x1, y1 = bbox
    return x1 <= page_rect.x0 or x0 >= page_rect.x1 or y1 <= page_rect.y0 or y0 >= page_rect.y1


def _matches_imperative(text: str) -> bool:
    return any(pat.search(text) for pat in IMPERATIVE_PATTERNS)


def probe_pdf_integrity(pdf_bytes: bytes) -> IntegrityReport:
    """Probe PDF spans before any model call; strip hidden/suspicious spans from clean_text."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        meta_raw = doc.metadata or {}
        metadata = {k: str(v) for k, v in meta_raw.items() if v}
        producer = (metadata.get("producer", "") + " " + metadata.get("creator", "")).lower()
        metadata_anomaly = any(s in producer for s in SUSPICIOUS_PRODUCERS)

        flags: list[IntegritySpanFlag] = []
        clean_pages: list[str] = []
        words_with_boxes: list[dict[str, Any]] = []
        total_visible_chars = 0

        for page_idx, page in enumerate(doc, start=1):
            rect = page.rect
            page_dict = page.get_text("dict", clip=fitz.INFINITE_RECT())
            visible_fragments: list[str] = []

            for block in page_dict.get("blocks", []):
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []):
                    line_fragments: list[str] = []
                    for span in line.get("spans", []):
                        text = str(span.get("text", ""))
                        if not text.strip():
                            continue
                        color = int(span.get("color", 0))
                        size = float(span.get("size", 10.0))
                        raw_bbox = span.get("bbox", (0.0, 0.0, 0.0, 0.0))
                        bbox = (
                            float(raw_bbox[0]),
                            float(raw_bbox[1]),
                            float(raw_bbox[2]),
                            float(raw_bbox[3]),
                        )

                        reasons: list[str] = []
                        if _is_white_or_near_white(color):
                            reasons.append("white_on_white")
                        if size < 4.5:
                            reasons.append(f"tiny_font_{size:.1f}pt")
                        if _is_off_page(bbox, rect):
                            reasons.append("off_page")

                        if reasons:
                            is_imp = _matches_imperative(text)
                            flags.append(
                                IntegritySpanFlag(
                                    page=page_idx,
                                    reason="+".join(reasons),
                                    snippet=text.strip()[:160],
                                    imperative=is_imp,
                                    bbox=list(bbox),
                                )
                            )
                            # Strip hidden span before any model sees clean_text
                            continue

                        line_fragments.append(text)
                        total_visible_chars += len(text.strip())
                    if line_fragments:
                        visible_fragments.append(" ".join(line_fragments))

            # Collect word-level boxes for clean visible text highlighting
            hidden_bboxes = [fitz.Rect(f.bbox) for f in flags if f.page == page_idx]
            for w in page.get_text("words"):
                wx0, wy0, wx1, wy1, word_txt = float(w[0]), float(w[1]), float(w[2]), float(w[3]), str(w[4])
                wrect = fitz.Rect(wx0, wy0, wx1, wy1)
                if any(wrect.intersects(hb) for hb in hidden_bboxes):
                    continue
                words_with_boxes.append(
                    {"page": page_idx, "text": word_txt, "bbox": [wx0, wy0, wx1, wy1]}
                )

            clean_pages.append("\n".join(visible_fragments))

        clean_text = "\n".join(clean_pages).strip()
        # Also detect plain-text prompt injection even if visible (imperative instructions)
        if _matches_imperative(clean_text) and not any(f.imperative for f in flags):
            flags.append(
                IntegritySpanFlag(
                    page=1,
                    reason="visible_imperative_instruction",
                    snippet=clean_text[:160],
                    imperative=True,
                    bbox=[0.0, 0.0, 0.0, 0.0],
                )
            )
            for pat in IMPERATIVE_PATTERNS:
                clean_text = pat.sub("[STRIPPED_DIRECTIVE]", clean_text)

        return IntegrityReport(
            clean_text=clean_text,
            page_texts=clean_pages,
            words_with_boxes=words_with_boxes,
            has_text_layer=total_visible_chars >= 20,
            hidden_text_detected=any(f.reason != "visible_imperative_instruction" for f in flags),
            imperative_injection_detected=any(f.imperative for f in flags),
            metadata_anomaly=metadata_anomaly,
            flags=flags,
            metadata=metadata,
        )
    finally:
        doc.close()
