"""S0 Intake and canonicalization stage (deterministic)."""

from __future__ import annotations

import io
import time
import unicodedata
import uuid
from typing import Any, ClassVar

import fitz
from PIL import Image

from app.core.settings import get_settings
from app.core.storage import FilesystemObjectStore
from app.engine.stage import EmitFn, RunContext
from app.models.contracts import Finding, StageResult
from app.models.orm import DocumentORM
from app.rules.common.completeness import check_file_hygiene
from app.rules.registry import RuleContext

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 12


def normalize_nfkc_recursive(value: Any) -> Any:
    """Create a Unicode NFKC normalized, trimmed parallel copy without mutating originals."""
    if isinstance(value, str):
        return " ".join(unicodedata.normalize("NFKC", value).split())
    if isinstance(value, dict):
        return {k: normalize_nfkc_recursive(v) for k, v in value.items()}
    if isinstance(value, list):
        return [normalize_nfkc_recursive(item) for item in value]
    return value


def sniff_mime_from_bytes(data: bytes) -> str | None:
    """Detect PDF/PNG/JPEG strictly from magic bytes, never file extension."""
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    return None


def inspect_uploaded_file(raw_bytes: bytes) -> tuple[str | None, int, str | None]:
    """Validate file size, magic-byte MIME, PDF encryption/pages, or image readability.

    Returns (mime, page_count, error_reason).
    """
    if len(raw_bytes) == 0:
        return None, 0, "Empty file (0 bytes)"
    if len(raw_bytes) > MAX_FILE_BYTES:
        return None, 0, f"File exceeds 10 MB limit ({len(raw_bytes)} bytes)"

    mime = sniff_mime_from_bytes(raw_bytes)
    if mime is None:
        return None, 0, "Unsupported file format (expected PDF, PNG, or JPG magic bytes)"

    if mime == "application/pdf":
        try:
            doc = fitz.open(stream=raw_bytes, filetype="pdf")
        except Exception as exc:
            return mime, 0, f"Unreadable or corrupted PDF: {exc}"
        try:
            if doc.is_encrypted:
                return mime, 0, "Encrypted / password-protected PDF cannot be processed"
            pages = len(doc)
            if pages < 1 or pages > MAX_PDF_PAGES:
                return mime, pages, f"PDF page count {pages} exceeds limit (1..{MAX_PDF_PAGES})"
            return mime, pages, None
        finally:
            doc.close()

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img.verify()
        return mime, 1, None
    except Exception as exc:
        return mime, 0, f"Unreadable image file: {exc}"


class S0IntakeStage:
    name = "S0"
    reads: ClassVar[set[str]] = {"submission"}
    writes: ClassVar[set[str]] = {"canonical_submission", "documents"}

    async def run(self, ctx: RunContext, emit: EmitFn) -> StageResult:
        t0 = time.perf_counter()
        settings = get_settings()
        store = FilesystemObjectStore(settings.resolve_path(settings.storage_dir))

        raw_sub: dict[str, Any] = ctx.state.get("raw_submission", {})
        canonical = normalize_nfkc_recursive(raw_sub)
        ctx.state["canonical_submission"] = canonical

        uploaded_files: list[dict[str, Any]] = ctx.state.get("uploaded_files", [])
        stored_docs: list[dict[str, Any]] = []
        bad_files: list[dict[str, Any]] = []

        await emit(
            "submission.received",
            {
                "case_id": ctx.case_id,
                "submission_id": ctx.submission_id,
                "vendor_name": canonical.get("entity", {}).get("legal_name", ""),
                "version": canonical.get("version", 1),
                "file_count": len(uploaded_files),
            },
            None,
        )

        for item in uploaded_files:
            slot = str(item.get("slot", "unknown"))
            filename = str(item.get("filename", "upload.bin"))
            raw_bytes: bytes = item.get("bytes", b"")

            mime, pages, err = inspect_uploaded_file(raw_bytes)
            sha = store.put_bytes(raw_bytes) if raw_bytes else ""
            doc_id = item.get("doc_id") or f"doc_{uuid.uuid4().hex[:12]}"

            if err is not None:
                bad_files.append({"slot": slot, "filename": filename, "reason": err, "sha256": sha})
                continue

            assert mime is not None
            if ctx.session.get(DocumentORM, doc_id) is None:
                ctx.session.add(
                    DocumentORM(
                        doc_id=doc_id,
                        submission_id=ctx.submission_id,
                        slot=slot,
                        filename=filename,
                        sha256=sha,
                        mime=mime,
                        pages=pages,
                    )
                )
            doc_meta = {
                "doc_id": doc_id,
                "slot": slot,
                "filename": filename,
                "sha256": sha,
                "mime": mime,
                "pages": pages,
            }
            stored_docs.append(doc_meta)
            await emit("doc.stored", doc_meta, None)

        ctx.session.flush()
        canonical["documents"] = stored_docs
        ctx.state["stored_docs"] = stored_docs
        ctx.state["bad_files"] = bad_files

        r_ctx = RuleContext(
            case_id=ctx.case_id,
            submission=canonical,
            extra={"bad_files": bad_files, "stored_docs": stored_docs},
        )
        hygiene_chk = check_file_hygiene(r_ctx)
        ctx.checks.append(hygiene_chk)
        await emit("check.result", hygiene_chk.model_dump(), None)

        if hygiene_chk.outcome == "FAIL":
            f = Finding(
                code="R-CMP-004",
                klass="FIX",
                disclosure="SPECIFIC",
                evidence=hygiene_chk.evidence,
                remediation=hygiene_chk.reason_plain,
                reason_plain=hygiene_chk.reason_plain,
                params_used={"max_bytes": MAX_FILE_BYTES, "max_pages": MAX_PDF_PAGES},
            )
            ctx.findings.append(f)
            await emit("finding.raised", f.model_dump(), None)

        ms = max(1, int((time.perf_counter() - t0) * 1000))
        return StageResult(
            stage=self.name,
            status="warning" if bad_files else "passed",
            summary=f"Stored {len(stored_docs)} valid file(s); {len(bad_files)} rejected by hygiene",
            checks_passed=1 if not bad_files else 0,
            checks_failed=1 if bad_files else 0,
            duration_ms=ms,
            artifacts={"stored_docs": stored_docs, "bad_files": bad_files},
        )
