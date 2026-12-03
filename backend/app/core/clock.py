"""DB-persisted simulated clock for SLA reminders and expiry demos."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.settings import get_settings
from app.models.orm import SystemStateORM

CLOCK_OFFSET_KEY = "sim_clock_offset_seconds"


def _base_now() -> datetime:
    epoch = get_settings().sim_clock_epoch.strip()
    if epoch:
        return datetime.fromisoformat(epoch.replace("Z", "+00:00"))
    return datetime.now(UTC)


def get_offset_seconds(session: Session) -> int:
    row = session.get(SystemStateORM, CLOCK_OFFSET_KEY)
    if row is None:
        return 0
    data = json.loads(row.value_json)
    return int(data.get("offset_seconds", 0))


def sim_now(session: Session) -> datetime:
    offset = get_offset_seconds(session)
    return _base_now() + timedelta(seconds=offset)


def advance_clock(session: Session, *, days: int = 0, seconds: int = 0) -> datetime:
    current_offset = get_offset_seconds(session)
    new_offset = current_offset + days * 86400 + seconds
    payload = json.dumps({"offset_seconds": new_offset})
    row = session.get(SystemStateORM, CLOCK_OFFSET_KEY)
    if row is None:
        row = SystemStateORM(key=CLOCK_OFFSET_KEY, value_json=payload)
        session.add(row)
    else:
        row.value_json = payload
    session.flush()
    return _base_now() + timedelta(seconds=new_offset)
