"""Minimal remediation set and plain-English reason cards derived from findings."""

from __future__ import annotations

from app.models.contracts import Finding, ReasonCard


def build_remediation_set(findings: list[Finding]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for f in findings:
        if f.klass in {"FIX", "HOLD"} and f.remediation and f.disclosure == "SPECIFIC":
            if f.remediation not in seen:
                seen.add(f.remediation)
                out.append(f.remediation)
        elif f.klass == "HOLD" and f.disclosure == "GENERIC":
            msg = "Complete additional out-of-band verification via initial contact details"
            if msg not in seen:
                seen.add(msg)
                out.append(msg)
    return out


def build_reason_cards(findings: list[Finding]) -> list[ReasonCard]:
    cards: list[ReasonCard] = []
    for f in findings:
        if f.klass == "INFO":
            continue
        cards.append(
            ReasonCard(
                code=f.code,
                klass=f.klass,
                title=f.code,
                summary_plain=f.reason_plain,
                evidence_count=len(f.evidence),
                remediation=f.remediation,
            )
        )
    return cards
