"""Deterministic Indian CIN (Corporate Identity Number) validator."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.validators.reference import load_gst_state_codes

CIN_RE = re.compile(r"^([LU])([0-9]{5})([A-Z]{2})([0-9]{4})(PTC|PLC|OPC|NPL|FLC|GOI|SGC|ULT|GAP|LLC)([0-9]{6})$")


@dataclass(frozen=True)
class CINValidation:
    valid: bool
    normalized: str
    listing_status: str | None = None
    industry_code: str | None = None
    state_code: str | None = None
    year: int | None = None
    ownership_type: str | None = None
    reason: str = ""
    details: dict[str, Any] = field(default_factory=dict)


def _valid_cin_states() -> set[str]:
    codes = load_gst_state_codes()
    return {str(v["cin_code"]) for v in codes.values() if v.get("cin_code")}


def validate_cin(raw: str) -> CINValidation:
    cin = re.sub(r"\s+", "", raw.upper().strip())
    if len(cin) != 21:
        return CINValidation(valid=False, normalized=cin, reason="CIN must be exactly 21 characters")
    m = CIN_RE.match(cin)
    if not m:
        return CINValidation(valid=False, normalized=cin, reason="CIN fails 21-character MCA structure")
    listing, ind, st, year_str, ownership, _seq = m.groups()
    if st not in _valid_cin_states():
        return CINValidation(
            valid=False,
            normalized=cin,
            state_code=st,
            reason=f"Unknown MCA state code in CIN: {st}",
        )
    year = int(year_str)
    if year < 1850 or year > 2030:
        return CINValidation(
            valid=False,
            normalized=cin,
            year=year,
            reason=f"Implausible incorporation year in CIN: {year}",
        )
    return CINValidation(
        valid=True,
        normalized=cin,
        listing_status=listing,
        industry_code=ind,
        state_code=st,
        year=year,
        ownership_type=ownership,
        reason="Valid 21-character CIN structure, MCA state code, and year",
        details={"listing": "Listed" if listing == "L" else "Unlisted"},
    )
