"""Local dated sanctions index screening (OFAC SDN, EU Consolidated, UN Consolidated, Seeded Fictional)."""

from __future__ import annotations

import csv
import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from functools import lru_cache

from rapidfuzz import fuzz

from app.core.settings import get_settings


@dataclass(frozen=True)
class SanctionEntry:
    entry_id: str
    name: str
    norm_name: str
    aliases: tuple[str, ...]
    identifiers: tuple[str, ...]
    source: str
    list_date: str


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", s.upper())).strip()


@dataclass
class SanctionsIndex:
    entries: list[SanctionEntry] = field(default_factory=list)
    by_identifier: dict[str, list[SanctionEntry]] = field(default_factory=dict)
    by_norm_name: dict[str, list[SanctionEntry]] = field(default_factory=dict)
    snapshot_dates: dict[str, str] = field(default_factory=dict)


@lru_cache(maxsize=1)
def load_sanctions_index() -> SanctionsIndex:
    data_dir = get_settings().resolve_path(get_settings().data_dir) / "reference" / "sanctions"
    idx = SanctionsIndex()

    def _add(entry: SanctionEntry) -> None:
        idx.entries.append(entry)
        idx.by_norm_name.setdefault(entry.norm_name, []).append(entry)
        for al in entry.aliases:
            nal = _norm(al)
            if nal:
                idx.by_norm_name.setdefault(nal, []).append(entry)
        for ident in entry.identifiers:
            clean_id = re.sub(r"[^A-Z0-9]", "", ident.upper())
            if clean_id:
                idx.by_identifier.setdefault(clean_id, []).append(entry)

    # 1. Seeded fictional entries (demo scenarios)
    fict_files = sorted((data_dir / "seeded_fictional").glob("seeded_fictional__*.json"))
    if fict_files:
        payload = json.loads(fict_files[-1].read_text(encoding="utf-8"))
        idx.snapshot_dates["seeded_fictional"] = payload.get("metadata", {}).get("date", "2026-11-30")
        for item in payload.get("entries", []):
            ids = tuple(str(i.get("value", "")) for i in item.get("identifiers", []) if i.get("value"))
            _add(
                SanctionEntry(
                    entry_id=str(item["id"]),
                    name=str(item["name"]),
                    norm_name=_norm(str(item["name"])),
                    aliases=tuple(str(a) for a in item.get("aliases", [])),
                    identifiers=ids,
                    source="seeded_fictional",
                    list_date=str(item.get("list_date", "2026-11-30")),
                )
            )

    # 2. OFAC SDN CSV
    sdn_path = data_dir / "ofac_sdn" / "sdn.csv"
    if sdn_path.exists():
        idx.snapshot_dates["ofac_sdn"] = "2026-11-30"
        with sdn_path.open("r", encoding="utf-8", errors="ignore") as f:
            for row in csv.reader(f):
                if len(row) < 2:
                    continue
                ent_id, raw_name = row[0].strip(), row[1].strip().strip('"')
                if not raw_name or raw_name == "-0-":
                    continue
                _add(
                    SanctionEntry(
                        entry_id=f"OFAC-{ent_id}",
                        name=raw_name,
                        norm_name=_norm(raw_name),
                        aliases=(),
                        identifiers=(),
                        source="ofac_sdn",
                        list_date="2026-11-30",
                    )
                )

    # 3. EU Consolidated CSV (semicolon separated)
    eu_files = sorted((data_dir / "eu_consolidated").glob("*.csv"))
    if eu_files:
        idx.snapshot_dates["eu_consolidated"] = "2026-11-27"
        seen_eu: set[str] = set()
        with eu_files[-1].open("r", encoding="utf-8", errors="ignore") as f:
            eu_reader = csv.DictReader(f, delimiter=";")
            for eu_row in eu_reader:
                lid = (eu_row.get("Entity_logical_id") or "").strip()
                whole = (eu_row.get("Naal_wholename") or "").strip()
                id_num = (eu_row.get("Iden_number") or "").strip()
                if not whole or lid in seen_eu:
                    continue
                seen_eu.add(lid)
                _add(
                    SanctionEntry(
                        entry_id=f"EU-{lid}",
                        name=whole,
                        norm_name=_norm(whole),
                        aliases=(),
                        identifiers=(id_num,) if id_num else (),
                        source="eu_consolidated",
                        list_date="2026-11-27",
                    )
                )

    # 4. UN Consolidated XML
    un_files = sorted((data_dir / "un_consolidated").glob("*.xml"))
    if un_files:
        idx.snapshot_dates["un_consolidated"] = "2026-11-30"
        try:
            tree = ET.parse(un_files[-1])
            root = tree.getroot()
            for tag_name in ("INDIVIDUAL", "ENTITY"):
                for node in root.findall(f".//{tag_name}"):
                    ref_num = (node.findtext("REFERENCE_NUMBER") or "").strip()
                    parts = [
                        (node.findtext("FIRST_NAME") or "").strip(),
                        (node.findtext("SECOND_NAME") or "").strip(),
                        (node.findtext("THIRD_NAME") or "").strip(),
                    ]
                    full = " ".join(p for p in parts if p).strip()
                    if not full:
                        continue
                    _add(
                        SanctionEntry(
                            entry_id=f"UN-{ref_num or len(idx.entries)}",
                            name=full,
                            norm_name=_norm(full),
                            aliases=(),
                            identifiers=(),
                            source="un_consolidated",
                            list_date="2026-11-30",
                        )
                    )
        except ET.ParseError:
            pass

    return idx


@dataclass
class SanctionsHit:
    match_type: str  # "EXACT" | "FUZZY"
    score: float
    entry: SanctionEntry
    matched_on: str


def screen_sanctions(
    *,
    names: list[str],
    identifiers: list[str],
    index: SanctionsIndex | None = None,
) -> list[SanctionsHit]:
    idx = index or load_sanctions_index()
    hits: list[SanctionsHit] = []

    norm_names = [_norm(n) for n in names if n and n.strip()]
    clean_ids = [re.sub(r"[^A-Z0-9]", "", i.upper()) for i in identifiers if i and i.strip()]

    # 1. Exact identifier + name match (BLOCK only when confirmed)
    for cid in clean_ids:
        for ent in idx.by_identifier.get(cid, []):
            # Require at least partial name overlap or exact seeded identifier match
            if any(fuzz.token_set_ratio(nn, ent.norm_name) >= 70 for nn in norm_names):
                hits.append(SanctionsHit(match_type="EXACT", score=1.0, entry=ent, matched_on=f"identifier+name:{ent.source}"))

    if hits:
        return hits

    # 2. Exact full normalized name match on high-precision seeded or exact token match -> fuzzy/exact check
    for nn in norm_names:
        for ent in idx.by_norm_name.get(nn, []):
            if ent.source == "seeded_fictional" and not ent.identifiers:
                hits.append(SanctionsHit(match_type="EXACT", score=1.0, entry=ent, matched_on=f"name:{ent.source}"))
            else:
                hits.append(SanctionsHit(match_type="FUZZY", score=0.96, entry=ent, matched_on=f"exact_name:{ent.source}"))

    if hits:
        return hits

    # 3. Fuzzy scan (length-pruned for speed across ~30k entries)
    for nn in norm_names:
        if len(nn) < 5:
            continue
        nn_tokens = set(nn.split())
        for ent in idx.entries:
            if abs(len(nn) - len(ent.norm_name)) > max(8, int(len(nn) * 0.45)):
                continue
            ent_tokens = set(ent.norm_name.split())
            if not (nn_tokens & ent_tokens):
                continue
            score = fuzz.token_sort_ratio(nn, ent.norm_name) / 100.0
            if score >= 0.88:
                hits.append(SanctionsHit(match_type="FUZZY", score=round(score, 3), entry=ent, matched_on=f"fuzzy_name:{ent.source}"))
                if len(hits) >= 5:
                    return hits

    return hits
