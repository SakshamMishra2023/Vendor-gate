"""Declared-vs-observed contradictions (R-REC-005) and entity-type vs suffix checks (R-REC-007)."""

from __future__ import annotations

import re
from typing import Any

from app.models.contracts import CheckResult, EvidenceRef
from app.validators.reference import load_legal_form_variants


def check_declared_third_party_payee(sub: dict[str, Any], beneficiary_matches: bool) -> CheckResult:
    declared_third_party = bool(sub.get("bank", {}).get("third_party_payee", False))
    if not declared_third_party and not beneficiary_matches:
        return CheckResult(
            rule_id="R-REC-005",
            outcome="FAIL",
            measured={"declared_third_party_payee": False, "observed_mismatch": True},
            evidence=[
                EvidenceRef(
                    source="form",
                    snippet="Form states third_party_payee=No, but bank beneficiary differs from vendor legal/corroborated name",
                )
            ],
            required=True,
            reason_plain="Declared non-third-party bank account contradicts observed beneficiary name",
        )
    return CheckResult(
        rule_id="R-REC-005",
        outcome="PASS",
        measured={"declared_third_party_payee": declared_third_party, "beneficiary_matches": beneficiary_matches},
        evidence=[EvidenceRef(source="form", snippet="Third-party payee declaration consistent with observed beneficiary")],
        required=True,
        reason_plain="Third-party payee declaration is consistent with observed beneficiary",
    )


def check_entity_type_vs_legal_suffix(sub: dict[str, Any]) -> CheckResult:
    entity = sub.get("entity", {})
    legal_name = str(entity.get("legal_name", "")).strip()
    entity_type = str(entity.get("entity_type", "company")).lower().strip()
    data = load_legal_form_variants()
    canon_map: dict[str, str] = data["canonical_map"]
    suffix_types: dict[str, list[str]] = data["suffix_entity_types"]

    lowered = re.sub(r"[.,]+", "", legal_name.lower())
    lowered = re.sub(r"\s+", " ", lowered).strip()

    matched_canon = None
    for raw_suffix, canon in sorted(canon_map.items(), key=lambda kv: -len(kv[0])):
        norm_suf = re.sub(r"[.,]+", "", raw_suffix.lower()).strip()
        if lowered.endswith(f" {norm_suf}"):
            matched_canon = canon
            break

    if matched_canon is None:
        return CheckResult(
            rule_id="R-REC-007",
            outcome="PASS",
            measured={"entity_type": entity_type, "suffix": None},
            evidence=[EvidenceRef(source="form", snippet="No conflicting corporate suffix detected")],
            required=True,
            reason_plain="Entity type and legal name suffix have no contradiction",
        )

    allowed = suffix_types.get(matched_canon, [])
    ok = entity_type in allowed
    return CheckResult(
        rule_id="R-REC-007",
        outcome="PASS" if ok else "FAIL",
        measured={"entity_type": entity_type, "detected_suffix": matched_canon, "allowed": allowed},
        evidence=[
            EvidenceRef(
                source="form",
                snippet=f"Legal suffix '{matched_canon}' vs declared entity_type '{entity_type}'",
            )
        ],
        required=True,
        reason_plain=(
            f"Legal suffix '{matched_canon}' matches entity type '{entity_type}'"
            if ok
            else f"Legal name suffix '{matched_canon}' contradicts declared entity type '{entity_type}'"
        ),
    )
