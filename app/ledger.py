"""The PO ledger: the only source of reserved, billed, paid and left (LOGIC section 6).

Append-only. Callers hold a `write_session`, so a read followed by a movement cannot race.
"""

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.enums import InvoiceStatus, LedgerMovement
from app.models import Invoice, POLedgerEntry, PurchaseOrder

ZERO = Decimal("0.00")
_SIGN = {
    LedgerMovement.RESERVE: ("reserved", 1),
    LedgerMovement.RELEASE: ("reserved", -1),
    LedgerMovement.BILL: ("billed", 1),
    LedgerMovement.REVERSE: ("billed", -1),
}


def _totals(entries) -> dict[str, Decimal]:
    totals = {"reserved": ZERO, "billed": ZERO}
    for entry in entries:
        bucket, sign = _SIGN[entry.movement]
        totals[bucket] += sign * entry.amount
    return totals


def balances(session: Session, po: PurchaseOrder, *, ignoring: int | None = None) -> dict:
    """approved, billed (paid + unpaid), reserved and left. `ignoring` leaves one invoice out."""
    entries = session.scalars(select(POLedgerEntry).where(POLedgerEntry.po_id == po.id)).all()
    if ignoring is not None:
        entries = [e for e in entries if e.invoice_id != ignoring]
    totals = _totals(entries)

    paid = ZERO
    billed_by_invoice: dict[int, Decimal] = {}
    for entry in entries:
        bucket, sign = _SIGN[entry.movement]
        if bucket == "billed" and entry.invoice_id is not None:
            billed_by_invoice[entry.invoice_id] = (
                billed_by_invoice.get(entry.invoice_id, ZERO) + sign * entry.amount
            )
    if billed_by_invoice:
        paid_ids = set(
            session.scalars(
                select(Invoice.id).where(
                    Invoice.id.in_(billed_by_invoice), Invoice.paid_at.is_not(None)
                )
            )
        )
        paid = sum((v for k, v in billed_by_invoice.items() if k in paid_ids), ZERO)
    return {
        "approved": po.approved_amount,
        "billed": totals["billed"],
        "paid": paid,
        "unpaid": totals["billed"] - paid,
        "reserved": totals["reserved"],
        "left": po.approved_amount - totals["billed"] - totals["reserved"],
    }


def _move(session, po_id, invoice_id, movement, amount, actor, group_id=None) -> None:
    if amount:
        session.add(
            POLedgerEntry(
                po_id=po_id,
                invoice_id=invoice_id,
                group_id=group_id,
                movement=movement,
                amount=amount,
                actor=actor,
            )
        )
        session.flush()


def release_all(session: Session, invoice: Invoice, actor: str) -> None:
    """Give back everything this invoice holds or has billed, on every PO."""
    entries = session.scalars(
        select(POLedgerEntry).where(
            POLedgerEntry.invoice_id == invoice.id, POLedgerEntry.group_id.is_(None)
        )
    ).all()
    for po_id in {e.po_id for e in entries}:
        totals = _totals([e for e in entries if e.po_id == po_id])
        _move(session, po_id, invoice.id, LedgerMovement.RELEASE, totals["reserved"], actor)
        _move(session, po_id, invoice.id, LedgerMovement.REVERSE, totals["billed"], actor)


def reserve(session: Session, invoice: Invoice, po_id: int, amount: Decimal, actor: str) -> None:
    release_all(session, invoice, actor)
    _move(session, po_id, invoice.id, LedgerMovement.RESERVE, amount, actor)


def bill(session: Session, invoice: Invoice, po_id: int, amount: Decimal, actor: str) -> None:
    release_all(session, invoice, actor)
    _move(session, po_id, invoice.id, LedgerMovement.BILL, amount, actor)
    invoice.status = InvoiceStatus.APPROVED
    invoice.approved_amount = amount


def refresh_status(session: Session, po: PurchaseOrder) -> None:
    """Open, partially billed or fully billed follow the ledger; closed and cancelled stay."""
    if po.status in ("closed", "cancelled", "expired"):
        return
    totals = balances(session, po)
    if totals["billed"] <= 0:
        po.status = "open"
    elif totals["billed"] >= po.approved_amount:
        po.status = "fully_billed"
    else:
        po.status = "partially_billed"
