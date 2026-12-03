"""Layout-agnostic token scanner that extracts checksum-verified identifiers from any text."""

from __future__ import annotations

import re

from app.validators.aba import validate_aba
from app.validators.bic import validate_bic
from app.validators.cin import validate_cin
from app.validators.ein import validate_ein
from app.validators.gstin import validate_gstin
from app.validators.iban import validate_iban
from app.validators.ifsc import validate_ifsc
from app.validators.pan import validate_pan
from app.validators.vat_de import validate_de_vat


def scan_verified_tokens(text: str) -> dict[str, list[str]]:
    """Scan free text for identifiers that pass deterministic structure + checksum checks."""
    upper = text.upper()
    found: dict[str, list[str]] = {
        "GSTIN": [],
        "PAN": [],
        "CIN": [],
        "IFSC": [],
        "IBAN": [],
        "BIC": [],
        "DE_VAT": [],
        "EIN": [],
        "ABA": [],
    }

    for cand in re.findall(r"\b[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b", upper):
        if validate_gstin(cand).valid and cand not in found["GSTIN"]:
            found["GSTIN"].append(cand)

    for cand in re.findall(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b", upper):
        # Skip PANs that are only substrings inside already-matched GSTINs unless also standalone
        if validate_pan(cand).valid and cand not in found["PAN"]:
            # Check if cand only appeared inside a GSTIN token
            standalone = re.search(rf"(?<![0-9A-Z]){cand}(?![0-9A-Z])", upper)
            if standalone:
                found["PAN"].append(cand)

    for cand in re.findall(r"\b[LU][0-9]{5}[A-Z]{2}[0-9]{4}[A-Z]{3}[0-9]{6}\b", upper):
        if validate_cin(cand).valid and cand not in found["CIN"]:
            found["CIN"].append(cand)

    for cand in re.findall(r"\b[A-Z]{4}0[A-Z0-9]{6}\b", upper):
        if validate_ifsc(cand).valid and cand not in found["IFSC"]:
            found["IFSC"].append(cand)

    for cand in re.findall(r"\b[A-Z]{2}[0-9]{2}(?:[ \t]?[A-Z0-9]){10,30}\b", upper):
        compact = re.sub(r"[ \t]+", "", cand)
        if validate_iban(compact).valid and compact not in found["IBAN"]:
            found["IBAN"].append(compact)

    for cand in re.findall(r"(?:BIC|SWIFT)\s*[:#\-]?\s*([A-Z]{4}[A-Z]{2}[A-Z0-9]{2}(?:[A-Z0-9]{3})?)\b", upper):
        if validate_bic(cand).valid and cand not in found["BIC"]:
            found["BIC"].append(cand)

    for cand in re.findall(r"\bDE[1-9][0-9]{8}\b", upper):
        if validate_de_vat(cand).valid and cand not in found["DE_VAT"]:
            found["DE_VAT"].append(cand)

    for cand in re.findall(r"\b[0-9]{2}-[0-9]{7}\b", upper):
        if validate_ein(cand).valid and cand not in found["EIN"]:
            found["EIN"].append(cand)

    for cand in re.findall(r"(?:ABA|ROUTING(?:\s+NO\.?)?)\s*[:#\-]?\s*([0-9]{9})\b", upper):
        if validate_aba(cand).valid and cand not in found["ABA"]:
            found["ABA"].append(cand)

    return {k: v for k, v in found.items() if v}
