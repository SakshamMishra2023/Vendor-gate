"""Magic-link vendor resubmission page and JSON handler."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import verify_magic_token
from app.core.settings import get_settings
from app.engine.pipeline import execute_resubmission
from app.models.orm import CaseORM, SubmissionORM

router = APIRouter(tags=["vendor"])


@router.get("/vendor/reply", response_class=HTMLResponse)
def vendor_reply_page(token: str = Query(...), session: Session = Depends(get_db)) -> HTMLResponse:
    decoded = verify_magic_token(token, get_settings().token_secret)
    if decoded is None:
        raise HTTPException(status_code=400, detail="Invalid or expired magic link token")
    case_row = session.get(CaseORM, decoded["case_id"])
    if case_row is None:
        raise HTTPException(status_code=404, detail="Case not found")
    html = f"""<!doctype html>
<html>
<head><meta charset="utf-8"><title>VendorGate Resubmission - {case_row.case_id}</title></head>
<body style="font-family:sans-serif;max-width:680px;margin:40px auto;padding:16px">
  <h2>VendorGate Secure Resubmission</h2>
  <p>Case: <strong>{case_row.case_id}</strong> ({case_row.vendor_name})</p>
  <form action="/api/vendor/reply" method="post" enctype="multipart/form-data">
    <input type="hidden" name="token" value="{token}" />
    <p><label>Updated JSON Patch / Payload (optional):<br>
    <textarea name="payload_json" rows="6" style="width:100%">{{}}</textarea></label></p>
    <p><label>Document Slot: <input type="text" name="slot" value="us_w9" /></label></p>
    <p><label>Attachment: <input type="file" name="file" /></label></p>
    <button type="submit" style="padding:8px 16px">Submit Update</button>
  </form>
</body>
</html>"""
    return HTMLResponse(html)


@router.post("/api/vendor/reply")
async def vendor_reply_submit(
    token: str = Form(...),
    payload_json: str = Form("{}"),
    slot: str = Form("us_w9"),
    file: UploadFile | None = File(default=None),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    decoded = verify_magic_token(token, get_settings().token_secret)
    if decoded is None:
        raise HTTPException(status_code=400, detail="Invalid or expired magic link token")

    case_id = decoded["case_id"]
    prev = (
        session.query(SubmissionORM)
        .filter(SubmissionORM.case_id == case_id)
        .order_by(SubmissionORM.version.desc())
        .first()
    )
    if prev is None:
        raise HTTPException(status_code=404, detail="Original submission not found")

    merged_payload: dict[str, Any] = json.loads(prev.payload_json)
    patch = json.loads(payload_json or "{}")
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(merged_payload.get(k), dict):
            merged_payload[k].update(v)
        else:
            merged_payload[k] = v

    new_files: list[dict[str, Any]] = []
    if file is not None and file.filename:
        new_files.append({"slot": slot, "filename": file.filename, "bytes": await file.read()})

    sid, rid = await execute_resubmission(
        session,
        case_id=case_id,
        new_payload=merged_payload,
        new_files=new_files,
        mode=get_settings().llm_mode,
    )
    case_row = session.get(CaseORM, case_id)
    return {
        "case_id": case_id,
        "submission_id": sid,
        "run_id": rid,
        "current_status": case_row.current_status if case_row else "PROCESSING",
    }
