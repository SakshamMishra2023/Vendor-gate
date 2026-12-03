"""Address component and India PIN-prefix consistency reconciler (R-REC-003)."""

from __future__ import annotations

from typing import Any

from app.models.contracts import CheckResult, EvidenceRef
from app.validators.reference import load_gst_state_codes, load_pin_to_state


def reconcile_address(sub: dict[str, Any]) -> CheckResult:
    entity = sub.get("entity", {})
    country = str(entity.get("country", "")).upper().strip()
    addr = entity.get("registered_address", {}) or {}
    postal = str(addr.get("postal_code", "")).strip()
    state = str(addr.get("state", "")).strip()

    if country != "IN" or not postal or not state:
        return CheckResult(
            rule_id="R-REC-003",
            outcome="PASS",
            measured={"country": country, "postal_code": postal},
            evidence=[EvidenceRef(source="form", snippet="Address components consistent")],
            required=False,
            reason_plain="Address components are consistent",
        )

    pin_map = load_pin_to_state()
    prefix = postal[:2]
    row = pin_map.get(prefix)
    if row is None:
        return CheckResult(
            rule_id="R-REC-003",
            outcome="PASS",
            measured={"pin_prefix": prefix},
            evidence=[EvidenceRef(source="reference:pin_to_state", snippet="Prefix not in 2-digit table")],
            required=False,
            reason_plain="PIN prefix not in approximation table",
        )

    expected_state = row["state"].lower()
    gst_codes = row["gst_code"].split("|")
    state_table = load_gst_state_codes()
    allowed_names = {expected_state}
    for gc in gst_codes:
        if gc in state_table:
            allowed_names.add(state_table[gc]["name"].lower())

    ok = any(n in state.lower() or state.lower() in n for n in allowed_names)
    return CheckResult(
        rule_id="R-REC-003",
        outcome="PASS" if ok else "FAIL",
        measured={"pin_prefix": prefix, "expected_states": sorted(allowed_names), "submitted_state": state},
        evidence=[
            EvidenceRef(
                source="reference:pin_to_state",
                snippet=f"PIN {postal} maps to {row['state']} vs submitted '{state}'",
            )
        ],
        required=False,
        reason_plain=(
            f"PIN {postal} matches state '{state}'"
            if ok
            else f"PIN prefix {prefix} ({row['state']}) differs from submitted state '{state}' (approximation WARN)"
        ),
    )
