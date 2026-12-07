"""A purchase order as a PDF: parties, lines, money, terms and the rules invoices must meet.

Built from the same view the screen shows, so the two cannot disagree.
"""

import io
from datetime import date
from decimal import Decimal
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

BUYER = "Meridian Foods"
INK = colors.HexColor("#152234")
RULE = colors.HexColor("#c9d2dd")


def money(value: str | None, currency: str = "USD") -> str:
    if value is None:
        return "-"
    symbol = "$" if currency == "USD" else f"{currency} "
    amount = Decimal(value)
    return f"{'-' if amount < 0 else ''}{symbol}{abs(amount):,.2f}"


def _day(value: str | None) -> str:
    return date.fromisoformat(value).strftime("%d %b %Y") if value else "Not set"


def rules_of(po: dict) -> list[str]:
    """The conditions every invoice against this PO is checked for, in words."""
    rate = po["rateThreshold"]
    rules = [
        f"The vendor on the invoice must be {po['vendor']}.",
        f"Service dates must fall between {_day(po['validFrom'])} and {_day(po['validTill'])}.",
        f"A billed rate may be at most {rate}% above the agreed rate."
        if po["rateCeilingOnly"]
        else f"A billed rate may differ by at most {rate}% from the agreed rate.",
        f"An invoice may exceed what is left by the lower of {po['tolerancePct'] or '2'}% and "
        f"{money(po['toleranceCap'] or '500', po['currency'])} without review.",
        "Charges not listed need review above the lower of $250 or 5% of the invoice.",
        f"Amounts are compared {'including' if po['basis'] == 'gross' else 'before'} tax.",
        "Extra charge types allowed: "
        + (", ".join(po["extras"]).replace("_", " ") if po["extras"] else "none listed")
        + ".",
    ]
    if po["requiresItemisation"]:
        rules.append("Invoices must be itemised; a single bundled line is held.")
    if po["singleShipment"]:
        rules.append("Raised for one shipment: a much lower invoice is noted.")
    return rules


def render(po: dict) -> bytes:
    out = io.BytesIO()
    document = SimpleDocTemplate(
        out,
        pagesize=LETTER,
        leftMargin=48,
        rightMargin=48,
        topMargin=32,
        bottomMargin=32,
        title=f"Purchase order {po['po']}",
    )
    styles = getSampleStyleSheet()
    body, small, head = styles["BodyText"], styles["BodyText"].clone("small"), styles["Heading3"]
    body.fontSize, body.leading = 9, 11
    small.fontSize, small.leading, small.textColor = 8, 10, colors.HexColor("#566579")
    terms = po["terms"]
    currency = po["currency"]

    def p(value, style=body):
        return Paragraph(escape(str(value or "-")), style)

    def table(rows, widths, header=True, right_from=None):
        grid = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
        style = [
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LINEBELOW", (0, 0), (-1, -1), 0.5, RULE),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
        ]
        if header:
            style += [
                ("LINEBELOW", (0, 0), (-1, 0), 1, INK),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ]
        if right_from is not None:
            style.append(("ALIGN", (right_from, 0), (-1, -1), "RIGHT"))
        grid.setStyle(TableStyle(style))
        return grid

    story = [Paragraph(f"Purchase order {escape(po['po'])}", styles["Title"])]
    story.append(
        table(
            [
                [p("Buyer"), p(BUYER), p("PO number"), p(po["po"])],
                [p("Vendor"), p(po["vendor"]), p("Issued"), p(_day(terms.get("issued_on")))],
                [
                    p("Vendor contact"),
                    p(terms.get("vendor_contact")),
                    p("Revision"),
                    p(str(po["revision"])),
                ],
                [
                    p("Bill to"),
                    p(f"{BUYER}, Accounts Payable"),
                    p("Ship via"),
                    p(terms.get("ship_via")),
                ],
                [
                    p("Buyer contact"),
                    p(terms.get("buyer_name")),
                    p("Valid from"),
                    p(_day(po["validFrom"])),
                ],
                [p("Email"), p(terms.get("buyer_email")), p("Expires"), p(_day(po["validTill"]))],
                [p("Ship from"), p(terms.get("ship_from")), p("Currency"), p(currency)],
                [
                    p("Ship to"),
                    p(terms.get("ship_to")),
                    p("Payment"),
                    p(terms.get("payment_terms")),
                ],
                [
                    p("Shipment refs"),
                    p(", ".join(po["refs"])),
                    p("Freight terms"),
                    p(terms.get("freight_terms")),
                ],
            ],
            [84, 184, 76, 172],
            header=False,
        )
    )
    if terms.get("description"):
        story += [Spacer(1, 8), p(terms["description"])]

    story += [Spacer(1, 6), Paragraph("Agreed services", head)]
    lines = [["#", "Service", "Unit", "Rate", "Max qty", "Max amount"]]
    for line in po["lines"]:
        lines.append(
            [
                str(line["no"]),
                p(line["description"]),
                line["unit"] or "-",
                money(line["rate"], currency) if line["rate"] else "Not fixed",
                line["maxQty"] or "-",
                money(line["maxAmount"], currency) if line["maxAmount"] else "-",
            ]
        )
    story.append(table(lines, [22, 220, 48, 80, 56, 90], right_from=3))

    story += [Spacer(1, 6), Paragraph(f"Value and balance as of {date.today():%d %b %Y}", head)]
    story.append(
        table(
            [
                ["Approved PO value", money(po["approved"], currency)],
                ["Invoiced and paid (cleared)", money(po["paid"], currency)],
                ["Approved, not yet paid", money(po["unpaid"], currency)],
                ["Reserved for invoices under review", money(po["reserved"], currency)],
                ["Left to spend", money(po["available"], currency)],
            ],
            [320, 196],
            header=False,
            right_from=1,
        )
    )

    story += [Spacer(1, 6), Paragraph("Rules every invoice must meet", head)]
    story += [p(f"{i}. {rule}") for i, rule in enumerate(rules_of(po), 1)]
    story += [Spacer(1, 6), Paragraph("Terms and notes", head)]
    story.append(p(terms.get("notes") or "Quote this PO number on every invoice."))
    story += [
        Spacer(1, 10),
        table([["Authorised by (buyer)", "Accepted by (vendor)"], ["\n", ""]], [258, 258]),
        Spacer(1, 2),
        p(f"Generated by Freight AP. Status: {po['status'].replace('_', ' ')}.", small),
    ]
    document.build(story)
    return out.getvalue()
