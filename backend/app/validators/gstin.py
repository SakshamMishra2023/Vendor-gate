"""Deterministic GSTIN validator (structure, state code, base-36 weighted check digit, embedded PAN)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.validators.reference import load_gst_state_codes

GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
BASE36_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


@dataclass(frozen=True)
class GSTINValidation:
    valid: bool
    normalized: str
    state_code: str | None = None
    embedded_pan: str | None = None
    pan_holder_type: str | None = None
    reason: str = ""
    details: dict[str, Any] = field(default_factory=dict)


def calc_gstin_check_char(prefix14: str) -> str:
    """Compute the 15th GSTIN check character using the base-36 weighted Luhn method."""
    factor = 2
    total = 0
    for ch in reversed(prefix14):
        code_point = BASE36_ALPHABET.index(ch)
        addend = factor * code_point
        factor = 1 if factor == 2 else 2
        addend = (addend // 36) + (addend % 36)
        total += addend
    check_idx = (36 - (total % 36)) % 36
    return BASE36_ALPHABET[check_idx]


def validate_gstin(raw: str) -> GSTINValidation:
    gstin = re.sub(r"\s+", "", raw.upper().strip())
    if len(gstin) != 15:
        return GSTINValidation(valid=False, normalized=gstin, reason="GSTIN must be exactly 15 characters")
    if not GSTIN_RE.match(gstin):
        return GSTINValidation(valid=False, normalized=gstin, reason="GSTIN fails structural pattern")
    state_code = gstin[:2]
    states = load_gst_state_codes()
    if state_code not in states:
        return GSTINValidation(
            valid=False,
            normalized=gstin,
            state_code=state_code,
            reason=f"Invalid GST state code: {state_code}",
        )
    expected_check = calc_gstin_check_char(gstin[:14])
    if gstin[14] != expected_check:
        return GSTINValidation(
            valid=False,
            normalized=gstin,
            state_code=state_code,
            embedded_pan=gstin[2:12],
            reason=f"GSTIN check character mismatch (expected {expected_check}, got {gstin[14]})",
            details={"expected_check": expected_check, "actual_check": gstin[14]},
        )
    embedded_pan = gstin[2:12]
    return GSTINValidation(
        valid=True,
        normalized=gstin,
        state_code=state_code,
        embedded_pan=embedded_pan,
        pan_holder_type=embedded_pan[3],
        reason="Valid GSTIN structure, state code, and base-36 check character",
        details={"state_name": states[state_code]["name"], "cin_state": states[state_code]["cin_code"]},
    )


def edit_distance_one(a: str, b: str) -> int:
    """Bounded Levenshtein distance helper for diagnosing EC3 1-char PAN typos."""
    if a == b:
        return 0
    if len(a) != len(b):
        return abs(len(a) - len(b)) + sum(x != y for x, y in zip(a, b))
    return sum(x != y for x, y in zip(a, b))
