"""Privacy-preserving HMAC-SHA256 fingerprints and symmetric-delete/swap bank near-match variants."""

from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hmac_fingerprint, normalize_digits
from app.models.orm import IdentifierORM


def generate_bank_variants(raw_account: str) -> tuple[str, list[str]]:
    """Return (exact_digits, list of unique single-deletion and adjacent-swap variants).

    For an account number of length n, produces ~2n variants so 1-digit insertion,
    deletion, substitution (via intersection), or adjacent transposition is detected
    without storing plaintext numbers in the matching index.
    """
    digits = re.sub(r"[^A-Z0-9]", "", raw_account.upper().strip())
    if len(digits) < 6:
        return digits, []
    variants: set[str] = set()
    # Single-deletion variants (catches deletion and 1-char insertion)
    for i in range(len(digits)):
        variants.add(digits[:i] + digits[i + 1 :])
    # Adjacent-swap transposition variants
    for i in range(len(digits) - 1):
        if digits[i] != digits[i + 1]:
            swapped = digits[:i] + digits[i + 1] + digits[i] + digits[i + 2 :]
            variants.add(swapped)
    variants.discard(digits)
    return digits, sorted(variants)


def build_bank_variant_fingerprints(raw_account: str, hmac_key: str) -> tuple[str, list[str]]:
    exact, variants = generate_bank_variants(raw_account)
    exact_fp = hmac_fingerprint(exact, hmac_key, normalize=False)
    variant_fps = [hmac_fingerprint(v, hmac_key, normalize=False) for v in variants]
    return exact_fp, variant_fps


def find_near_match_bank_accounts(
    session: Session,
    *,
    raw_account: str,
    hmac_key: str,
    exclude_refs: set[str],
) -> list[dict[str, str]]:
    """Detect if raw_account is 1 edit away from another vendor/case's stored bank account."""
    exact_fp, variant_fps = build_bank_variant_fingerprints(raw_account, hmac_key)
    all_probe_fps = set(variant_fps)
    # Also check if someone stored a variant that matches our exact, or if our variants match their exact
    rows = session.execute(
        select(IdentifierORM).where(
            IdentifierORM.kind == "bank_account",
            IdentifierORM.fingerprint.in_(list(all_probe_fps | {exact_fp})),
        )
    ).scalars().all()

    hits: list[dict[str, str]] = []
    seen_refs: set[str] = set()
    for row in rows:
        if row.vendor_or_case_ref in exclude_refs or row.vendor_or_case_ref in seen_refs:
            continue
        # Only count as near-match (not exact match, which the identity graph handles)
        if row.fingerprint == exact_fp and not row.is_variant:
            continue
        seen_refs.add(row.vendor_or_case_ref)
        hits.append(
            {
                "vendor_or_case_ref": row.vendor_or_case_ref,
                "last4": row.last4,
            }
        )
    return hits


def store_case_identifiers(
    session: Session,
    *,
    ref_id: str,
    identifiers: dict[str, str | None],
    hmac_key: str,
    include_bank_variants: bool = True,
) -> None:
    """Persist HMAC-hashed identifiers (and symmetric-delete bank variants) for graph/dedupe."""
    existing = session.query(IdentifierORM).filter(IdentifierORM.vendor_or_case_ref == ref_id).count()
    if existing > 0:
        return

    weights = {
        "bank_account": 1.0,
        "pan": 0.9,
        "gstin": 0.9,
        "ein": 0.9,
        "vat_id": 0.9,
        "phone": 0.6,
        "signatory": 0.4,
        "email_domain": 0.3,
        "address": 0.3,
    }
    for kind, val in identifiers.items():
        if not val or not str(val).strip():
            continue
        sval = str(val).strip()
        w = weights.get(kind, 0.3)
        last4 = normalize_digits(sval)[-4:] if kind in {"bank_account", "pan", "gstin", "ein", "vat_id"} else ""
        if kind == "bank_account":
            exact_fp, var_fps = build_bank_variant_fingerprints(sval, hmac_key)
            session.add(
                IdentifierORM(
                    kind=kind,
                    fingerprint=exact_fp,
                    last4=last4,
                    vendor_or_case_ref=ref_id,
                    weight=w,
                    is_variant=False,
                )
            )
            if include_bank_variants:
                for vfp in var_fps:
                    session.add(
                        IdentifierORM(
                            kind=kind,
                            fingerprint=vfp,
                            last4=last4,
                            vendor_or_case_ref=ref_id,
                            weight=0.5,
                            is_variant=True,
                        )
                    )
        else:
            fp = hmac_fingerprint(sval, hmac_key)
            session.add(
                IdentifierORM(
                    kind=kind,
                    fingerprint=fp,
                    last4=last4,
                    vendor_or_case_ref=ref_id,
                    weight=w,
                    is_variant=False,
                )
            )
    session.flush()
