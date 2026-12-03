"""Entity-type-aware name normalization, suffix canonicalization, similarity scoring, and T1 borderline judge."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from pydantic import BaseModel
from rapidfuzz import fuzz
from rapidfuzz.distance import JaroWinkler

from app.extraction.embedder import get_local_embedder
from app.gateway.router import GatewayUnavailableError, LLMGateway
from app.gateway.slots import Slot
from app.models.contracts import LLMInputs
from app.validators.reference import load_legal_form_variants

GERMAN_TRANSLIT = str.maketrans(
    {
        "ä": "ae",
        "ö": "oe",
        "ü": "ue",
        "ß": "ss",
        "Ä": "ae",
        "Ö": "oe",
        "Ü": "ue",
    }
)


class T1NameJudgment(BaseModel):
    same_entity: bool
    relationship: str
    rule_cited: str


@dataclass(frozen=True)
class NameComparison:
    score: float
    canonical_a: str
    canonical_b: str
    core_a: str
    core_b: str
    method: str


def normalize_company_name(raw: str) -> tuple[str, str]:
    """Return (canonical_full, core_without_legal_suffix)."""
    text = raw.strip().translate(GERMAN_TRANSLIT)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.lower()
    text = re.sub(r"&", " and ", text)
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()

    variants = load_legal_form_variants()["canonical_map"]
    # Normalize keys similarly so 'pvt. ltd.' matches 'pvt ltd'
    norm_variants: list[tuple[str, str]] = []
    for k, canon in variants.items():
        nk = re.sub(r"[^\w\s]", " ", k.translate(GERMAN_TRANSLIT).lower())
        nk = re.sub(r"\s+", " ", nk).strip()
        norm_variants.append((nk, canon))
    norm_variants.sort(key=lambda kv: -len(kv[0]))

    core = text
    canon_suffix = ""
    for suffix, canon in norm_variants:
        if core.endswith(f" {suffix}"):
            core = core[: -(len(suffix) + 1)].strip()
            canon_suffix = canon
            break
        if core == suffix:
            core = ""
            canon_suffix = canon
            break

    canonical = f"{core} {canon_suffix}".strip() if canon_suffix else core
    return canonical, core


def score_company_names(a: str, b: str, *, use_embedder: bool = False) -> NameComparison:
    canon_a, core_a = normalize_company_name(a)
    canon_b, core_b = normalize_company_name(b)

    if not canon_a or not canon_b:
        return NameComparison(0.0, canon_a, canon_b, core_a, core_b, "empty")

    if canon_a == canon_b or (core_a and core_a == core_b):
        return NameComparison(1.0, canon_a, canon_b, core_a, core_b, "exact_canonical")

    tsort = fuzz.token_sort_ratio(core_a or canon_a, core_b or canon_b) / 100.0
    jw = JaroWinkler.similarity(core_a or canon_a, core_b or canon_b)
    toks_a = set((core_a or canon_a).split())
    toks_b = set((core_b or canon_b).split())
    jacc = len(toks_a & toks_b) / max(1, len(toks_a | toks_b))

    lexical = 0.45 * tsort + 0.35 * jw + 0.20 * jacc
    method = "lexical"

    if use_embedder:
        emb = get_local_embedder()
        if emb is not None:
            sim = emb.similarity(canon_a, canon_b)
            lexical = 0.70 * lexical + 0.30 * max(0.0, sim)
            method = "lexical+embedder"

    return NameComparison(round(lexical, 4), canon_a, canon_b, core_a, core_b, method)


async def judge_borderline_names(
    gateway: LLMGateway | None,
    name_a: str,
    name_b: str,
    *,
    mode: str,
) -> tuple[T1NameJudgment | None, str]:
    """Call T1 only in the borderline band; return (judgment, provenance_note)."""
    if gateway is None:
        return None, "gateway_unavailable"
    try:
        res = await gateway.call(
            Slot.T1,
            T1NameJudgment,
            LLMInputs(
                prompt_version="s5-name-judge-v1",
                system_prompt=(
                    "Determine whether two business names refer to the same legal entity. "
                    "Legal suffix abbreviations (Pvt Ltd vs Private Limited) or umlaut transliterations "
                    "are benign; different core words or unrelated entities are NOT the same entity."
                ),
                user_prompt=(
                    f"Name A: {name_a}\nName B: {name_b}\n"
                    "Return JSON with same_entity (bool), relationship (str), rule_cited (str)."
                ),
                temperature=0.0,
            ),
            mode=mode,  # type: ignore[arg-type]
        )
        return T1NameJudgment.model_validate(res.data), f"{res.mode}:{res.provider}"
    except GatewayUnavailableError:
        return None, "t1_unavailable"
