"""Append-only hash-chained event log and chain verification."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import redact_sensitive_dict
from app.models.orm import EventORM

GENESIS_HASH = "0" * 64


def _iso_utc(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    else:
        dt = dt.astimezone(UTC)
    return dt.isoformat(timespec="microseconds")


def compute_event_hash(
    *,
    case_id: str,
    run_id: str,
    seq: int,
    stage: str,
    event_type: str,
    payload_json: str,
    ts: datetime,
    mode: str,
    duration_ms: int | None,
    prev_hash: str,
) -> str:
    """Compute SHA-256 over prev_hash and canonical event JSON."""
    canonical = json.dumps(
        {
            "case_id": case_id,
            "run_id": run_id,
            "seq": seq,
            "stage": stage,
            "type": event_type,
            "payload_json": payload_json,
            "ts": _iso_utc(ts),
            "mode": mode,
            "duration_ms": duration_ms,
            "prev_hash": prev_hash,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    material = f"{prev_hash}|{canonical}".encode()
    return hashlib.sha256(material).hexdigest()


def append_event(
    session: Session,
    *,
    case_id: str,
    run_id: str,
    stage: str,
    event_type: str,
    payload: dict[str, Any] | None = None,
    mode: str = "LIVE",
    duration_ms: int | None = None,
    ts: datetime | None = None,
) -> EventORM:
    """Append an immutable, hash-chained event for a case and flush it."""
    safe_payload = redact_sensitive_dict(payload or {})
    payload_json = json.dumps(safe_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

    last_row = session.execute(
        select(EventORM)
        .where(EventORM.case_id == case_id)
        .order_by(EventORM.seq.desc())
        .limit(1)
    ).scalar_one_or_none()

    if last_row is None:
        next_seq = 1
        prev_hash = GENESIS_HASH
    else:
        next_seq = last_row.seq + 1
        prev_hash = last_row.hash

    event_ts = (ts or datetime.now(UTC)).replace(tzinfo=UTC)
    event_hash = compute_event_hash(
        case_id=case_id,
        run_id=run_id,
        seq=next_seq,
        stage=stage,
        event_type=event_type,
        payload_json=payload_json,
        ts=event_ts,
        mode=mode,
        duration_ms=duration_ms,
        prev_hash=prev_hash,
    )

    row = EventORM(
        run_id=run_id,
        case_id=case_id,
        seq=next_seq,
        stage=stage,
        type=event_type,
        payload_json=payload_json,
        prev_hash=prev_hash,
        hash=event_hash,
        ts=event_ts,
        mode=mode,
        duration_ms=duration_ms,
    )
    session.add(row)
    session.flush()
    return row


@dataclass(frozen=True)
class ChainVerificationResult:
    case_id: str
    verified: bool
    event_count: int
    head_hash: str
    first_broken_seq: int | None = None
    reason: str | None = None


def verify_chain(session: Session, case_id: str) -> ChainVerificationResult:
    """Recompute every hash in a case's event log and detect any tampering."""
    events = session.execute(
        select(EventORM).where(EventORM.case_id == case_id).order_by(EventORM.seq.asc())
    ).scalars().all()

    if not events:
        return ChainVerificationResult(
            case_id=case_id,
            verified=True,
            event_count=0,
            head_hash=GENESIS_HASH,
        )

    expected_prev = GENESIS_HASH
    expected_seq = 1
    head = GENESIS_HASH

    for ev in events:
        if ev.seq != expected_seq:
            return ChainVerificationResult(
                case_id=case_id,
                verified=False,
                event_count=len(events),
                head_hash=head,
                first_broken_seq=expected_seq,
                reason=f"Missing or out-of-order sequence: expected {expected_seq}, got {ev.seq}",
            )
        if ev.prev_hash != expected_prev:
            return ChainVerificationResult(
                case_id=case_id,
                verified=False,
                event_count=len(events),
                head_hash=head,
                first_broken_seq=ev.seq,
                reason="prev_hash mismatch against preceding event",
            )
        recomputed = compute_event_hash(
            case_id=ev.case_id,
            run_id=ev.run_id,
            seq=ev.seq,
            stage=ev.stage,
            event_type=ev.type,
            payload_json=ev.payload_json,
            ts=ev.ts,
            mode=ev.mode,
            duration_ms=ev.duration_ms,
            prev_hash=ev.prev_hash,
        )
        if ev.hash != recomputed:
            return ChainVerificationResult(
                case_id=case_id,
                verified=False,
                event_count=len(events),
                head_hash=head,
                first_broken_seq=ev.seq,
                reason="SHA-256 digest mismatch (event payload or metadata tampered)",
            )
        expected_prev = ev.hash
        head = ev.hash
        expected_seq += 1

    return ChainVerificationResult(
        case_id=case_id,
        verified=True,
        event_count=len(events),
        head_hash=head,
    )


def list_run_events(session: Session, run_id: str, *, after_seq: int = 0) -> list[EventORM]:
    """Fetch run events ordered by sequence number strictly greater than after_seq."""
    return list(
        session.execute(
            select(EventORM)
            .where(EventORM.run_id == run_id, EventORM.seq > after_seq)
            .order_by(EventORM.seq.asc())
        )
        .scalars()
        .all()
    )


def event_to_dict(ev: EventORM) -> dict[str, Any]:
    return {
        "id": ev.id,
        "run_id": ev.run_id,
        "case_id": ev.case_id,
        "seq": ev.seq,
        "stage": ev.stage,
        "type": ev.type,
        "payload": json.loads(ev.payload_json),
        "prev_hash": ev.prev_hash,
        "hash": ev.hash,
        "ts": _iso_utc(ev.ts),
        "mode": ev.mode,
        "duration_ms": ev.duration_ms,
    }


def count_run_events(session: Session, run_id: str) -> int:
    return int(
        session.execute(select(func.count(EventORM.id)).where(EventORM.run_id == run_id)).scalar_one()
    )
