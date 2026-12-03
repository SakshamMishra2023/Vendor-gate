"""Extraction Ladder v0 harness across rungs 0..5 measuring correct / abstained / silently wrong."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import fitz

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

from app.extraction.integrity import probe_pdf_integrity  # noqa: E402
from app.extraction.local_ocr import get_local_ocr  # noqa: E402
from app.extraction.tier_a import extract_by_rules  # noqa: E402
from app.extraction.tier_c import extract_tier_c  # noqa: E402
from fixtures.factory.doc_generator import (  # noqa: E402
    generate_bank_letter,
    generate_cancelled_cheque,
    generate_gst_certificate,
)
from fixtures.factory.scan_degrader import degrade_pdf_on_rung  # noqa: E402

DOCS = [
    (
        "gst_certificate",
        generate_gst_certificate(
            "Kaveri Precision Tooling Private Limited",
            "27AABCK1234F1ZZ",
            "AABCK1234F",
            "Pune, Maharashtra 411019",
        ),
        {"gstin": "27AABCK1234F1ZZ", "legal_name": "Kaveri Precision Tooling Private Limited"},
    ),
    (
        "bank_letter",
        generate_bank_letter(
            "Kaveri Precision Tooling Private Limited",
            "918273645501",
            "IFSC",
            "HDFC0000123",
            "HDFC Bank",
        ),
        {"account_number_or_iban": "918273645501", "ifsc_or_routing_or_bic": "HDFC0000123"},
    ),
    (
        "cancelled_cheque",
        generate_cancelled_cheque(
            "Kaveri Precision Tooling Pvt Ltd",
            "918273645501",
            "HDFC0000123",
            "411240002",
        ),
        {"ifsc_or_routing_or_bic": "HDFC0000123"},
    ),
]


def run_ladder() -> list[dict[str, Any]]:
    ocr_engine = get_local_ocr()
    rows: list[dict[str, Any]] = []

    for rung in range(6):
        correct = 0
        abstained = 0
        silent_wrong = 0
        total_fields = 0

        for idx, (slot, pdf_bytes, expected) in enumerate(DOCS):
            # Rung 5 applies specifically to strike-through cheques/docs
            degraded = degrade_pdf_on_rung(pdf_bytes, rung, seed=42 + idx)
            integrity = probe_pdf_integrity(degraded)
            if integrity.has_text_layer:
                recs = extract_by_rules(
                    doc_id=f"d_{rung}_{idx}",
                    slot=slot,
                    text=integrity.clean_text,
                    boxes=integrity.words_with_boxes,
                )
            else:
                text = ""
                boxes: list[dict[str, Any]] = []
                if ocr_engine is not None:
                    pdf_doc = fitz.open(stream=degraded, filetype="pdf")
                    try:
                        pix = pdf_doc[0].get_pixmap(dpi=200)
                        res = ocr_engine.read_image_bytes(pix.tobytes("png"), page=1)
                        text = res.full_text
                        boxes = [{"page": 1, "text": ln.text, "bbox": ln.bbox} for ln in res.lines]
                    finally:
                        pdf_doc.close()
                recs = extract_tier_c(
                    doc_id=f"d_{rung}_{idx}",
                    slot=slot,
                    ocr_text=text,
                    ocr_boxes=boxes,
                )

            got = {r.field: r.value for r in recs if r.value}
            for field, exp_val in expected.items():
                total_fields += 1
                actual = got.get(field)
                if actual is None:
                    abstained += 1
                elif actual.strip().upper() == exp_val.strip().upper():
                    correct += 1
                else:
                    silent_wrong += 1

        rows.append(
            {
                "rung": rung,
                "total": total_fields,
                "correct": correct,
                "abstained": abstained,
                "silent_wrong": silent_wrong,
            }
        )

    lines = [
        "# Extraction Ladder v0 Results (Tier A + Tier C Offline)",
        "",
        "| Rung | Description | Fields | Correct | Abstained | Silently Wrong |",
        "|---:|---|---:|---:|---:|---:|",
    ]
    descs = [
        "Clean text-layer PDF",
        "Rasterized 200 DPI",
        "Rasterized 100 DPI + noise",
        "Phone photo (warp + shadow + JPEG)",
        "Binarized fax + skew",
        "Cheque/doc strike-through",
    ]
    for r in rows:
        lines.append(
            f"| {r['rung']} | {descs[r['rung']]} | {r['total']} | {r['correct']} | {r['abstained']} | {r['silent_wrong']} |"
        )
    out_path = ROOT / "eval" / "results" / "ladder_v0.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return rows


if __name__ == "__main__":
    run_ladder()
