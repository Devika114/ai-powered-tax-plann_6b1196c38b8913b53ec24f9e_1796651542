"""
report.py  -  Generates a downloadable PDF tax summary with ReportLab.

Note: ReportLab's built-in fonts cannot print the rupee symbol, so amounts
are written as "Rs. 1,50,000" (Indian digit grouping).
"""

from __future__ import annotations

import io
from datetime import datetime
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from tax_engine import ASSESSMENT_YEAR, FINANCIAL_YEAR

NAVY = colors.HexColor("#1f3a5f")
LIGHT = colors.HexColor("#eef3f9")
GREEN = colors.HexColor("#1e7b4b")


def inr(amount) -> str:
    """Format a number in the Indian style: 1234567 -> Rs. 12,34,567"""
    amount = int(round(amount or 0))
    sign = "-" if amount < 0 else ""
    digits = str(abs(amount))
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        digits = ",".join(groups + [tail])
    return f"{sign}Rs. {digits}"


def _table(rows, col_widths, header=True, bold_last=False):
    table = Table(rows, colWidths=col_widths, hAlign="LEFT")
    style = [
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c5cfdb")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), NAVY),
                  ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                  ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold")]
    if bold_last:
        style += [("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                  ("BACKGROUND", (0, -1), (-1, -1), LIGHT)]
    table.setStyle(TableStyle(style))
    return table


def generate_pdf(comparison: dict, recommendations: dict | None = None,
                 taxpayer_name: str = "Taxpayer") -> bytes:
    """Build the PDF in memory and return its bytes."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
        topMargin=16 * mm, bottomMargin=16 * mm,
        title="Tax Summary Report", author="Tax Saving Assistant")

    base = getSampleStyleSheet()
    title = ParagraphStyle("T", parent=base["Title"], textColor=NAVY,
                           fontSize=20, spaceAfter=2)
    sub = ParagraphStyle("S", parent=base["Normal"], textColor=colors.grey,
                         fontSize=9, alignment=1, spaceAfter=10)
    h2 = ParagraphStyle("H", parent=base["Heading2"], textColor=NAVY,
                        fontSize=13, spaceBefore=12, spaceAfter=6)
    body = ParagraphStyle("B", parent=base["Normal"], fontSize=9.5, leading=13)
    small = ParagraphStyle("Sm", parent=base["Normal"], fontSize=8,
                           textColor=colors.grey, leading=10)
    cell = ParagraphStyle("C", parent=base["Normal"], fontSize=8.5, leading=11)

    old, new = comparison["old_regime"], comparison["new_regime"]
    story = [
        Paragraph("Tax Summary Report", title),
        Paragraph(f"FY {FINANCIAL_YEAR} (AY {ASSESSMENT_YEAR}) &nbsp;|&nbsp; "
                  f"Prepared for {escape(taxpayer_name)} &nbsp;|&nbsp; "
                  f"{datetime.now().strftime('%d %b %Y')}", sub),
    ]

    # Verdict box
    better = comparison["recommended_regime"]
    verdict = (f"<b>Recommended: {better.upper()} regime.</b> "
               f"{escape(comparison['message'])}")
    box = Table([[Paragraph(verdict, body)]], colWidths=[174 * mm])
    box.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#e6f4ec")),
        ("BOX", (0, 0), (-1, -1), 1, GREEN),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    story += [box, Spacer(1, 4)]

    # Comparison table
    story.append(Paragraph("Old vs New Regime", h2))
    rows = [["Item", "Old Regime", "New Regime"],
            ["Gross total income", inr(old["gross_total_income"]),
             inr(new["gross_total_income"])],
            ["Standard deduction", inr(old["exemptions"]["standard_deduction"]),
             inr(new["exemptions"]["standard_deduction"])],
            ["HRA exemption", inr(old["exemptions"].get("hra_exemption", 0)),
             "Not allowed"],
            ["Chapter VI-A deductions", inr(old["total_deductions"]),
             inr(new["total_deductions"])],
            ["Taxable income", inr(old["taxable_income"]),
             inr(new["taxable_income"])],
            ["Tax before rebate", inr(old["tax_before_rebate"]),
             inr(new["tax_before_rebate"])],
            ["Rebate u/s 87A", inr(old["rebate_87a"]), inr(new["rebate_87a"])],
            ["Marginal relief", inr(old["marginal_relief"]),
             inr(new["marginal_relief"])],
            ["Surcharge", inr(old["surcharge"]), inr(new["surcharge"])],
            ["Health & education cess (4%)", inr(old["cess"]), inr(new["cess"])],
            ["TOTAL TAX", inr(old["total_tax"]), inr(new["total_tax"])]]
    story.append(_table(rows, [74 * mm, 50 * mm, 50 * mm], bold_last=True))
    story.append(Spacer(1, 4))
    story.append(Paragraph(
        f"Effective tax rate: Old {old['effective_rate_percent']}% &nbsp;|&nbsp; "
        f"New {new['effective_rate_percent']}% &nbsp;|&nbsp; "
        f"Monthly tax: Old {inr(old['monthly_tax'])}, "
        f"New {inr(new['monthly_tax'])}", small))

    # Deductions used (old regime)
    ded_rows = [["Deduction (old regime)", "Claimed", "Limit", "Allowed"]]
    for name, v in old["deductions"].items():
        if v["claimed"] or v["allowed"]:
            ded_rows.append([name, inr(v["claimed"]),
                             inr(v["limit"]) if v["limit"] is not None
                             else "No limit", inr(v["allowed"])])
    if len(ded_rows) > 1:
        story.append(Paragraph("Deductions Claimed", h2))
        story.append(_table(ded_rows, [64 * mm, 36 * mm, 38 * mm, 36 * mm]))

    # Recommendations
    if recommendations and recommendations["recommendations"]:
        story.append(Paragraph("Tax-Saving Recommendations", h2))
        story.append(Paragraph(escape(recommendations["headline"]), body))
        story.append(Spacer(1, 4))
        rec_rows = [["Section", "Unused limit", "Applies to", "Est. saving"]]
        for r in recommendations["recommendations"]:
            if r["informational"]:
                continue
            saving = max(r["estimated_saving_old_regime"],
                         r["estimated_saving_new_regime"])
            rec_rows.append([Paragraph(escape(r["section"]), cell),
                             inr(r["unused_limit"]),
                             Paragraph(escape(r["applies_to"]), cell),
                             inr(saving)])
        if len(rec_rows) > 1:
            story.append(_table(rec_rows,
                                [40 * mm, 40 * mm, 52 * mm, 42 * mm]))
        story.append(Spacer(1, 6))
        for r in recommendations["recommendations"]:
            if not r["informational"]:
                story.append(Paragraph(f"&bull; {escape(r['suggestion'])}", body))

    story += [Spacer(1, 14), Paragraph(
        "Disclaimer: This report is an estimate for FY 2025-26 based on the "
        "figures you entered. It does not cover capital gains, business "
        "income or surcharge marginal relief. It is not professional tax "
        "advice; please confirm with a chartered accountant before filing.",
        small)]

    doc.build(story)
    return buffer.getvalue()