"""Delta engine comparing Submission vN+1 against vN and classifying unsolicited high-risk changes."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

HIGH_RISK_FIELDS = {
    "bank.account_number_or_iban",
    "bank.national_code",
    "bank.swift_bic",
    "bank.account_holder_name",
    "bank.bank_country",
    "people.ap_contact.email",
    "people.authorized_signatory.phone",
}
HIGH_RISK_DOC_SLOTS = {
    "bank_letter",
    "cancelled_cheque",
    "de_bank_confirmation",
}

FIELD_TO_STAGE_INPUTS: dict[str, set[str]] = {
    "bank": {"canonical_submission", "extractions"},
    "entity": {"canonical_submission", "extractions"},
    "tax": {"canonical_submission", "extractions"},
    "people": {"canonical_submission"},
    "declarations": {"canonical_submission"},
}


@dataclass
class DeltaReport:
    requested_changes: list[str]
    changed_fields: list[str]
    changed_docs: list[str]
    unsolicited_high_risk: list[str]
    email_domain_changed: bool = False
    affected_inputs: set[str] = field(default_factory=set)


def _flatten(obj: Any, prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in {"submission_id", "version", "submitted_at", "documents"}:
                continue
            path = f"{prefix}.{k}" if prefix else k
            out.update(_flatten(v, path))
    elif isinstance(obj, list):
        out[prefix] = obj
    else:
        out[prefix] = obj
    return out


def compute_submission_delta(
    *,
    prev_sub: dict[str, Any],
    new_sub: dict[str, Any],
    prev_docs: dict[str, str],
    new_docs: dict[str, str],
    requested_changes: list[str],
) -> DeltaReport:
    flat_prev = _flatten(prev_sub)
    flat_new = _flatten(new_sub)

    changed_fields: list[str] = []
    for k in sorted(set(flat_prev.keys()) | set(flat_new.keys())):
        if flat_prev.get(k) != flat_new.get(k):
            changed_fields.append(k)

    changed_docs: list[str] = []
    for slot in sorted(set(prev_docs.keys()) | set(new_docs.keys())):
        if prev_docs.get(slot) != new_docs.get(slot):
            changed_docs.append(slot)

    req_set = {r.strip() for r in requested_changes if r and r.strip()}
    unsolicited_high_risk: list[str] = []

    for f in changed_fields:
        if f in HIGH_RISK_FIELDS and f not in req_set and not any(f.startswith(r) for r in req_set):
            unsolicited_high_risk.append(f)
    for dslot in changed_docs:
        if dslot in HIGH_RISK_DOC_SLOTS and dslot not in req_set:
            unsolicited_high_risk.append(f"doc:{dslot}")

    # Detect contact email domain change (EC5 secondary signal)
    prev_email = str(flat_prev.get("people.ap_contact.email") or "")
    new_email = str(flat_new.get("people.ap_contact.email") or "")
    prev_dom = prev_email.split("@")[-1].lower() if "@" in prev_email else ""
    new_dom = new_email.split("@")[-1].lower() if "@" in new_email else ""
    email_domain_changed = bool(prev_dom and new_dom and prev_dom != new_dom)

    affected: set[str] = {"submission", "canonical_submission"}
    if changed_docs:
        affected.add("documents")
    for f in changed_fields:
        top = f.split(".")[0]
        affected |= FIELD_TO_STAGE_INPUTS.get(top, {"canonical_submission"})

    return DeltaReport(
        requested_changes=sorted(req_set),
        changed_fields=changed_fields,
        changed_docs=changed_docs,
        unsolicited_high_risk=unsolicited_high_risk,
        email_domain_changed=email_domain_changed,
        affected_inputs=affected,
    )
