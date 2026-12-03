"""ReportLab One-Page Audit Decision Memo Generator.

Generates an executive, audit-ready single-page PDF memo for any case file.
Contains case metadata, decision status, coverage, masked evidence table,
SHA-256 ledger integrity verification, and reviewer sign-off block.
"""

from __future__ import annotations

import io
from datetime import datetime
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


def generate_decision_memo_pdf(case_data: dict[str, Any]) -> bytes:
    """Generate a one-page PDF decision memo from case data dict.

    Expected keys in case_data:
    - case_id, vendor_name, country, version, created_at
    - status, route, risk_band, coverage
    - findings: list of { code, klass, reason_plain, evidence_snippet }
    - ledger_verified: bool, latest_hash: str, event_count: int
    - human_override: dict or None
    """
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        leftMargin=36,
        rightMargin=36,
        topMargin=36,
        bottomMargin=36,
    )
    styles = getSampleStyleSheet()

    # Custom styles
    title_style = ParagraphStyle(
        "DocTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=18,
        leading=22,
        textColor=colors.HexColor("#0f172a"),
    )
    subtitle_style = ParagraphStyle(
        "DocSubtitle",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=12,
        textColor=colors.HexColor("#64748b"),
    )
    body_bold = ParagraphStyle(
        "BodyBold",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=9,
        leading=11,
        textColor=colors.HexColor("#1e293b"),
    )
    body_text = ParagraphStyle(
        "BodyText",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8,
        leading=10,
        textColor=colors.HexColor("#334155"),
    )
    badge_style = ParagraphStyle(
        "BadgeText",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=11,
        leading=13,
        alignment=1,  # Centered
    )

    story = []

    # Header
    status = str(case_data.get("status", "UNDER_REVIEW")).upper()
    status_bg = "#22c55e" if status == "APPROVED" else ("#ef4444" if status == "REJECTED" else "#f59e0b")
    status_text_color = "#ffffff"

    header_table = Table(
        [
            [
                Paragraph("<b>VendorGate</b> | Audit Decision Memo", title_style),
                Paragraph(f"<font color='{status_text_color}'><b>{status}</b></font>", ParagraphStyle("StatusBadge", parent=badge_style, backColor=colors.HexColor(status_bg))),
            ],
            [
                Paragraph(f"Generated {datetime.now().strftime('%Y-%m-%d %H:%M:%S UTC')} • Immutable Event-Sourced Record", subtitle_style),
                Paragraph(f"Route: <b>{case_data.get('route', 'Auto')}</b>  |  Risk: <b>{case_data.get('risk_band', 'Low')}</b>", subtitle_style),
            ],
        ],
        colWidths=[400, 140],
    )
    header_table.setStyle(
        TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("ALIGN", (1, 0), (1, 0), "RIGHT"),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
        ])
    )
    story.append(header_table)
    story.append(Spacer(1, 8))
    story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#cbd5e1"), spaceBefore=2, spaceAfter=8))

    # Case Metadata Box
    cid = case_data.get("case_id", "N/A")
    vname = case_data.get("vendor_name", "N/A")
    country = case_data.get("country", "N/A")
    version = case_data.get("version", 1)
    coverage = case_data.get("coverage", "N/A")

    meta_data = [
        [
            Paragraph("<b>Case ID:</b>", body_bold), Paragraph(str(cid), body_text),
            Paragraph("<b>Vendor Name:</b>", body_bold), Paragraph(str(vname), body_text),
        ],
        [
            Paragraph("<b>Jurisdiction:</b>", body_bold), Paragraph(str(country), body_text),
            Paragraph("<b>Submission Ver:</b>", body_bold), Paragraph(f"v{version}", body_text),
        ],
        [
            Paragraph("<b>Evidence Coverage:</b>", body_bold), Paragraph(str(coverage), body_text),
            Paragraph("<b>Ledger Hash Chain:</b>", body_bold),
            Paragraph("<font color='#16a34a'><b>SHA-256 VERIFIED</b></font>" if case_data.get("ledger_verified") else "<font color='#dc2626'><b>TAMPERED</b></font>", body_text),
        ],
    ]
    meta_table = Table(meta_data, colWidths=[90, 180, 95, 175])
    meta_table.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f8fafc")),
            ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#e2e8f0")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ])
    )
    story.append(meta_table)
    story.append(Spacer(1, 10))

    # Findings Table
    story.append(Paragraph("<b>Evaluated Findings & Exceptions</b>", body_bold))
    story.append(Spacer(1, 4))

    findings = case_data.get("findings", [])
    if not findings:
        findings_table_data = [
            [Paragraph("All required deterministic checks, sanction lists, and reconcilers passed with positive evidence.", body_text)]
        ]
        f_table = Table(findings_table_data, colWidths=[540])
        f_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f0fdf4")),
            ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#bbf7d0")),
            ("PADDING", (0, 0), (-1, -1), 8),
        ]))
    else:
        f_rows: list[list[Any]] = [
            [
                Paragraph("<b>Code</b>", body_bold),
                Paragraph("<b>Class</b>", body_bold),
                Paragraph("<b>Finding & Reason (Plain English)</b>", body_bold),
                Paragraph("<b>Masked Evidence</b>", body_bold),
            ]
        ]
        for f in findings[:6]:  # Keep to 6 to guarantee single-page fit
            k = str(f.get("klass", "INFO"))
            k_color = "#dc2626" if k == "BLOCK" else ("#d97706" if k == "HOLD" else "#2563eb")
            f_rows.append([
                Paragraph(f"<b>{f.get('code', 'F-000')}</b>", body_text),
                Paragraph(f"<font color='{k_color}'><b>{k}</b></font>", body_text),
                Paragraph(str(f.get("reason_plain", "")), body_text),
                Paragraph(str(f.get("evidence_snippet", "Verified")), body_text),
            ])
        f_table = Table(f_rows, colWidths=[75, 55, 270, 140])
        f_table.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f1f5f9")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#e2e8f0")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ])
        )

    story.append(f_table)
    story.append(Spacer(1, 10))

    # Audit & Sign-off Block
    story.append(Paragraph("<b>Audit Trail & Sign-off Governance</b>", body_bold))
    story.append(Spacer(1, 4))

    latest_h = str(case_data.get("latest_hash", "0" * 64))
    hash_display = f"{latest_h[:16]}...{latest_h[-16:]}" if len(latest_h) >= 32 else latest_h
    audit_data = [
        [
            Paragraph(f"<b>Latest SHA-256 Hash:</b> {hash_display}<br/><b>Total Events in Chain:</b> {case_data.get('event_count', 0)}", body_text),
            Paragraph("<b>Primary Reviewer Sign-off:</b><br/><br/>___________________________", body_text),
            Paragraph("<b>Second Approver (if HOLD):</b><br/><br/>___________________________", body_text),
        ]
    ]
    audit_table = Table(audit_data, colWidths=[200, 170, 170])
    audit_table.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f8fafc")),
            ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("PADDING", (0, 0), (-1, -1), 6),
        ])
    )
    story.append(audit_table)

    doc.build(story)
    return buffer.getvalue()
