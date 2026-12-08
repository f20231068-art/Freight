"""Stands in for Sarvam where there is no network: tests, and seeding without a key.

It answers from the data each sample page was drawn from, so nothing is read from the file. A
file it did not draw cannot be read.
"""

import hashlib
from datetime import date
from decimal import Decimal
from pathlib import Path

from app.demo.invoice_pdf import Sheet, render, scanned
from app.extraction.schema import Extraction, Value


def _answer(sheet: Sheet) -> Extraction:
    subtotal = sum((Decimal(x.amount) for x in sheet.lines), Decimal(0))
    total = Decimal(sheet.total) if sheet.total else subtotal + Decimal(sheet.tax or 0)
    printed = {
        "document_type": sheet.title.lower(),
        "vendor_name": sheet.vendor,
        "invoice_number": sheet.number,
        "invoice_date": sheet.issued.strftime("%m/%d/%Y"),
        "po_number": sheet.po,
        "shipment_references": sheet.shipment,
        "currency": "USD",
        "subtotal": str(subtotal),
        "tax_total": sheet.tax,
        "total_amount": str(total),
        "payment_terms": sheet.terms,
        "bill_to_name": sheet.bill_to,
        "revision_note": sheet.note,
    }
    return Extraction(
        fields={k: Value(v, 0.97, "sample") for k, v in printed.items() if v},
        lines=[
            {
                "description": x.description,
                "quantity": x.qty,
                "unit": x.unit,
                "unit_price": x.rate,
                "amount": x.amount,
            }
            for x in sheet.lines
        ],
        line_confidence=0.97,
        extractor="sample",
    )


class SampleReader:
    def __init__(self, today: date):
        from app.demo.seed import sheets

        history, uploads = sheets(today)
        self._known: dict[str, Sheet] = {}
        for name, sheet in {**history, **uploads}.items():
            content = render(sheet)
            self.add(scanned(content) if "scanned" in name else content, sheet)

    def add(self, content: bytes, sheet: Sheet) -> None:
        self._known[hashlib.sha256(content).hexdigest()] = sheet

    def extract(self, path: Path) -> Extraction:
        digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
        if digest not in self._known:
            raise LookupError("not one of the sample documents")
        return _answer(self._known[digest])
