"""Read and write the rows the stages work on, and turn them into the rules' snapshots."""

import json
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import ledger
from app.extraction import normalise as n
from app.extraction.schema import Extraction, Value
from app.models import (
    File,
    FreightRef,
    Invoice,
    InvoiceField,
    LineItem,
    Message,
    PurchaseOrder,
    PurchaseOrderLine,
    Vendor,
    VendorAlias,
)
from app.rules.duplicates import DupDoc, normalise_invoice_no
from app.rules.types import PO, InvoiceLine, POLine
from app.rules.vendor import KnownVendor
from app.rules.vendor_facts import PageFacts, VendorRecord, learnable


def current_fields(session: Session, invoice_id: int) -> dict[str, Value]:
    """The newest row of each field: an edit adds a row and never overwrites."""
    rows = session.scalars(
        select(InvoiceField).where(InvoiceField.invoice_id == invoice_id).order_by(InvoiceField.id)
    )
    return {r.field: Value(r.value, r.confidence or 0.0, r.extractor, r.source_page) for r in rows}


def set_field(session, invoice_id: int, name: str, value: Value, edited_by=None) -> None:
    session.add(
        InvoiceField(
            invoice_id=invoice_id,
            field=name,
            value=value.text,
            confidence=value.confidence,
            source_page=value.page,
            extractor=value.extractor,
            edited_by=edited_by,
        )
    )


def lines_of(session: Session, invoice_id: int) -> list[LineItem]:
    return list(
        session.scalars(
            select(LineItem).where(LineItem.invoice_id == invoice_id).order_by(LineItem.line_no)
        )
    )


def refs_of(session: Session, invoice_id: int) -> list[str]:
    value = current_fields(session, invoice_id).get("shipment_references")
    return n.references(value.text if value else None)


def save_extraction(session: Session, invoice: Invoice, extraction: Extraction) -> None:
    for name, value in extraction.fields.items():
        set_field(session, invoice.id, name, value)
    set_field(
        session,
        invoice.id,
        "line_confidence",
        Value(str(extraction.line_confidence), extraction.line_confidence, extraction.extractor),
    )
    session.execute(delete(LineItem).where(LineItem.invoice_id == invoice.id))
    number = 0
    for row in extraction.lines:
        amount = n.money(row.get("amount"))
        if amount is None or amount == 0:  # headings, notes and zero rows are not charges
            continue
        number += 1
        session.add(
            LineItem(
                invoice_id=invoice.id,
                line_no=number,
                description=row.get("description") or "Charge",
                qty=n.decimal(row.get("quantity")),
                unit_price=n.decimal(row.get("unit_price")),
                amount=amount,
                unit=row.get("unit"),
            )
        )
    session.flush()


def apply_values(session: Session, invoice: Invoice) -> None:
    """S5: copy the current field values onto the invoice in their canonical forms."""
    fields = current_fields(session, invoice.id)

    def text(name):
        value = fields.get(name)
        return value.text if value and value.text else None

    invoice.invoice_no = text("invoice_number")
    core, suffix = normalise_invoice_no(invoice.invoice_no)
    invoice.invoice_no_norm, invoice.invoice_suffix = core or None, suffix or None
    invoice.invoice_date = n.parse_date(text("invoice_date"))
    invoice.currency = n.currency(text("currency"))
    invoice.total = n.money(text("total_amount"))
    invoice.tax = n.money(text("tax_total"))
    invoice.subtotal = n.money(text("subtotal"))

    session.execute(delete(FreightRef).where(FreightRef.invoice_id == invoice.id))
    for ref in n.references(text("shipment_references")):
        session.add(
            FreightRef(invoice_id=invoice.id, ref_type="shipment", ref_norm=n.reference_key(ref))
        )
    session.flush()


def rule_lines(rows: list[LineItem]) -> tuple[InvoiceLine, ...]:
    return tuple(
        InvoiceLine(r.description or "Charge", r.amount, None, r.qty, r.unit, r.unit_price)
        for r in rows
    )


def known_vendors(session: Session) -> tuple[KnownVendor, ...]:
    aliases: dict[int, list[str]] = {}
    for alias in session.scalars(select(VendorAlias)):
        aliases.setdefault(alias.vendor_id, []).append(alias.alias)
    return tuple(
        KnownVendor(str(v.id), v.name, tuple(aliases.get(v.id, ())), v.mc_number, v.usdot_number)
        for v in session.scalars(select(Vendor))
    )


def vendor_records(session: Session) -> list[VendorRecord]:
    known = {int(k.id): k for k in known_vendors(session)}
    return [
        VendorRecord(
            v.id,
            v.name,
            known[v.id].aliases,
            v.bank_hash,
            v.mc_number,
            v.usdot_number,
            v.ein,
            v.web_domain,
        )
        for v in session.scalars(select(Vendor))
    ]


def page_facts(session: Session, invoice_id: int) -> PageFacts:
    found = current_fields(session, invoice_id).get("page_facts")
    return PageFacts.from_json(json.loads(found.text) if found and found.text else None)


_COLUMNS = {
    "bank": "bank_hash",
    "mc": "mc_number",
    "usdot": "usdot_number",
    "ein": "ein",
    "domain": "web_domain",
}


def learn_vendor_facts(
    session: Session, invoice: Invoice, verified: frozenset[str] = frozenset()
) -> list[str]:
    """D-78: an approved bill fills in what we do not yet hold about its vendor. Overwrites only
    the kinds in `verified`: a change a person checked (by phone) and approved over."""
    if invoice.vendor_id is None:
        return []
    vendor = session.get(Vendor, invoice.vendor_id)
    bank = current_fields(session, invoice.id).get("bank_fingerprint")
    learned = []
    page = page_facts(session, invoice.id)
    for kind, value in learnable(page, bank and bank.text, vendor.name).items():
        column = _COLUMNS[kind]
        current = getattr(vendor, column)
        if not current or (kind in verified and current != value[:253]):
            setattr(vendor, column, value[:253])
            learned.append(kind)
    if learned and "bank" in learned and bank:
        last4 = current_fields(session, invoice.id).get("bank_last4")
        vendor.bank_last4 = last4.text if last4 else None
    session.flush()
    return learned


def po_lines_of(session: Session, po_id: int) -> list[PurchaseOrderLine]:
    return list(
        session.scalars(
            select(PurchaseOrderLine)
            .where(PurchaseOrderLine.po_id == po_id)
            .order_by(PurchaseOrderLine.line_no)
        )
    )


def po_snapshot(session: Session, po: PurchaseOrder, *, ignoring: int | None = None) -> PO:
    totals = ledger.balances(session, po, ignoring=ignoring)
    lines = tuple(
        POLine(
            x.line_no,
            x.charge_type,
            x.description,
            x.unit,
            x.unit_rate,
            x.max_qty,
            x.max_amount,
            *_consumed(session, x, ignoring),
        )
        for x in po_lines_of(session, po.id)
    )
    return PO(
        po_no=po.po_no,
        vendor_id=str(po.vendor_id),
        approved_amount=po.approved_amount,
        status=po.status.value if hasattr(po.status, "value") else po.status,
        currency=po.currency,
        billed=totals["billed"],
        reserved=totals["reserved"],
        amount_basis=str(po.amount_basis),
        valid_from=po.valid_from,
        valid_till=po.valid_till,
        tolerance_pct=po.tolerance_pct,
        tolerance_cap=po.tolerance_cap,
        allowed_charge_types=tuple(po.allowed_charge_types or ()),
        lines=lines,
        base_rate=po.base_rate,
        requires_itemisation=po.requires_itemisation,
        freight_refs=tuple(po.freight_refs or ()),
        single_shipment=po.single_shipment,
        rate_tolerance_pct=po.rate_tolerance_pct,
        rate_ceiling_only=po.rate_ceiling_only,
    )


def _consumed(session, line: PurchaseOrderLine, ignoring) -> tuple[Decimal | None, Decimal | None]:
    """Quantity and money already approved against one PO line."""
    if line.max_qty is None and line.max_amount is None:
        return None, None
    rows = session.scalars(
        select(LineItem)
        .join(Invoice, Invoice.id == LineItem.invoice_id)
        .where(LineItem.po_line_id == line.id, Invoice.status == "approved")
    )
    rows = [r for r in rows if r.invoice_id != ignoring]
    return (
        sum((r.qty or Decimal(1) for r in rows), Decimal(0)),
        sum((r.amount or Decimal(0) for r in rows), Decimal(0)),
    )


def all_pos(session: Session, *, ignoring: int | None = None) -> tuple[PO, ...]:
    return tuple(
        po_snapshot(session, po, ignoring=ignoring)
        for po in session.scalars(select(PurchaseOrder).order_by(PurchaseOrder.po_no))
    )


def dup_doc(session: Session, invoice: Invoice) -> DupDoc:
    fields = current_fields(session, invoice.id)
    file = session.get(File, invoice.file_id) if invoice.file_id else None
    vendor = session.get(Vendor, invoice.vendor_id) if invoice.vendor_id else None
    po = fields.get("po_number")
    revision = fields.get("revision_note")
    message = session.get(Message, invoice.message_id)
    return DupDoc(
        sender=message.sender,
        attachment=invoice.filename if message.sender else None,
        id=str(invoice.id),
        vendor_id=str(invoice.vendor_id),
        number=invoice.invoice_no,
        total=invoice.total,
        invoice_date=invoice.invoice_date,
        po_number=po.text if po else None,
        freight_refs=tuple(refs_of(session, invoice.id)),
        lines=rule_lines(lines_of(session, invoice.id)),
        file_hash=file.file_hash if file else None,
        text=(revision.text or "") if revision else "",
        recurring_vendor=bool(vendor and vendor.recurring_billing),
        currency=invoice.currency or "USD",
    )
