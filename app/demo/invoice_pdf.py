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
    mark: str | None = "signature"  # "signature", "stamp" or None: what authorises the page


def _money(value: Decimal) -> str:
    return f"${value:,.2f}"


def _signature(pdf, x: float, y: float) -> None:
    """A pen signature over its line, as drawn curves."""
    pdf.saveState()
    pdf.setStrokeColorRGB(0.07, 0.1, 0.42)
    pdf.setLineWidth(1.3)
    path = pdf.beginPath()
    path.moveTo(x + 6, y + 6)
    for a, b, c in (
        ((10, 34), (24, 42), (22, 24)),
        ((20, 8), (12, -4), (26, 8)),
        ((38, 20), (40, 26), (42, 14)),
        ((44, 4), (50, 8), (56, 18)),
        ((62, 28), (60, 2), (68, 8)),
        ((76, 16), (78, 22), (82, 10)),
        ((86, 2), (94, 12), (100, 30)),
        ((106, 46), (92, 20), (104, 8)),
        ((112, 0), (124, 20), (150, 16)),
    ):
        path.curveTo(*(v for px, py in (a, b, c) for v in (x + px, y + py)))
    path.moveTo(x + 14, y + 3)
    path.curveTo(x + 60, y - 2, x + 110, y + 2, x + 138, y + 9)
    pdf.drawPath(path)
    pdf.restoreState()
    pdf.line(x, y, x + 170, y)
    pdf.setFont("Helvetica", 8)
    pdf.drawString(x, y - 11, "Authorised signatory")


def _stamp(pdf, x: float, y: float, name: str) -> None:
    """A tilted rubber stamp with the company's name."""
    pdf.saveState()
    pdf.translate(x + 85, y + 20)
    pdf.rotate(-8)
    for colour in (pdf.setStrokeColorRGB, pdf.setFillColorRGB):
        colour(0.55, 0.08, 0.12)
    pdf.setLineWidth(2.2)
    pdf.roundRect(-88, -24, 176, 48, 8)
    pdf.setLineWidth(0.8)
    pdf.roundRect(-83, -19, 166, 38, 5)
    pdf.setFont("Helvetica-Bold", 10)
    pdf.drawCentredString(0, 3, name.upper()[:26])
    pdf.setFont("Helvetica-Bold", 8)
    pdf.drawCentredString(0, -11, "AUTHORISED  *  VERIFIED")
    pdf.restoreState()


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
    quote = sheet.title == "QUOTE"
    word = "Quote" if quote else "Invoice"
    meta = [
        (f"{word} No", sheet.number),
        (f"{word} Date", sheet.issued.strftime("%m/%d/%Y")),
        ("PO Number", sheet.po),
        ("Shipment Ref", sheet.shipment),
        ("Valid for", "30 days") if quote else ("Terms", sheet.terms),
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
    pdf.drawString(380, y, "Quoted Total (USD):" if quote else "Total Due (USD):")
    pdf.drawRightString(right, y, _money(total))

    pdf.setFont("Helvetica", 9)
    y -= 40
    offer = "This is a price offer, not a request for payment." if quote else None
    for text in (offer, sheet.note, *sheet.footer):
        if text:
            pdf.drawString(left, y, text)
            y -= 13
    if sheet.mark == "signature":
        _signature(pdf, right - 190, max(y - 50, 60))
    elif sheet.mark == "stamp":
        _stamp(pdf, right - 190, max(y - 60, 50), sheet.vendor)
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
