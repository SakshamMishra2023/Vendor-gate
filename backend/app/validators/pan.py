"""Deterministic Indian PAN validator (structure, 4th-char holder type, 5th-char surname/entity initial).

Honest limitation (Appendix A): the 10th check letter algorithm is not publicly documented,
so only structure, holder type, and 5th-character initial consistency are validated.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.validators.reference import load_pan_holder_types

PAN_RE = re.compile(r"^[A-Z]{3}[ABCFGHLJPT][A-Z](?!0000)[0-9]{4}[A-Z]$")


@dataclass(frozen=True)
class PANValidation:
    valid: bool
    normalized: str
    holder_type: str | None = None
    fifth_char: str | None = None
    reason: str = ""
    details: dict[str, Any] = field(default_factory=dict)


def validate_pan(raw: str) -> PANValidation:
    pan = re.sub(r"\s+", "", raw.upper().strip())
    if len(pan) != 10:
        return PANValidation(valid=False, normalized=pan, reason="PAN must be exactly 10 characters")
    if not PAN_RE.match(pan):
        return PANValidation(
            valid=False,
            normalized=pan,
            reason="PAN fails structure AAAAA9999A or 4th-character holder code",
        )
    holder_types = load_pan_holder_types()
    holder_code = pan[3]
    if holder_code not in holder_types:
        return PANValidation(valid=False, normalized=pan, reason=f"Unknown PAN holder code: {holder_code}")
    return PANValidation(
        valid=True,
        normalized=pan,
        holder_type=holder_code,
        fifth_char=pan[4],
        reason="Valid PAN structure (note: 10th check letter algorithm is not public)",
        details={
            "holder_label": holder_types[holder_code]["label"],
            "compatible_entity_types": holder_types[holder_code]["compatible_entity_types"],
            "honest_limitation": "Final check letter algorithm is not public; structure only",
        },
    )


def pan_holder_matches_entity(holder_code: str, entity_type: str) -> bool:
    holder_types = load_pan_holder_types()
    entry = holder_types.get(holder_code.upper())
    if not entry:
        return False
    return entity_type.lower().strip() in entry["compatible_entity_types"]


def pan_fifth_char_matches_name(pan: str, legal_name: str, holder_code: str) -> bool:
    """For non-individuals, 5th char matches 1st char of entity name; for individuals, surname initial."""
    cleaned = re.sub(r"[^A-Za-z\s]", " ", legal_name.upper()).strip()
    tokens = [t for t in cleaned.split() if t]
    if not tokens or len(pan) < 5:
        return False
    fifth = pan[4].upper()
    if holder_code.upper() == "P":
        # Individual: usually surname initial (last token), allow first token as soft fallback
        return fifth in {tokens[-1][0], tokens[0][0]}
    return fifth == tokens[0][0]
