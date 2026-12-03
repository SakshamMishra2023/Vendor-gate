"""CPU-only RapidOCR wrapper returning text and bounding boxes for scans."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from app.core.settings import get_settings


@dataclass(frozen=True)
class OCRLine:
    text: str
    confidence: float
    bbox: list[float]  # [x0, y0, x1, y1]


@dataclass(frozen=True)
class OCRPageResult:
    page: int
    full_text: str
    lines: list[OCRLine]


class LocalOCREngine:
    def __init__(self) -> None:
        from rapidocr import RapidOCR

        self._engine = RapidOCR()

    def read_image_bytes(self, image_bytes: bytes, *, page: int = 1) -> OCRPageResult:
        res: Any = self._engine(image_bytes)
        lines: list[OCRLine] = []
        texts = getattr(res, "txts", None) or ()
        scores = getattr(res, "scores", None) or ()
        boxes = getattr(res, "boxes", None)
        for idx, txt in enumerate(texts):
            conf = float(scores[idx]) if idx < len(scores) else 0.85
            bbox = [0.0, 0.0, 0.0, 0.0]
            if boxes is not None and idx < len(boxes):
                pts = boxes[idx]
                xs = [float(p[0]) for p in pts]
                ys = [float(p[1]) for p in pts]
                bbox = [min(xs), min(ys), max(xs), max(ys)]
            lines.append(OCRLine(text=str(txt), confidence=conf, bbox=bbox))
        return OCRPageResult(page=page, full_text="\n".join(ln.text for ln in lines), lines=lines)


@lru_cache(maxsize=1)
def get_local_ocr() -> LocalOCREngine | None:
    settings = get_settings()
    if settings.local_models == "off":
        return None
    return LocalOCREngine()
