"""Core contracts that all VendorGate stages, rules, and adapters build against."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

Outcome = Literal["PASS", "FAIL", "UNKNOWN"]
FindingClass = Literal["BLOCK", "HOLD", "FIX", "WARN", "INFO"]
DisclosureClass = Literal["SPECIFIC", "GENERIC", "SILENT"]
LLMMode = Literal["LIVE", "CACHED", "REPLAY"]
ExternalStatus = Literal["APPROVED", "PENDING", "REJECTED"]
CaseStatus = Literal[
    "RECEIVED",
    "PROCESSING",
    "APPROVED",
    "PENDING",
    "UNDER_REVIEW",
    "REJECTED",
    "WITHDRAWN",
]
InternalRoute = Literal["auto", "vendor", "human"]
RiskBand = Literal["LOW", "MEDIUM", "HIGH"]


class EvidenceRef(BaseModel):
    """Pointer to a concrete piece of evidence supporting a check or finding."""

    source: str = Field(..., description="Origin such as 'form', 'doc:gst_certificate', 'registry:sandbox', 'graph'")
    doc_id: str | None = None
    page: int | None = None
    bbox: list[float] | None = None
    snippet: str | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class CheckResult(BaseModel):
    """Three-valued outcome of a single rule evaluation."""

    rule_id: str
    outcome: Outcome
    measured: dict[str, Any] = Field(default_factory=dict)
    evidence: list[EvidenceRef] = Field(default_factory=list)
    required: bool = True
    ai_dependent: bool = False
    reason_plain: str = ""


class Finding(BaseModel):
    """Structured finding emitted by stages S1-S6 and consumed by S7 DecisionEngine."""

    code: str
    klass: FindingClass
    disclosure: DisclosureClass
    evidence: list[EvidenceRef] = Field(default_factory=list)
    remediation: str | None = None
    reason_plain: str
    params_used: dict[str, Any] = Field(default_factory=dict)


class ReasonCard(BaseModel):
    """Buyer-facing plain-English reason card produced by S7."""

    code: str
    klass: FindingClass
    title: str
    summary_plain: str
    evidence_count: int = 0
    remediation: str | None = None


class Decision(BaseModel):
    """Deterministic verdict output from DecisionEngine.decide()."""

    status: ExternalStatus
    internal_status: CaseStatus
    route: InternalRoute
    risk_band: RiskBand
    corroborating_hold_count: int = 0
    coverage: str
    passed_required_checks: int
    total_required_checks: int
    remediation_set: list[str] = Field(default_factory=list)
    reason_cards: list[ReasonCard] = Field(default_factory=list)
    policy_id: str
    policy_version: str
    policy_hash: str
    engine_version: str


class CommunicationItem(BaseModel):
    """Single item in a deterministic CommunicationPlan."""

    finding_code: str
    disclosure: DisclosureClass
    vendor_instruction: str | None = None
    internal_note: str


class CommunicationPlan(BaseModel):
    """Deterministic communication blueprint built before any writer LLM runs."""

    case_id: str
    vendor_display_name: str
    status: ExternalStatus
    route: InternalRoute
    items: list[CommunicationItem] = Field(default_factory=list)
    masked_values: dict[str, str] = Field(default_factory=dict)
    magic_link_url: str | None = None
    callback_note: str | None = None


class Email(BaseModel):
    """Composed vendor communication (vendor-facing + internal annotated view)."""

    subject: str
    vendor_body: str
    internal_body: str
    template_used: str
    mode: LLMMode | Literal["TEMPLATE"] = "TEMPLATE"
    provider: str | None = None
    model: str | None = None
    latency_ms: int = 0


class LintReport(BaseModel):
    """Deterministic guardrail verification of a composed vendor email."""

    passed: bool
    banned_hits: list[str] = Field(default_factory=list)
    unmasked_identifiers: list[str] = Field(default_factory=list)
    missing_required_items: list[str] = Field(default_factory=list)
    word_count: int = 0
    max_words_exceeded: bool = False
    reasons: list[str] = Field(default_factory=list)


class LLMInputs(BaseModel):
    """Normalized inputs passed to LLMGateway.call()."""

    prompt_version: str
    system_prompt: str
    user_prompt: str
    images_base64: list[str] = Field(default_factory=list)
    temperature: float = 0.0
    max_tokens: int = 1500
    metadata: dict[str, Any] = Field(default_factory=dict)


class LLMResult(BaseModel):
    """Envelope returned by LLMGateway.call() carrying honest provenance."""

    data: dict[str, Any]
    provider: str
    model: str
    mode: LLMMode
    latency_ms: int
    validated: bool
    attempts: int = 1
    cache_key: str


class StageResult(BaseModel):
    """Summary returned by each pipeline Stage.run()."""

    stage: str
    status: Literal["passed", "warning", "failed", "skipped"] = "passed"
    summary: str = ""
    checks_passed: int = 0
    checks_failed: int = 0
    checks_unknown: int = 0
    duration_ms: int = 0
    artifacts: dict[str, Any] = Field(default_factory=dict)


# ---- Submission Contract Schemas (Part 1.1) ----

class AddressInfo(BaseModel):
    line1: str = ""
    line2: str | None = None
    city: str = ""
    state: str = ""
    postal_code: str = ""
    country: str = ""


class EntityInfo(BaseModel):
    legal_name: str
    trade_name: str | None = None
    entity_type: str = "company"
    country: str
    incorporation_number: str | None = None
    incorporation_date: str | None = None
    registered_address: AddressInfo = Field(default_factory=AddressInfo)
    operating_address: AddressInfo | None = None
    website: str | None = None
    category: str | None = None
    estimated_annual_spend_usd: float | None = None


class TaxIdentifier(BaseModel):
    scheme: str
    value: str


class BankInfo(BaseModel):
    account_holder_name: str
    bank_name: str | None = None
    account_number_or_iban: str
    swift_bic: str | None = None
    national_code: str | None = None
    bank_country: str
    currency: str
    third_party_payee: bool = False


class SignatoryInfo(BaseModel):
    name: str
    title: str | None = None
    phone: str | None = None


class ContactInfo(BaseModel):
    name: str | None = None
    email: str | None = None
    phone: str | None = None


class PeopleInfo(BaseModel):
    authorized_signatory: SignatoryInfo | None = None
    beneficial_owners: list[str] = Field(default_factory=list)
    ap_contact: ContactInfo | None = None


class DeclarationsInfo(BaseModel):
    sanctions_pep_clear: bool = True
    anti_bribery_accepted: bool = True
    data_processing_consent: bool = True
    tax_classification: str | None = None
    gst_exempt_declaration: bool = False


class DocumentSlotMeta(BaseModel):
    slot: str
    filename: str
    sha256: str
    mime: str
    pages: int = 1


class SubmissionPayload(BaseModel):
    """Canonical validated submission bundle."""

    submission_id: str | None = None
    case_id: str | None = None
    version: int = 1
    channel: str = "portal"
    paying_entity: str = "Northwind India Pvt Ltd"
    submitted_at: datetime | None = None
    entity: EntityInfo
    tax: list[TaxIdentifier] = Field(default_factory=list)
    bank: BankInfo
    people: PeopleInfo = Field(default_factory=PeopleInfo)
    declarations: DeclarationsInfo = Field(default_factory=DeclarationsInfo)
    documents: list[DocumentSlotMeta] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
