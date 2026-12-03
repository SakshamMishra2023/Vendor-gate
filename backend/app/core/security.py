"""Security helpers: HMAC fingerprinting, masking, and signed magic-link tokens."""

from __future__ import annotations

import hashlib
import hmac
import re
from typing import Any

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer


def normalize_digits(value: str) -> str:
    """Keep only digits/alphanumerics in canonical uppercase form for fingerprinting."""
    return re.sub(r"[^A-Z0-9]", "", value.upper().strip())


def hmac_fingerprint(value: str, secret_key: str, *, normalize: bool = True) -> str:
    """Compute a non-reversible keyed HMAC-SHA256 hex digest."""
    cleaned = normalize_digits(value) if normalize else value.strip()
    return hmac.new(
        secret_key.encode("utf-8"),
        cleaned.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def mask_identifier(value: str, keep_last: int = 4) -> str:
    """Mask bank numbers / tax IDs so raw digits never enter logs or post-extraction prompts."""
    s = value.strip()
    if len(s) <= keep_last:
        return "•" * len(s)
    return ("•" * (len(s) - keep_last)) + s[-keep_last:]


SENSITIVE_FIELD_NAMES = {
    "account_number",
    "account_number_or_iban",
    "iban",
    "pan",
    "gstin",
    "ein",
    "vat_id",
    "tax_id",
    "api_key",
}


def redact_sensitive_dict(payload: Any) -> Any:
    """Recursively mask sensitive financial/tax fields before logging or prompt building."""
    if isinstance(payload, dict):
        out: dict[str, Any] = {}
        for k, v in payload.items():
            if k.lower() in SENSITIVE_FIELD_NAMES and isinstance(v, str):
                out[k] = mask_identifier(v)
            else:
                out[k] = redact_sensitive_dict(v)
        return out
    if isinstance(payload, list):
        return [redact_sensitive_dict(item) for item in payload]
    return payload


def create_magic_token(case_id: str, submission_id: str, secret: str) -> str:
    """Generate a signed magic-link token for vendor resubmission."""
    serializer = URLSafeTimedSerializer(secret, salt="vendorgate-magic-reply")
    return serializer.dumps({"case_id": case_id, "submission_id": submission_id})


def verify_magic_token(token: str, secret: str, max_age_seconds: int = 14 * 86400) -> dict[str, str] | None:
    """Verify and decode a magic-link token, returning None if invalid or expired."""
    serializer = URLSafeTimedSerializer(secret, salt="vendorgate-magic-reply")
    try:
        data = serializer.loads(token, max_age=max_age_seconds)
        if isinstance(data, dict) and "case_id" in data and "submission_id" in data:
            return {"case_id": str(data["case_id"]), "submission_id": str(data["submission_id"])}
        return None
    except (BadSignature, SignatureExpired):
        return None
