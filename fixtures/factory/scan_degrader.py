"""6-rung scan degradation simulator for the extraction evaluation ladder (Section 6.3)."""

from __future__ import annotations

import io

import cv2
import fitz
import numpy as np
from PIL import Image


def pdf_to_raster_pngs(pdf_bytes: bytes, dpi: int = 200) -> list[bytes]:
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        out: list[bytes] = []
        for page in doc:
            pix = page.get_pixmap(dpi=dpi)
            out.append(pix.tobytes("png"))
        return out
    finally:
        doc.close()


def pngs_to_image_pdf(png_list: list[bytes]) -> bytes:
    doc = fitz.open()
    try:
        for png in png_list:
            img = Image.open(io.BytesIO(png))
            w, h = img.size
            page = doc.new_page(width=w, height=h)
            page.insert_image(fitz.Rect(0, 0, w, h), stream=png)
        return doc.tobytes()
    finally:
        doc.close()


def _decode_cv(png_bytes: bytes) -> np.ndarray:
    arr = np.frombuffer(png_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Failed to decode PNG bytes")
    return img


def _encode_png(img: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".png", img)
    if not ok:
        raise ValueError("Failed to encode PNG")
    return buf.tobytes()


def degrade_pdf_on_rung(pdf_bytes: bytes, rung: int, seed: int = 42) -> bytes:
    """Apply degradation rung 0..5 to a clean PDF, returning a PDF bytes payload."""
    if rung == 0:
        return pdf_bytes

    rng = np.random.default_rng(seed)
    dpi = 200 if rung == 1 else 100 if rung == 2 else 150
    pngs = pdf_to_raster_pngs(pdf_bytes, dpi=dpi)
    degraded: list[bytes] = []

    for raw_png in pngs:
        img = _decode_cv(raw_png)
        h, w = img.shape[:2]

        if rung == 1:
            degraded.append(_encode_png(img))
            continue

        if rung == 2:
            noise = rng.normal(0, 8, img.shape).astype(np.int16)
            noisy = np.clip(img.astype(np.int16) + noise, 0, 255).astype(np.uint8)
            degraded.append(_encode_png(noisy))
            continue

        if rung == 3:
            # Phone photo simulation: slight perspective warp + shadow gradient + JPEG compression
            src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
            dx = w * 0.025
            dy = h * 0.025
            dst = np.float32([[dx, dy], [w - dx * 0.6, 0], [w, h - dy], [0, h]])
            mat = cv2.getPerspectiveTransform(src, dst)
            warped = cv2.warpPerspective(img, mat, (w, h), borderValue=(245, 245, 245))
            grad = np.linspace(1.0, 0.80, w, dtype=np.float32)[None, :, None]
            shaded = np.clip(warped.astype(np.float32) * grad, 0, 255).astype(np.uint8)
            _, jpg = cv2.imencode(".jpg", shaded, [int(cv2.IMWRITE_JPEG_QUALITY), 65])
            redecoded = cv2.imdecode(jpg, cv2.IMREAD_COLOR)
            degraded.append(_encode_png(redecoded))
            continue

        if rung == 4:
            # Binarized fax style + skew
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            rot = cv2.getRotationMatrix2D((w / 2, h / 2), 1.8, 1.0)
            skewed = cv2.warpAffine(gray, rot, (w, h), borderValue=255)
            _, binary = cv2.threshold(skewed, 175, 255, cv2.THRESH_BINARY)
            degraded.append(_encode_png(cv2.cvtColor(binary, cv2.COLOR_GRAY2BGR)))
            continue

        if rung == 5:
            # Strike-through lines across text
            struck = img.copy()
            for y_frac in (0.35, 0.50, 0.65):
                y = int(h * y_frac)
                cv2.line(struck, (int(w * 0.1), y), (int(w * 0.9), y - 18), (0, 0, 200), 2)
            degraded.append(_encode_png(struck))
            continue

        raise ValueError(f"Unsupported rung: {rung}")

    return pngs_to_image_pdf(degraded)
