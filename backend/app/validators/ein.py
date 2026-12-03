"""Deterministic US EIN validator (NN-NNNNNNN format + IRS valid 2-digit prefix check)."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.validators.reference import load_ein_prefixes

EIN_RE = re.compile(r"^([0-9]{2})-?([0-9]{7})$")


@dataclass(frozen=True)
class EINValidation:
    valid: bool
    normalized: str
    prefix: str | None = None
    reason: str = ""


def validate_ein(raw: str) -> EINValidation:
    cleaned = raw.strip()
    m = EIN_RE.match(cleaned)
    if not m:
        return EINValidation(valid=False, normalized=cleaned, reason="EIN must match NN-NNNNNNN (9 digits)")
    prefix, suffix = m.groups()
    normalized = f"{prefix}-{suffix}"
    valid_prefixes = load_ein_prefixes()
    if prefix not in valid_prefixes:
        return EINValidation(
            valid=False,
            normalized=normalized,
            prefix=prefix,
            reason=f"Invalid IRS EIN campus prefix: {prefix}",
        )
    return EINValidation(valid=True, normalized=normalized, prefix=prefix, reason="Valid EIN format and IRS prefix")
