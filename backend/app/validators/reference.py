"""Cached loaders for local dated reference tables under DATA_DIR."""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core.settings import get_settings


@dataclass(frozen=True)
class IFSCBranch:
    ifsc: str
    bank: str
    branch: str
    city: str
    state: str
    address: str
    micr: str | None


def _latest_matching(folder: Path, pattern: str) -> Path:
    matches = sorted(folder.glob(pattern))
    if not matches:
        raise FileNotFoundError(f"No reference file matching {pattern} in {folder}")
    return matches[-1]


@lru_cache(maxsize=1)
def load_gst_state_codes() -> dict[str, dict[str, Any]]:
    data_dir = get_settings().resolve_path(get_settings().data_dir)
    path = _latest_matching(data_dir / "reference" / "india" / "gst_state_codes", "gst_state_codes__*.json")
    return json.loads(path.read_text(encoding="utf-8"))["codes"]


@lru_cache(maxsize=1)
def load_pan_holder_types() -> dict[str, dict[str, Any]]:
    data_dir = get_settings().resolve_path(get_settings().data_dir)
    path = _latest_matching(data_dir / "reference" / "india" / "pan_holder_types", "pan_holder_types__*.json")
    return json.loads(path.read_text(encoding="utf-8"))["holder_types"]


@lru_cache(maxsize=1)
def load_pin_to_state() -> dict[str, dict[str, str]]:
    data_dir = get_settings().resolve_path(get_settings().data_dir)
    path = _latest_matching(data_dir / "reference" / "india" / "pin_to_state", "pin_to_state__*.csv")
    out: dict[str, dict[str, str]] = {}
    with path.open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            out[row["pin_prefix"].strip()] = row
    return out


@lru_cache(maxsize=1)
def load_ifsc_index() -> dict[str, IFSCBranch]:
    data_dir = get_settings().resolve_path(get_settings().data_dir)
    path = data_dir / "reference" / "ifsc" / "IFSC.csv"
    if not path.exists():
        return {}
    index: dict[str, IFSCBranch] = {}
    with path.open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            code = (row.get("IFSC") or "").strip().upper()
            if not code:
                continue
            micr_raw = (row.get("MICR") or "").strip()
            index[code] = IFSCBranch(
                ifsc=code,
                bank=(row.get("BANK") or "").strip(),
                branch=(row.get("BRANCH") or "").strip(),
                city=(row.get("CITY") or "").strip(),
                state=(row.get("STATE") or "").strip(),
                address=(row.get("ADDRESS") or "").strip(),
                micr=micr_raw if micr_raw else None,
            )
    return index


@lru_cache(maxsize=1)
def load_iban_registry() -> dict[str, int]:
    data_dir = get_settings().resolve_path(get_settings().data_dir)
    path = _latest_matching(data_dir / "reference" / "iban_registry", "iban_registry__*.json")
    raw = json.loads(path.read_text(encoding="utf-8"))["countries"]
    return {cc: int(info["length"]) for cc, info in raw.items()}


@lru_cache(maxsize=1)
def load_ein_prefixes() -> set[str]:
    data_dir = get_settings().resolve_path(get_settings().data_dir)
    path = _latest_matching(data_dir / "reference" / "us" / "ein_prefixes", "ein_prefixes__*.json")
    return set(json.loads(path.read_text(encoding="utf-8"))["valid_prefixes"])


@lru_cache(maxsize=1)
def load_countries() -> dict[str, dict[str, Any]]:
    data_dir = get_settings().resolve_path(get_settings().data_dir)
    path = _latest_matching(data_dir / "reference" / "countries", "countries__*.json")
    return json.loads(path.read_text(encoding="utf-8"))["countries"]


@lru_cache(maxsize=1)
def load_legal_form_variants() -> dict[str, Any]:
    data_dir = get_settings().resolve_path(get_settings().data_dir)
    path = _latest_matching(data_dir / "reference" / "legal_forms", "legal_form_variants__*.json")
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def load_free_mail_domains() -> set[str]:
    data_dir = get_settings().resolve_path(get_settings().data_dir)
    path = _latest_matching(data_dir / "reference" / "email_domains" / "free_mail", "free_mail__*.txt")
    return {line.strip().lower() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()}
