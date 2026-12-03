"""Deterministic IBAN validator (country-specific length from registry + mod-97 == 1)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.validators.reference import load_iban_registry

IBAN_RE = re.compile(r"^[A-Z]{2}[0-9]{2}[A-Z0-9]+$")


@dataclass(frozen=True)
class IBANValidation:
    valid: bool
    normalized: str
    country: str | None = None
    embedded_bank_code: str | None = None
    reason: str = ""
    details: dict[str, Any] = field(default_factory=dict)


def validate_iban(raw: str) -> IBANValidation:
    iban = re.sub(r"\s+", "", raw.upper().strip())
    if len(iban) < 5 or not IBAN_RE.match(iban):
        return IBANValidation(valid=False, normalized=iban, reason="IBAN fails basic country + check-digit format")
    country = iban[:2]
    registry = load_iban_registry()
    expected_len = registry.get(country)
    if expected_len is None:
        return IBANValidation(
            valid=False,
            normalized=iban,
            country=country,
            reason=f"Unknown IBAN country code: {country}",
        )
    if len(iban) != expected_len:
        return IBANValidation(
            valid=False,
            normalized=iban,
            country=country,
            reason=f"IBAN length for {country} must be {expected_len}, got {len(iban)}",
        )
    rearranged = iban[4:] + iban[:4]
    numeric = "".join(str(ord(ch) - 55) if ch.isalpha() else ch for ch in rearranged)
    if int(numeric) % 97 != 1:
        return IBANValidation(
            valid=False,
            normalized=iban,
            country=country,
            reason="IBAN mod-97 checksum failed",
        )
    bank_code = iban[4:12] if country == "DE" else iban[4:8]
    return IBANValidation(
        valid=True,
        normalized=iban,
        country=country,
        embedded_bank_code=bank_code,
        reason=f"Valid {country} IBAN length ({expected_len}) and mod-97 checksum",
        details={"expected_length": expected_len},
    )
