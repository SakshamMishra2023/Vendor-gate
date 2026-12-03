"""Stage protocol and shared RunContext."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, ClassVar, Protocol

from sqlalchemy.orm import Session

from app.models.contracts import CheckResult, Finding, LLMMode, StageResult

EmitFn = Callable[[str, dict[str, Any], int | None], Awaitable[None]]


@dataclass
class RunContext:
    """Mutable per-run execution context backed by DB persistence."""

    run_id: str
    case_id: str
    submission_id: str
    mode: LLMMode
    session: Session
    state: dict[str, Any] = field(default_factory=dict)
    checks: list[CheckResult] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    gateway: Any = None


class Stage(Protocol):
    name: str
    reads: ClassVar[set[str]]
    writes: ClassVar[set[str]]

    async def run(self, ctx: RunContext, emit: EmitFn) -> StageResult: ...
