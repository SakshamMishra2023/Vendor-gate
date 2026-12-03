"""Deterministic German Handelsregister (commercial register) and legal-form validator."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.validators.reference import load_legal_form_variants

HR_RE = re.compile(r"^(?:Amtsgericht\s+[\wÄÖÜäöüß\-\s]+?\s+)?(HR[AB])\s*([0-9]{1,8})(?:\s*[A-Z]{0,4})?$", re.IGNORECASE)


@dataclass(frozen=True)
class CommercialRegDEValidation:
    valid: bool
    normalized: str
    register_type: str | None = None
    number: str | None = None
    reason: str = ""


def validate_commercial_reg_de(raw: str) -> CommercialRegDEValidation:
    cleaned = re.sub(r"\s+", " ", raw.strip())
    m = HR_RE.match(cleaned)
    if not m:
        return CommercialRegDEValidation(
            valid=False,
            normalized=cleaned,
            reason="German commercial register must include HRA or HRB followed by digits (optionally court)",
        )
    reg_type = m.group(1).upper()
    num = m.group(2)
    return CommercialRegDEValidation(
        valid=True,
        normalized=cleaned,
        register_type=reg_type,
        number=num,
        reason=f"Valid German commercial register {reg_type} {num}",
    )


def de_legal_form_matches_entity(legal_name: str, entity_type: str) -> bool:
    """Verify German legal-form suffix (GmbH, UG, AG, KG, OHG, e.K.) matches entity_type."""
    data = load_legal_form_variants()
    canon_map: dict[str, str] = data["canonical_map"]
    suffix_types: dict[str, list[str]] = data["suffix_entity_types"]
    lowered = re.sub(r"[,\s]+", " ", legal_name.lower().strip())
    for raw_suffix, canon in sorted(canon_map.items(), key=lambda kv: -len(kv[0])):
        if lowered.endswith(f" {raw_suffix}") or lowered == raw_suffix:
            allowed = suffix_types.get(canon, [])
            return entity_type.lower().strip() in allowed
    return False
