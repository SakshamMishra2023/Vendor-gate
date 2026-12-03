"""Deterministic Indian IFSC, MICR branch lookup, and bank account plausibility validator."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.validators.reference import IFSCBranch, load_ifsc_index

IFSC_RE = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")
MICR_RE = re.compile(r"^[0-9]{9}$")


@dataclass(frozen=True)
class IFSCValidation:
    valid: bool
    normalized: str
    found_in_snapshot: bool = False
    branch: IFSCBranch | None = None
    reason: str = ""
    details: dict[str, Any] = field(default_factory=dict)


def validate_ifsc(raw: str) -> IFSCValidation:
    code = re.sub(r"\s+", "", raw.upper().strip())
    if len(code) != 11 or not IFSC_RE.match(code):
        return IFSCValidation(
            valid=False,
            normalized=code,
            reason="IFSC must be 11 characters: 4 letters, '0', and 6 alphanumerics",
        )
    index = load_ifsc_index()
    if not index:
        return IFSCValidation(
            valid=True,
            normalized=code,
            found_in_snapshot=False,
            reason="IFSC structure valid; offline branch snapshot unavailable",
        )
    branch = index.get(code)
    if branch is None:
        return IFSCValidation(
            valid=False,
            normalized=code,
            found_in_snapshot=False,
            reason=f"IFSC {code} not found in dated offline branch snapshot",
        )
    return IFSCValidation(
        valid=True,
        normalized=code,
        found_in_snapshot=True,
        branch=branch,
        reason="Valid IFSC and branch found in offline snapshot",
        details={
            "bank": branch.bank,
            "branch": branch.branch,
            "city": branch.city,
            "state": branch.state,
            "micr": branch.micr,
        },
    )


def validate_indian_account_plausibility(raw: str) -> tuple[bool, str]:
    digits = re.sub(r"[^0-9]", "", raw.strip())
    if 9 <= len(digits) <= 18:
        return True, f"Account number length ({len(digits)} digits) is plausible for India (no public checksum)"
    return False, f"Account number length ({len(digits)} digits) outside typical 9-18 digit range"


def check_micr_vs_branch(extracted_micr: str | None, branch: IFSCBranch | None) -> tuple[str, str]:
    """Compare cheque MICR against IFSC branch MICR; degrade cleanly if branch MICR missing."""
    if not extracted_micr:
        return "UNKNOWN", "MICR digits not extracted with high confidence"
    cleaned = re.sub(r"\s+", "", extracted_micr.strip())
    if not MICR_RE.match(cleaned):
        return "FAIL", f"MICR '{cleaned}' is not a valid 9-digit code"
    if branch is None or not branch.micr:
        return "PASS", "Cheque MICR is 9-digit structurally valid (branch snapshot lacks MICR for comparison)"
    if cleaned == branch.micr:
        return "PASS", f"Cheque MICR {cleaned} matches IFSC branch MICR"
    return "FAIL", f"Cheque MICR {cleaned} differs from IFSC branch MICR {branch.micr}"
