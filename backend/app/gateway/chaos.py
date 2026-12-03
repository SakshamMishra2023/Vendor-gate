"""DB-persisted chaos switch controlling simulated AI and registry outages."""

from __future__ import annotations

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.settings import get_settings
from app.models.orm import SystemStateORM

CHAOS_STATE_KEY = "chaos_config"


class ChaosState(BaseModel):
    all_ai_off: bool = False
    vision_off: bool = False
    judge_off: bool = False
    writer_off: bool = False
    registries_off: bool = False
    sanctions_unavailable: bool = False
    disabled_providers: list[str] = Field(default_factory=list)

    @classmethod
    def from_preset(cls, preset: str) -> ChaosState:
        p = preset.strip().lower()
        if p == "all_ai_off":
            return cls(all_ai_off=True, vision_off=True, judge_off=True, writer_off=True)
        if p == "vision_off":
            return cls(vision_off=True)
        if p == "judge_off":
            return cls(judge_off=True)
        if p == "writer_off":
            return cls(writer_off=True)
        if p == "registries_off":
            return cls(registries_off=True)
        return cls()


def get_chaos_state(session: Session) -> ChaosState:
    row = session.get(SystemStateORM, CHAOS_STATE_KEY)
    if row is None:
        return ChaosState.from_preset(get_settings().chaos_default)
    return ChaosState.model_validate_json(row.value_json)


def set_chaos_state(session: Session, state: ChaosState) -> ChaosState:
    payload = state.model_dump_json()
    row = session.get(SystemStateORM, CHAOS_STATE_KEY)
    if row is None:
        session.add(SystemStateORM(key=CHAOS_STATE_KEY, value_json=payload))
    else:
        row.value_json = payload
    session.commit()
    return state


def is_slot_blocked_by_chaos(chaos: ChaosState, slot_name: str) -> bool:
    if chaos.all_ai_off:
        return True
    if slot_name in {"V1", "Q1"} and chaos.vision_off:
        return True
    if slot_name == "T1" and chaos.judge_off:
        return True
    if slot_name == "W1" and chaos.writer_off:
        return True
    return False
