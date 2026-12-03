"""Typed extraction output schemas for Tier A, Tier B (V1/Q1), and Tier C."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.models.contracts import EvidenceRef

ExtractionTier = Literal["TIER_A_TEXT", "TIER_B_VISION", "TIER_C_OCR", "FORM"]
QuorumStatus = Literal["AGREED", "SINGLE_SOURCE", "DISAGREED", "UNVERIFIED"]


class ExtractedFieldRecord(BaseModel):
    doc_id: str
    slot: str
    field: str
    value: str | None
    tier: ExtractionTier
    confidence: float = Field(ge=0.0, le=1.0)
    evidence: EvidenceRef | None = None
    quorum_status: QuorumStatus = "UNVERIFIED"


class GenericDocExtraction(BaseModel):
    """Structured JSON schema requested from V1/Q1 vision models (null over guess)."""

    legal_name: str | None = None
    trade_name: str | None = None
    tax_id: str | None = None
    secondary_tax_id: str | None = None
    incorporation_number: str | None = None
    account_holder_name: str | None = None
    account_number_or_iban: str | None = None
    ifsc_or_routing_or_bic: str | None = None
    micr_code: str | None = None
    cancelled_mark_present: bool | None = None
    document_date: str | None = None
    signed_and_dated: bool | None = None
    address: str | None = None
    postal_code: str | None = None
    w9_line2_business_name: str | None = None
    expired_or_cancelled_status: bool | None = None
