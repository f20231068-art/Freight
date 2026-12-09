"""Duplicate groups: hold every copy and freeze the money until a person chooses (LOGIC §5)."""

from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import ledger
from app.enums import GroupStatus, InvoiceStatus, LedgerMovement
from app.models import (
    DuplicateGroup,
    DuplicateMatch,
    Invoice,
    POLedgerEntry,
    PurchaseOrder,
)
from app.pipeline import data
from app.rules.duplicates import Match, compare

# Closed or never-read invoices are not worth holding a new one for (D-16).
NOT_COMPARED = (
    InvoiceStatus.RECEIVED,
    InvoiceStatus.QUEUED,
    InvoiceStatus.EXTRACTING,
    InvoiceStatus.EXTRACTION_FAILED,
    InvoiceStatus.REJECTED,
    InvoiceStatus.DUPLICATE,
    InvoiceStatus.SUPERSEDED,
    InvoiceStatus.STAGE_ERROR,
    InvoiceStatus.DELETED,
)


def label(group_id: int) -> str:
    return f"DG-{group_id:04d}"


def kept_apart(session: Session, a: int, b: int) -> bool:
    """A pair a person said is not a duplicate is never grouped again."""
    return (
        session.scalars(
            select(DuplicateMatch.id).where(
                DuplicateMatch.resolution == "keep_both",
                or_(
                    (DuplicateMatch.invoice_id == a) & (DuplicateMatch.matched_invoice_id == b),
                    (DuplicateMatch.invoice_id == b) & (DuplicateMatch.matched_invoice_id == a),
                ),
            )
        ).first()
        is not None
    )


def open_group_of(session: Session, invoice_id: int) -> DuplicateGroup | None:
    for group in session.scalars(
        select(DuplicateGroup).where(DuplicateGroup.status == GroupStatus.OPEN)
    ):
        if invoice_id in group.members:
            return group
    return None


def compare_pair(session: Session, older: Invoice, newer: Invoice) -> Match:
    return compare(data.dup_doc(session, older), data.dup_doc(session, newer))


def find_look_alike(session: Session, invoice: Invoice) -> tuple[Invoice, Match] | None:
    """The strongest earlier match: same vendor or a shared shipment reference."""
    mine = data.dup_doc(session, invoice)
    my_refs = {r.upper().replace(" ", "") for r in mine.freight_refs}
    best = None
    query = select(Invoice).where(Invoice.id != invoice.id, Invoice.status.not_in(NOT_COMPARED))
    for other in session.scalars(query):
        if other.invoice_no is None and other.total is None:
            continue
        same_vendor = invoice.vendor_id is not None and other.vendor_id == invoice.vendor_id
        shared = my_refs & {r.upper().replace(" ", "") for r in data.refs_of(session, other.id)}
        if not (same_vendor or shared) or kept_apart(session, invoice.id, other.id):
            continue
        match = compare(data.dup_doc(session, other), mine)
        rank = (match.forms_group, match.score)
        if (match.forms_group or match.score >= 40) and (best is None or rank > best[0]):
            best = (rank, other, match)
    return None if best is None else (best[1], best[2])


def _printed_po(session: Session, invoice: Invoice) -> int | None:
    """A copy held before PO match still names its PO."""
    printed = data.current_fields(session, invoice.id).get("po_number")
    if not printed or not printed.text:
        return None
    return session.scalars(
        select(PurchaseOrder.id).where(
            PurchaseOrder.po_no == printed.text.strip().upper(),
            PurchaseOrder.vendor_id == invoice.vendor_id,
        )
    ).first()


def form(session: Session, older: Invoice, newer: Invoice, match: Match) -> DuplicateGroup:
    older, newer = sorted((older, newer), key=lambda i: i.id)
    members = [older, newer]
    group = DuplicateGroup(
        members=[older.id, newer.id], max_score=match.score, status=GroupStatus.OPEN
    )
    session.add(group)
    session.flush()

    was, amounts = [], {}
    for member in members:
        if member.paid_at:
            was.append(f"Paid on {member.paid_at:%d %b}")
            continue
        if member.status == InvoiceStatus.APPROVED:
            was.append("Was approved. Payment is now held")
            member.payment_hold = True
        elif member is newer:
            was.append("New, not yet decided")
        else:
            was.append(f"Was in {str(member.status).replace('_', ' ')}")
        po_id = member.po_id or _printed_po(session, member)
        if po_id and member.total:
            amounts[po_id] = max(amounts.get(po_id, Decimal(0)), member.total)
        ledger.release_all(session, member, "duplicate check")
        member.status = InvoiceStatus.DUPLICATE_REVIEW

    # One reservation per PO, equal to the largest member (D-06). A paid member already counts.
    held = Decimal("0.00")
    paid_pos = {m.po_id for m in members if m.paid_at}
    for po_id, amount in amounts.items():
        if po_id not in paid_pos:
            session.add(
                POLedgerEntry(
                    po_id=po_id,
                    group_id=group.id,
                    movement=LedgerMovement.RESERVE,
                    amount=amount,
                    actor="duplicate check",
                )
            )
            held += amount
            ledger.refresh_status(session, session.get(PurchaseOrder, po_id))
    group.held_reservation = held
    group.suggestion = {"was": was, "pending": None}
    session.add(
        DuplicateMatch(
            invoice_id=newer.id,
            matched_invoice_id=older.id,
            group_id=group.id,
            score=match.score,
            hard_rule=match.hard_rules[0] if match.hard_rules else None,
            signals_json={s.key: s.earned for s in match.signals},
        )
    )

    for member, other in ((older, newer), (newer, older)):
        if member.paid_at:
            continue
        mine_is_older = member is older
        reason = (
            f"Payment held: a second copy arrived ({other.invoice_no or 'no number'})"
            if mine_is_older
            else f"Looks like {other.invoice_no or 'an earlier invoice'}"
        )
        member.view = {
            **(member.view or {}),
            "headline": "Held: possible duplicate",
            "why": f"Both copies are out of processing until someone chooses. Score {match.score} "
            "out of 100.",
            "reason": reason,
            "suggested": None,
            "rules": [
                {
                    "id": f"DUP_{match.label.upper()}",
                    "text": f"{match.label.capitalize()} duplicate",
                    "field": "number",
                }
            ],
        }
    return group


def drop_reservation(session: Session, group: DuplicateGroup, actor: str) -> None:
    rows = session.scalars(select(POLedgerEntry).where(POLedgerEntry.group_id == group.id)).all()
    for row in rows:
        if row.movement == LedgerMovement.RESERVE:
            session.add(
                POLedgerEntry(
                    po_id=row.po_id,
                    group_id=group.id,
                    movement=LedgerMovement.RELEASE,
                    amount=row.amount,
                    actor=actor,
                )
            )
    session.flush()
