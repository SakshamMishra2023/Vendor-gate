"""Deterministic German VAT ID (USt-IdNr) validator: 'DE' + 9 digits with ISO 7064 mod 11,10 check digit."""

from __future__ import annotations

import re
from dataclasses import dataclass

DE_VAT_RE = re.compile(r"^DE([1-9][0-9]{8})$")


@dataclass(frozen=True)
class GermanVATValidation:
    valid: bool
    normalized: str
    reason: str = ""


def _iso7064_mod_11_10_valid(digits9: str) -> bool:
    product = 10
    for ch in digits9[:8]:
        s = (int(ch) + product) % 10
        if s == 0:
            s = 10
        product = (2 * s) % 11
    check = (11 - product) % 10
    return check == int(digits9[8])


def validate_de_vat(raw: str) -> GermanVATValidation:
    vat = re.sub(r"\s+", "", raw.upper().strip())
    m = DE_VAT_RE.match(vat)
    if not m:
        return GermanVATValidation(
            valid=False,
            normalized=vat,
            reason="German VAT ID must be 'DE' followed by 9 digits (first digit non-zero)",
        )
    digits = m.group(1)
    if not _iso7064_mod_11_10_valid(digits):
        return GermanVATValidation(
            valid=False,
            normalized=vat,
            reason="German VAT ID failed ISO 7064 mod 11,10 check digit",
        )
    return GermanVATValidation(valid=True, normalized=vat, reason="Valid German VAT ID format and ISO 7064 checksum")
