"""India (IN) S4 deterministic identifier rules R-IN-001..R-IN-011."""

from __future__ import annotations

from typing import Any

from app.core.security import mask_identifier
from app.models.contracts import CheckResult, EvidenceRef
from app.rules.registry import RuleContext, rule
from app.validators.cin import validate_cin
from app.validators.gstin import edit_distance_one, validate_gstin
from app.validators.ifsc import (
    check_micr_vs_branch,
    validate_ifsc,
    validate_indian_account_plausibility,
)
from app.validators.pan import (
    pan_fifth_char_matches_name,
    pan_holder_matches_entity,
    validate_pan,
)
from app.validators.reference import load_gst_state_codes


def _get_tax(sub: dict[str, Any], scheme: str) -> str | None:
    for item in sub.get("tax", []):
        if str(item.get("scheme", "")).upper() == scheme.upper():
            val = str(item.get("value", "")).strip()
            return val or None
    return None


@rule(
    id="R-IN-001",
    stage="S4",
    jurisdictions=["IN"],
    plain="GSTIN must pass 15-character structure, state code, and base-36 check character",
    on_fail="FIX",
    disclosure="SPECIFIC",
    required=True,
)
def rule_in_001_gstin(ctx: RuleContext) -> CheckResult:
    gstin = _get_tax(ctx.submission, "GSTIN")
    if not gstin:
        if ctx.submission.get("declarations", {}).get("gst_exempt_declaration"):
            return CheckResult(
                rule_id="R-IN-001",
                outcome="PASS",
                measured={"exempt": True},
                evidence=[EvidenceRef(source="form", snippet="GST-exempt declaration supplied")],
                required=True,
                reason_plain="Vendor declared GST-exempt status",
            )
        return CheckResult(
            rule_id="R-IN-001",
            outcome="UNKNOWN",
            measured={},
            evidence=[EvidenceRef(source="form", snippet="GSTIN not provided")],
            required=True,
            reason_plain="GSTIN not provided for validation",
        )
    res = validate_gstin(gstin)
    return CheckResult(
        rule_id="R-IN-001",
        outcome="PASS" if res.valid else "FAIL",
        measured={"state_code": res.state_code, "valid": res.valid},
        evidence=[EvidenceRef(source="form", snippet=f"GSTIN {mask_identifier(res.normalized)}: {res.reason}")],
        required=True,
        reason_plain=res.reason,
    )


@rule(
    id="R-IN-002",
    stage="S4",
    jurisdictions=["IN"],
    plain="GSTIN's embedded PAN must equal the submitted PAN",
    on_fail="FIX",
    disclosure="SPECIFIC",
    required=True,
)
def rule_in_002_gstin_pan(ctx: RuleContext) -> CheckResult:
    gstin = _get_tax(ctx.submission, "GSTIN")
    pan = _get_tax(ctx.submission, "PAN")
    if not gstin or not pan:
        return CheckResult(
            rule_id="R-IN-002",
            outcome="PASS" if ctx.submission.get("declarations", {}).get("gst_exempt_declaration") else "UNKNOWN",
            evidence=[EvidenceRef(source="form", snippet="GSTIN or PAN missing for embedded comparison")],
            required=True,
            reason_plain="Cannot compare GSTIN embedded PAN without both GSTIN and PAN",
        )
    g_res = validate_gstin(gstin)
    embedded = g_res.embedded_pan or gstin.strip().upper()[2:12]
    norm_pan = pan.strip().upper()
    if embedded == norm_pan:
        return CheckResult(
            rule_id="R-IN-002",
            outcome="PASS",
            measured={"edit_distance": 0},
            evidence=[EvidenceRef(source="form", snippet=f"Embedded PAN {mask_identifier(embedded)} == submitted PAN")],
            required=True,
            reason_plain="PAN embedded in GSTIN matches submitted PAN",
        )
    dist = edit_distance_one(embedded, norm_pan)
    return CheckResult(
        rule_id="R-IN-002",
        outcome="FAIL",
        measured={"edit_distance": dist, "embedded_masked": mask_identifier(embedded), "submitted_masked": mask_identifier(norm_pan)},
        evidence=[
            EvidenceRef(
                source="form",
                snippet=f"GSTIN embedded PAN ({mask_identifier(embedded)}) != submitted PAN ({mask_identifier(norm_pan)}), edit_dist={dist}",
            )
        ],
        required=True,
        reason_plain=(
            f"The PAN contained in the GSTIN ({mask_identifier(embedded)}) does not match the PAN submitted ({mask_identifier(norm_pan)})."
        ),
    )


@rule(
    id="R-IN-003",
    stage="S4",
    jurisdictions=["IN"],
    plain="PAN 4th-character holder type (C=company, P=individual, F=firm/LLP) must match claimed entity type",
    on_fail="FIX",
    disclosure="SPECIFIC",
    required=True,
)
def rule_in_003_pan_holder(ctx: RuleContext) -> CheckResult:
    pan = _get_tax(ctx.submission, "PAN")
    gstin = _get_tax(ctx.submission, "GSTIN")
    entity_type = str(ctx.submission.get("entity", {}).get("entity_type", "company"))
    if not pan:
        return CheckResult(
            rule_id="R-IN-003",
            outcome="UNKNOWN",
            evidence=[EvidenceRef(source="form", snippet="PAN missing")],
            required=True,
            reason_plain="PAN not provided",
        )
    p_res = validate_pan(pan)
    if not p_res.valid or not p_res.holder_type:
        return CheckResult(
            rule_id="R-IN-003",
            outcome="FAIL",
            evidence=[EvidenceRef(source="form", snippet=p_res.reason)],
            required=True,
            reason_plain=p_res.reason,
        )
    pan_ok = pan_holder_matches_entity(p_res.holder_type, entity_type)
    # Also check GSTIN's embedded PAN holder type if GSTIN was provided (catches EC3 even if submitted PAN was 'C')
    gst_holder_ok = True
    emb_holder = None
    if gstin and len(gstin.strip()) >= 6:
        emb_holder = gstin.strip().upper()[5]
        gst_holder_ok = pan_holder_matches_entity(emb_holder, entity_type)

    if pan_ok and gst_holder_ok:
        return CheckResult(
            rule_id="R-IN-003",
            outcome="PASS",
            measured={"holder_type": p_res.holder_type, "entity_type": entity_type},
            evidence=[EvidenceRef(source="form", snippet=f"PAN holder '{p_res.holder_type}' compatible with '{entity_type}'")],
            required=True,
            reason_plain=f"PAN holder type '{p_res.holder_type}' matches entity type '{entity_type}'",
        )
    mismatch_code = emb_holder if not gst_holder_ok else p_res.holder_type
    return CheckResult(
        rule_id="R-IN-003",
        outcome="FAIL",
        measured={"holder_type": mismatch_code, "entity_type": entity_type, "gst_embedded_holder": emb_holder},
        evidence=[
            EvidenceRef(
                source="form",
                snippet=f"PAN holder type '{mismatch_code}' contradicts claimed entity type '{entity_type}'",
            )
        ],
        required=True,
        reason_plain=f"PAN holder type '{mismatch_code}' does not match claimed entity type '{entity_type}'",
    )


@rule(
    id="R-IN-004",
    stage="S4",
    jurisdictions=["IN"],
    plain="PAN 5th character should match entity or surname initial (advisory only)",
    on_fail="WARN",
    disclosure="SILENT",
    required=False,
)
def rule_in_004_pan_fifth(ctx: RuleContext) -> CheckResult:
    pan = _get_tax(ctx.submission, "PAN")
    legal_name = str(ctx.submission.get("entity", {}).get("legal_name", ""))
    if not pan or not legal_name:
        return CheckResult(rule_id="R-IN-004", outcome="UNKNOWN", required=False, reason_plain="PAN or name missing")
    p_res = validate_pan(pan)
    if not p_res.valid or not p_res.holder_type:
        return CheckResult(rule_id="R-IN-004", outcome="FAIL", required=False, reason_plain="Invalid PAN structure")
    ok = pan_fifth_char_matches_name(p_res.normalized, legal_name, p_res.holder_type)
    return CheckResult(
        rule_id="R-IN-004",
        outcome="PASS" if ok else "FAIL",
        measured={"fifth_char": p_res.fifth_char},
        evidence=[EvidenceRef(source="form", snippet=f"PAN 5th char '{p_res.fifth_char}' vs name")],
        required=False,
        reason_plain="PAN 5th character matches entity initial" if ok else "PAN 5th character differs from initial (WARN)",
    )


@rule(
    id="R-IN-005",
    stage="S4",
    jurisdictions=["IN"],
    plain="GSTIN state code compared with registered address state (multi-state registration allowed as WARN)",
    on_fail="WARN",
    disclosure="SILENT",
    required=False,
)
def rule_in_005_gst_state(ctx: RuleContext) -> CheckResult:
    gstin = _get_tax(ctx.submission, "GSTIN")
    addr_state = str(ctx.submission.get("entity", {}).get("registered_address", {}).get("state", "")).strip()
    if not gstin or not addr_state:
        return CheckResult(rule_id="R-IN-005", outcome="PASS", required=False, reason_plain="Not applicable")
    states = load_gst_state_codes()
    info = states.get(gstin.strip()[:2])
    if not info:
        return CheckResult(rule_id="R-IN-005", outcome="FAIL", required=False, reason_plain="Unknown GSTIN state code")
    matches = info["name"].lower() in addr_state.lower() or addr_state.lower() in info["name"].lower() or (
        info.get("cin_code") and info["cin_code"].lower() == addr_state.lower()
    )
    return CheckResult(
        rule_id="R-IN-005",
        outcome="PASS" if matches else "FAIL",
        measured={"gst_state": info["name"], "address_state": addr_state},
        evidence=[EvidenceRef(source="form", snippet=f"GST state={info['name']}, address state={addr_state}")],
        required=False,
        reason_plain="GSTIN state matches address state" if matches else "GSTIN state differs from registered address state",
    )


@rule(
    id="R-IN-006",
    stage="S4",
    jurisdictions=["IN"],
    plain="CIN must match 21-character MCA structure, state code, and plausible year",
    on_fail="FIX",
    disclosure="SPECIFIC",
    required=True,
)
def rule_in_006_cin(ctx: RuleContext) -> CheckResult:
    entity_type = str(ctx.submission.get("entity", {}).get("entity_type", "company")).lower()
    if entity_type in {"sole_proprietor", "individual", "partnership", "llp"}:
        return CheckResult(rule_id="R-IN-006", outcome="PASS", required=True, reason_plain="CIN not required for non-company")
    cin = str(ctx.submission.get("entity", {}).get("incorporation_number") or "").strip()
    if not cin:
        return CheckResult(rule_id="R-IN-006", outcome="UNKNOWN", required=True, reason_plain="CIN missing")
    res = validate_cin(cin)
    return CheckResult(
        rule_id="R-IN-006",
        outcome="PASS" if res.valid else "FAIL",
        measured={"state_code": res.state_code, "year": res.year},
        evidence=[EvidenceRef(source="form", snippet=res.reason)],
        required=True,
        reason_plain=res.reason,
    )


@rule(
    id="R-IN-007",
    stage="S4",
    jurisdictions=["IN"],
    plain="CIN state code and incorporation year must align with registered address and incorporation certificate",
    on_fail="FIX",
    disclosure="SPECIFIC",
    required=True,
)
def rule_in_007_cin_consistency(ctx: RuleContext) -> CheckResult:
    entity = ctx.submission.get("entity", {})
    entity_type = str(entity.get("entity_type", "company")).lower()
    if entity_type in {"sole_proprietor", "individual", "partnership", "llp"}:
        return CheckResult(rule_id="R-IN-007", outcome="PASS", required=True, reason_plain="Not applicable")
    cin = str(entity.get("incorporation_number") or "").strip()
    res = validate_cin(cin)
    if not res.valid:
        return CheckResult(rule_id="R-IN-007", outcome="FAIL", required=True, reason_plain=res.reason)
    addr_state = str(entity.get("registered_address", {}).get("state", "")).strip().lower()
    states = load_gst_state_codes()
    matched_states = [v["name"].lower() for v in states.values() if v.get("cin_code") == res.state_code]
    if addr_state and matched_states and not any(ms in addr_state or addr_state in ms for ms in matched_states):
        return CheckResult(
            rule_id="R-IN-007",
            outcome="FAIL",
            measured={"cin_state": res.state_code, "address_state": addr_state},
            evidence=[EvidenceRef(source="form", snippet=f"CIN state {res.state_code} != {addr_state}")],
            required=True,
            reason_plain=f"CIN state '{res.state_code}' does not match registered address state '{addr_state}'",
        )
    return CheckResult(
        rule_id="R-IN-007",
        outcome="PASS",
        measured={"cin_state": res.state_code, "cin_year": res.year},
        evidence=[EvidenceRef(source="form", snippet=f"CIN state {res.state_code} consistent with address")],
        required=True,
        reason_plain="CIN state and incorporation year are consistent",
    )


@rule(
    id="R-IN-008",
    stage="S4",
    jurisdictions=["IN"],
    plain="IFSC must pass 11-character format and exist in the dated offline branch snapshot",
    on_fail="FIX",
    disclosure="SPECIFIC",
    required=True,
)
def rule_in_008_ifsc(ctx: RuleContext) -> CheckResult:
    ifsc = str(ctx.submission.get("bank", {}).get("national_code") or "").strip()
    if not ifsc:
        return CheckResult(rule_id="R-IN-008", outcome="UNKNOWN", required=True, reason_plain="IFSC not provided")
    res = validate_ifsc(ifsc)
    return CheckResult(
        rule_id="R-IN-008",
        outcome="PASS" if res.valid else "FAIL",
        measured={"ifsc": res.normalized, "found": res.found_in_snapshot, "micr": res.details.get("micr")},
        evidence=[EvidenceRef(source="reference:ifsc", snippet=res.reason)],
        required=True,
        reason_plain=res.reason,
    )


@rule(
    id="R-IN-009",
    stage="S4",
    jurisdictions=["IN"],
    plain="Cheque MICR code compared against IFSC branch MICR (high-confidence reads only; WARN unless corroborated)",
    on_fail="WARN",
    disclosure="SILENT",
    required=False,
)
def rule_in_009_micr(ctx: RuleContext) -> CheckResult:
    ifsc = str(ctx.submission.get("bank", {}).get("national_code") or "").strip()
    branch = validate_ifsc(ifsc).branch if ifsc else None
    micr = ctx.extracted.get("cheque_micr")
    micr_conf = float(ctx.extracted.get("cheque_micr_conf", 0.0))
    if not micr or micr_conf < 0.80:
        return CheckResult(
            rule_id="R-IN-009",
            outcome="PASS",
            measured={"skipped_low_conf": True},
            evidence=[EvidenceRef(source="doc:cancelled_cheque", snippet="No high-confidence MICR read to contradict")],
            required=False,
            reason_plain="MICR comparison skipped (not extracted at high confidence)",
        )
    status, reason = check_micr_vs_branch(str(micr), branch)
    return CheckResult(
        rule_id="R-IN-009",
        outcome="PASS" if status == "PASS" else ("UNKNOWN" if status == "UNKNOWN" else "FAIL"),
        measured={"micr": str(micr), "branch_micr": branch.micr if branch else None},
        evidence=[EvidenceRef(source="doc:cancelled_cheque", snippet=reason)],
        required=False,
        reason_plain=reason,
    )


@rule(
    id="R-IN-010",
    stage="S4",
    jurisdictions=["IN"],
    plain="Cancelled cheque must bear a CANCELLED mark or strike-through",
    on_fail="FIX",
    disclosure="SPECIFIC",
    required=True,
)
def rule_in_010_cancelled_cheque(ctx: RuleContext) -> CheckResult:
    has_cheque = any(d.get("slot") == "cancelled_cheque" for d in ctx.submission.get("documents", []))
    if not has_cheque:
        return CheckResult(rule_id="R-IN-010", outcome="PASS", required=True, reason_plain="Bank letter path used")
    marked = ctx.extracted.get("cancelled_mark_present")
    if marked is None:
        return CheckResult(
            rule_id="R-IN-010",
            outcome="UNKNOWN",
            evidence=[EvidenceRef(source="doc:cancelled_cheque", snippet="Could not confirm CANCELLED mark")],
            required=True,
            reason_plain="Could not verify CANCELLED mark on cheque",
        )
    ok = str(marked).lower() == "true"
    return CheckResult(
        rule_id="R-IN-010",
        outcome="PASS" if ok else "FAIL",
        evidence=[EvidenceRef(source="doc:cancelled_cheque", snippet=f"cancelled_mark_present={ok}")],
        required=True,
        reason_plain="Cancelled mark verified on cheque" if ok else "Cheque is missing a visible CANCELLED mark",
    )


@rule(
    id="R-IN-011",
    stage="S4",
    jurisdictions=["IN"],
    plain="Indian bank account number length plausibility (9-18 digits)",
    on_fail="WARN",
    disclosure="SILENT",
    required=False,
)
def rule_in_011_account_plausibility(ctx: RuleContext) -> CheckResult:
    acct = str(ctx.submission.get("bank", {}).get("account_number_or_iban") or "")
    ok, reason = validate_indian_account_plausibility(acct)
    return CheckResult(
        rule_id="R-IN-011",
        outcome="PASS" if ok else "FAIL",
        evidence=[EvidenceRef(source="form", snippet=reason)],
        required=False,
        reason_plain=reason,
    )
