"""Deterministic US ABA routing number validator (9 digits, 3-7-1 weighted checksum)."""

from __future__ import annotations

import re
from dataclasses import dataclass

ABA_RE = re.compile(r"^[0-9]{9}$")


@dataclass(frozen=True)
class ABAValidation:
    valid: bool
    normalized: str
    reason: str = ""


def validate_aba(raw: str) -> ABAValidation:
    digits = re.sub(r"[\s-]", "", raw.strip())
    if not ABA_RE.match(digits):
        return ABAValidation(valid=False, normalized=digits, reason="ABA routing number must be exactly 9 digits")
    weights = (3, 7, 1, 3, 7, 1, 3, 7, 1)
    total = sum(int(d) * w for d, w in zip(digits, weights))
    if total % 10 != 0:
        return ABAValidation(
            valid=False,
            normalized=digits,
            reason=f"ABA 3-7-1 weighted checksum failed (sum mod 10 = {total % 10}, expected 0)",
        )
    # Also check standard Federal Reserve routing prefix range (01-12, 21-32, 61-72, 80)
    prefix = int(digits[:2])
    valid_prefix = (1 <= prefix <= 12) or (21 <= prefix <= 32) or (61 <= prefix <= 72) or prefix == 80
    if not valid_prefix:
        return ABAValidation(
            valid=False,
            normalized=digits,
            reason=f"ABA Federal Reserve prefix {digits[:2]} is outside valid routing ranges",
        )
    return ABAValidation(valid=True, normalized=digits, reason="Valid 9-digit ABA routing number and checksum")
