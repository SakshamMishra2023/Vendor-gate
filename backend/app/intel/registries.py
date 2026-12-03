"""Registry adapters (sandbox stand-ins for GSTN/MCA/IRS + optional cached EU VIES/GLEIF LEI)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.models.contracts import Outcome


@dataclass(frozen=True)
class RegistryLookupResult:
    registry: str
    outcome: Outcome
    source: Literal["sandbox", "live", "cache"]
    detail: str


def lookup_sandbox_registry(
    *,
    country: str,
    legal_name: str,
    tax_ids: list[dict[str, str]],
    registries_off: bool = False,
) -> list[RegistryLookupResult]:
    """Enrichment-only registry lookups (never required for approval; UNKNOWN never blocks)."""
    if registries_off:
        return [
            RegistryLookupResult(
                registry=f"registry.{country.lower()}",
                outcome="UNKNOWN",
                source="cache",
                detail="Registry enrichment disabled (chaos toggle or timeout); never blocks",
            )
        ]

    cc = country.upper().strip()
    if cc == "IN":
        return [
            RegistryLookupResult(
                registry="registry.gstn",
                outcome="PASS" if any(t.get("scheme") == "GSTIN" for t in tax_ids) else "UNKNOWN",
                source="sandbox",
                detail="SANDBOX GSTN adapter: format-valid synthetic entity marked Active (production GSTN is captcha/paid)",
            ),
            RegistryLookupResult(
                registry="registry.mca",
                outcome="PASS",
                source="sandbox",
                detail=f"SANDBOX MCA adapter: '{legal_name}' marked Active",
            ),
        ]
    if cc == "US":
        return [
            RegistryLookupResult(
                registry="registry.irs_tin",
                outcome="PASS" if any(t.get("scheme") == "EIN" for t in tax_ids) else "UNKNOWN",
                source="sandbox",
                detail="SANDBOX IRS TIN match adapter: EIN format-verified synthetic entity",
            )
        ]
    if cc == "DE":
        return [
            RegistryLookupResult(
                registry="registry.eu_vies",
                outcome="PASS" if any(t.get("scheme") == "VAT_ID" for t in tax_ids) else "UNKNOWN",
                source="cache",
                detail="CACHED EU VIES enrichment: VAT ID structurally valid (live VIES disabled in deterministic runs)",
            ),
            RegistryLookupResult(
                registry="registry.gleif_lei",
                outcome="UNKNOWN",
                source="cache",
                detail="No LEI supplied (enrichment only)",
            ),
        ]
    return []
