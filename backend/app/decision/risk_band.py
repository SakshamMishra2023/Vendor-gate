"""Deterministic risk band derivation from highest finding class (no probabilistic scoring)."""

from __future__ import annotations

from app.models.contracts import Finding, RiskBand

CLASS_ORDER = {"INFO": 0, "WARN": 1, "FIX": 2, "HOLD": 3, "BLOCK": 4}


def derive_risk_band(findings: list[Finding]) -> tuple[RiskBand, int]:
    if not findings:
        return "LOW", 0
    highest = max(findings, key=lambda f: CLASS_ORDER.get(f.klass, 0)).klass
    hold_count = sum(1 for f in findings if f.klass == "HOLD")
    if highest in {"BLOCK", "HOLD"}:
        return "HIGH", hold_count
    if highest == "FIX":
        return "MEDIUM", hold_count
    return "LOW", hold_count
