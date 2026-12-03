"""@rule decorator and central RuleRegistry (contracts-first)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.models.contracts import CheckResult, DisclosureClass, FindingClass


@dataclass
class RuleContext:
    """Inputs supplied to a deterministic or hybrid rule function."""

    case_id: str
    submission: dict[str, Any]
    extracted: dict[str, Any] = field(default_factory=dict)
    policy_params: dict[str, Any] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)


RuleFn = Callable[[RuleContext], CheckResult]


@dataclass(frozen=True)
class RuleSpec:
    id: str
    stage: str
    jurisdictions: list[str]
    plain: str
    on_fail: FindingClass
    disclosure: DisclosureClass
    required: bool
    ai_dependent: bool
    fn: RuleFn


class RuleRegistry:
    def __init__(self) -> None:
        self._rules: dict[str, RuleSpec] = {}

    def register(self, spec: RuleSpec) -> None:
        if spec.id in self._rules:
            raise ValueError(f"Duplicate rule id registered: {spec.id}")
        self._rules[spec.id] = spec

    def get(self, rule_id: str) -> RuleSpec:
        return self._rules[rule_id]

    def all(self) -> list[RuleSpec]:
        return [self._rules[k] for k in sorted(self._rules.keys())]

    def for_stage(self, stage: str, jurisdiction: str | None = None) -> list[RuleSpec]:
        out: list[RuleSpec] = []
        for spec in self.all():
            if spec.stage != stage:
                continue
            if jurisdiction is None or "ALL" in spec.jurisdictions or jurisdiction in spec.jurisdictions:
                out.append(spec)
        return out


REGISTRY = RuleRegistry()


def rule(
    *,
    id: str,
    stage: str,
    jurisdictions: list[str],
    plain: str,
    on_fail: FindingClass,
    disclosure: DisclosureClass,
    required: bool = True,
    ai_dependent: bool = False,
) -> Callable[[RuleFn], RuleFn]:
    """Register a rule function with its metadata for execution and the Rulebook UI."""

    def decorator(fn: RuleFn) -> RuleFn:
        REGISTRY.register(
            RuleSpec(
                id=id,
                stage=stage,
                jurisdictions=jurisdictions,
                plain=plain,
                on_fail=on_fail,
                disclosure=disclosure,
                required=required,
                ai_dependent=ai_dependent,
                fn=fn,
            )
        )
        return fn

    return decorator
