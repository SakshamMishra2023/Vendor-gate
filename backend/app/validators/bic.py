"""Deterministic SWIFT / BIC validator (8 or 11 chars + IBAN country cross-check)."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.validators.reference import load_countries

BIC_RE = re.compile(r"^[A-Z]{4}([A-Z]{2})[A-Z0-9]{2}([A-Z0-9]{3})?$")


@dataclass(frozen=True)
class BICValidation:
    valid: bool
    normalized: str
    country: str | None = None
    reason: str = ""


def validate_bic(raw: str) -> BICValidation:
    bic = re.sub(r"\s+", "", raw.upper().strip())
    m = BIC_RE.match(bic)
    if not m:
        return BICValidation(valid=False, normalized=bic, reason="BIC must be 8 or 11 characters (AAAA CC LL [BBB])")
    country = m.group(1)
    countries = load_countries()
    if country not in countries:
        return BICValidation(valid=False, normalized=bic, country=country, reason=f"Unknown BIC country code: {country}")
    return BICValidation(valid=True, normalized=bic, country=country, reason="Valid BIC structure and country code")
