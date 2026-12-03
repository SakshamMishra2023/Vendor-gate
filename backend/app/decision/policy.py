"""Schema-validated YAML policy pack loader and selector."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from app.models.contracts import DisclosureClass, FindingClass


class AppliesTo(BaseModel):
    country: str
    entity_types: list[str] = Field(default_factory=list)
    paying_entities: list[str] = Field(default_factory=list)


class NameMatchParams(BaseModel):
    exact_min: float = 0.93
    judge_band: tuple[float, float] = (0.82, 0.93)
    reject_below: float = 0.60


class PolicyParameters(BaseModel):
    bank_document_max_age_days: int = 90
    register_extract_max_age_days: int = 180
    spend_threshold_good_standing_usd: float = 100000.0
    name_match: NameMatchParams = Field(default_factory=NameMatchParams)
    third_party_payee_class: FindingClass = "HOLD"
    graph_block_reasons: list[str] = Field(default_factory=lambda: ["FORGED_DOCUMENTS", "SANCTIONS"])


class PolicyPack(BaseModel):
    policy_id: str
    version: str
    applies_to: AppliesTo
    required_fields: list[str] = Field(default_factory=list)
    required_documents: list[str] = Field(default_factory=list)
    optional_documents: list[str] = Field(default_factory=list)
    conditional_documents: dict[str, str] = Field(default_factory=dict)
    parameters: PolicyParameters = Field(default_factory=PolicyParameters)
    unknown_policy: dict[str, str] = Field(default_factory=dict)
    locked_rules: list[str] = Field(default_factory=lambda: ["R-INT-001", "R-INT-003"])
    disclosure_overrides: dict[str, DisclosureClass] = Field(default_factory=dict)
    sha256: str = ""
    raw_yaml: str = ""


class PolicyStore:
    """Loads and validates all YAML policy packs at boot."""

    def __init__(self, policy_dir: Path) -> None:
        self.policy_dir = policy_dir
        self.packs: list[PolicyPack] = []
        self._load_all()

    def _load_all(self) -> None:
        if not self.policy_dir.exists():
            return
        for path in sorted(self.policy_dir.glob("*.yaml")):
            raw = path.read_text(encoding="utf-8")
            data: dict[str, Any] = yaml.safe_load(raw)
            digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
            pack = PolicyPack(**data, sha256=digest, raw_yaml=raw)
            self.packs.append(pack)

    def select(self, *, country: str, entity_type: str, paying_entity: str = "") -> PolicyPack:
        cc = country.upper().strip()
        et = entity_type.lower().strip()
        pe = paying_entity.lower().strip()

        candidates = [p for p in self.packs if p.applies_to.country.upper() == cc]
        if not candidates:
            raise KeyError(f"No policy pack configured for country={cc}")

        for p in candidates:
            types = [t.lower() for t in p.applies_to.entity_types]
            pes = [x.lower() for x in p.applies_to.paying_entities]
            if et in types and (not pes or pe in pes):
                return p
        for p in candidates:
            if et in [t.lower() for t in p.applies_to.entity_types]:
                return p
        return candidates[0]
