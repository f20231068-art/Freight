"""Draw fictional freight invoices as real PDFs, for the demo and the tests."""

import io
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen import canvas


@dataclass(frozen=True)
class Line:
    description: str
    amount: str
    qty: str | None = None
    unit: str | None = None
    rate: str | None = None


@dataclass(frozen=True)
class Sheet:
    vendor: str
    number: str | None
    issued: date
    lines: tuple[Line, ...]
    po: str | None = None
    shipment: str | None = None
    tax: str | None = None
    total: str | None = None  # printed total, if it should differ from the arithmetic
    terms: str = "Net 30"
    note: str | None = None
    title: str = "INVOICE"
    bill_to: str = "Meridian Foods"
    footer: tuple[str, ...] = field(default_factory=tuple)


def _money(value: Decimal) -> str:
    return f"${value:,.2f}"


def render(sheet: Sheet) -> bytes:
    out = io.BytesIO()
    # invariant: the same sheet gives the same bytes, so exact copies can be demonstrated.
    pdf = canvas.Canvas(out, pagesize=LETTER, invariant=1)
    width, height = LETTER
    left, right = 54, width - 54
    y = height - 60

    pdf.setFont("Helvetica-Bold", 17)
    pdf.drawString(left, y, sheet.vendor)
    pdf.drawRightString(right, y, sheet.title)
    pdf.setFont("Helvetica", 9)
    pdf.drawString(left, y - 16, "Remit to the address on file")

    y -= 52
    pdf.setFont("Helvetica", 10)
    meta = [
        ("Invoice No", sheet.number),
        ("Invoice Date", sheet.issued.strftime("%m/%d/%Y")),
        ("PO Number", sheet.po),
        ("Shipment Ref", sheet.shipment),
        ("Terms", sheet.terms),
    ]
    row = y
    for label, value in meta:
        if value:
            pdf.drawString(width - 250, row, f"{label}:")
            pdf.drawRightString(right, row, value)
            row -= 15
    pdf.drawString(left, y, f"Bill To: {sheet.bill_to}")
    pdf.drawString(left, y - 15, "Accounts Payable")
    y = row - 24

    columns = (left, 330, 380, 470, right)
    pdf.setFont("Helvetica-Bold", 9)
    pdf.drawString(columns[0], y, "Description")
    pdf.drawRightString(columns[1] + 20, y, "Qty")
    pdf.drawString(columns[2], y, "Unit")
    pdf.drawRightString(columns[3], y, "Rate")
    pdf.drawRightString(columns[4], y, "Amount")
    pdf.line(left, y - 5, right, y - 5)
    y -= 20
    pdf.setFont("Helvetica", 10)
    subtotal = Decimal("0")
    for line in sheet.lines:
        amount = Decimal(line.amount)
        subtotal += amount
        pdf.drawString(columns[0], y, line.description)
        if line.qty:
            pdf.drawRightString(columns[1] + 20, y, line.qty)
        if line.unit:
            pdf.drawString(columns[2], y, line.unit)
        if line.rate:
            pdf.drawRightString(columns[3], y, _money(Decimal(line.rate)))
        pdf.drawRightString(columns[4], y, _money(amount))
        y -= 17
    pdf.line(left, y + 6, right, y + 6)
    y -= 12

    tax = Decimal(sheet.tax) if sheet.tax else Decimal("0")
    total = Decimal(sheet.total) if sheet.total else subtotal + tax
    for label, value in (("Subtotal", subtotal), ("Sales Tax", tax if sheet.tax else None)):
        if value is not None:
            pdf.drawString(380, y, f"{label}:")
            pdf.drawRightString(right, y, _money(value))
            y -= 16
    pdf.setFont("Helvetica-Bold", 11)
    pdf.drawString(380, y, "Total Due (USD):")
    pdf.drawRightString(right, y, _money(total))

    pdf.setFont("Helvetica", 9)
    y -= 40
    for text in (sheet.note, *sheet.footer):
        if text:
            pdf.drawString(left, y, text)
            y -= 13
    pdf.showPage()
    pdf.save()
    return out.getvalue()


def scanned(pdf_bytes: bytes) -> bytes:
    """The same page as a picture with no text layer, like a scan."""
    import pypdfium2
    from reportlab.lib.utils import ImageReader

    page = pypdfium2.PdfDocument(pdf_bytes)[0]
    image = page.render(scale=2).to_pil().convert("L").rotate(0.6, fillcolor=255, expand=False)
    out = io.BytesIO()
    pdf = canvas.Canvas(out, pagesize=LETTER, invariant=1)
    pdf.drawImage(ImageReader(image), 0, 0, *LETTER)
    pdf.showPage()
    pdf.save()
    return out.getvalue()
