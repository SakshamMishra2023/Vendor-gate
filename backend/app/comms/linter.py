"""Deterministic vendor-email linter enforcing zero banned vocab, masking, and required items."""

from __future__ import annotations

import re

from app.models.contracts import CommunicationPlan, Email, LintReport

BANNED_WORDS = (
    "sanction",
    "sanctioned",
    "fraud",
    "fraudulent",
    "blacklist",
    "watchlist",
    "risk score",
    "duplicate",
    "linked to",
    "rejected case",
    "graph",
    "flagged",
    "suspicious",
    "hidden text",
    "tamper",
    "tampered",
    "evasion",
    "forged",
    "forge",
)
RULE_ID_RE = re.compile(r"\bR-[A-Z]{2,3}-\d{3}\b")
MAX_LENGTH_WORDS = 220


def lint_vendor_email(
    email: Email,
    plan: CommunicationPlan,
    *,
    raw_sensitive_values: list[str] | None = None,
) -> LintReport:
    body = email.vendor_body
    lowered = body.lower()

    banned_hits: list[str] = []
    for word in BANNED_WORDS:
        if re.search(rf"\b{re.escape(word)}\b", lowered):
            banned_hits.append(word)
    for rid in RULE_ID_RE.findall(body):
        banned_hits.append(rid)

    unmasked: list[str] = []
    for raw in raw_sensitive_values or []:
        cleaned = re.sub(r"[^A-Za-z0-9]", "", raw.strip())
        if len(cleaned) >= 7:
            if raw.strip() in body or cleaned in re.sub(r"[^A-Za-z0-9]", "", body):
                unmasked.append(f"****{cleaned[-4:]}")

    missing_required: list[str] = []
    # For PENDING/SPECIFIC items, verify key instructions weren't dropped
    for item in plan.items:
        if item.disclosure == "SPECIFIC" and item.vendor_instruction:
            # Check a meaningful anchor phrase (>= 3 words) or fallback match
            words = [w.strip(".,:;()").lower() for w in item.vendor_instruction.split() if len(w) > 4]
            if words and not any(w in lowered for w in words[:4]):
                missing_required.append(item.finding_code)

    if plan.status == "PENDING" and plan.magic_link_url and "http" not in lowered and "reply" not in lowered:
        missing_required.append("closing_action_or_reply_link")

    word_count = len(body.split())
    max_exceeded = word_count > MAX_LENGTH_WORDS

    reasons: list[str] = []
    if banned_hits:
        reasons.append(f"Banned vocabulary detected: {', '.join(banned_hits)}")
    if unmasked:
        reasons.append(f"Unmasked identifiers detected: {', '.join(unmasked)}")
    if missing_required:
        reasons.append(f"Missing required items: {', '.join(missing_required)}")
    if max_exceeded:
        reasons.append(f"Word count {word_count} exceeds limit {MAX_LENGTH_WORDS}")

    return LintReport(
        passed=not (banned_hits or unmasked or missing_required or max_exceeded),
        banned_hits=banned_hits,
        unmasked_identifiers=unmasked,
        missing_required_items=missing_required,
        word_count=word_count,
        max_words_exceeded=max_exceeded,
        reasons=reasons,
    )
