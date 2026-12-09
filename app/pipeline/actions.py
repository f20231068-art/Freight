"""What a person can do. Every action needs a reason and lands in the audit log.

Each function runs inside the caller's `write_session` and returns the invoice ids that have to
be checked again.
"""

import hashlib
import re
import threading
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import ledger, tax_rules
from app.enums import (
    Channel,
    GroupStatus,
    InvoiceStatus,
    JobStatus,
    POStatus,
    UserRole,
    VendorStatus,
)
from app.extraction import normalise as n
from app.extraction.schema import Value
from app.models import (
    AuditLog,
    DuplicateGroup,
    DuplicateMatch,
    File,
    FileContent,
    Invoice,
    Job,
    LineItem,
    Message,
    PurchaseOrder,
    PurchaseOrderLine,
    User,
    Vendor,
    VendorAlias,
)
from app.pipeline import data, groups
from app.pipeline.engine import APPROVAL_LIMIT
from app.rules.charge_types import classify
from app.rules.duplicate_resolution import options
from app.rules.duplicates import money
from app.rules.po_match import normalise_po_no
from app.rules.vendor import normalise_name
from app.types import utcnow


class Refused(Exception):
    """The action is not allowed. The message is shown to the person."""


def audit(session, user: User, verb: str, kind: str, key, reason: str, **detail) -> None:
    session.add(
        AuditLog(
            actor=user.name,
            action=verb,
            object_type=kind,
            object_id=str(key),
            reason_code=reason[:60] or "unspecified",
            note=detail.pop("note", None),
            after_json=detail or None,
        )
    )


def _need_reason(reason: str) -> None:
    if not reason or not reason.strip():
        raise Refused("A reason is required.")


def _invoice(session, invoice_id: int, *allowed: InvoiceStatus) -> Invoice:
    invoice = session.get(Invoice, invoice_id)
    if invoice is None:
        raise Refused("That invoice does not exist.")
    if allowed and invoice.status not in allowed:
        raise Refused(
            f"Not possible while the invoice is {str(invoice.status).replace('_', ' ')}. "
            "Refresh and look again."
        )
    return invoice


def upload(
    session: Session,
    storage: Path,
    filename: str,
    content: bytes,
    user: User,
    *,
    message: Message | None = None,
) -> int:
    """One invoice from one file. `message` is the email it came in, if it did."""
    digest = hashlib.sha256(content).hexdigest()
    name = re.sub(r"[^\w .()#-]", "_", Path(filename).name)[:150] or "invoice.pdf"
    emailed = message is not None
    if message is None:
        message = Message(channel=Channel.UPLOAD, uploaded_by=user.id)
        session.add(message)
        session.flush()
    file = session.scalars(select(File).where(File.file_hash == digest)).first()
    if file is None:
        storage.mkdir(parents=True, exist_ok=True)
        path = storage / f"{digest}.pdf"
        path.write_bytes(content)
        _keep(session, digest, content)
        file = File(
            message_id=message.id,
            file_hash=digest,
            storage_path=str(path),
            mime="application/pdf",
            size_bytes=len(content),
        )
        session.add(file)
        session.flush()
    invoice = Invoice(
        file_id=file.id, message_id=message.id, filename=name, status=InvoiceStatus.RECEIVED
    )
    session.add(invoice)
    session.flush()
    verb, why = ("receive", "emailed") if emailed else ("upload", "uploaded")
    audit(session, user, verb, "invoice", invoice.id, why, file=name)
    return invoice.id


def _keep(session: Session, digest: str, content: bytes) -> None:
    if session.get(FileContent, digest) is None:
        session.add(FileContent(file_hash=digest, content=content))


def original(session: Session, file: File) -> Path:
    """The file on disk, written back from the database if the disk was wiped."""
    path = Path(file.storage_path)
    if not path.exists():
        kept = session.get(FileContent, file.file_hash)
        if kept is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            part = path.with_suffix(f".{threading.get_ident()}.part")
            part.write_bytes(kept.content)
            part.replace(path)  # whole or not at all
    return path


def split_off(
    session: Session, storage: Path, filename: str, content: bytes, parent: Invoice
) -> int:
    """One invoice cut out of a file that held several. It keeps where the file came from."""
    digest = hashlib.sha256(content).hexdigest()
    file = session.scalars(select(File).where(File.file_hash == digest)).first()
    if file is None:
        path = storage / f"{digest}.pdf"
        path.write_bytes(content)
        _keep(session, digest, content)
        file = File(
            message_id=parent.message_id,
            file_hash=digest,
            storage_path=str(path),
            mime="application/pdf",
            size_bytes=len(content),
        )
        session.add(file)
        session.flush()
    name = re.sub(r"[^\w .()#-]", "_", filename)[:150]
    invoice = Invoice(
        file_id=file.id,
        message_id=parent.message_id,
        filename=name,
        status=InvoiceStatus.RECEIVED,
    )
    session.add(invoice)
    session.flush()
    system = SimpleNamespace(name="System", id=None)
    audit(session, system, "split", "invoice", invoice.id, f"from {parent.filename}", file=name)
    return invoice.id


def same_vendor(session, invoice_id: int, user: User, name: str, reason: str) -> list[int]:
    """A person says the name on the page is a company we already have."""
    _need_reason(reason)
    invoice = _invoice(session, invoice_id, InvoiceStatus.EXCEPTION)
    vendor = find_vendor(session, name)
    read = data.current_fields(session, invoice.id).get("vendor_name")
    if vendor is None or read is None or not read.text:
        raise Refused("Choose a vendor from the list.")
    alias = read.text[:200]
    known = select(VendorAlias.id).where(
        VendorAlias.vendor_id == vendor.id, VendorAlias.alias == alias
    )
    if session.scalars(known).first() is None:
        session.add(VendorAlias(vendor_id=vendor.id, alias=alias, source="person"))
        session.flush()
    audit(session, user, "same_vendor", "vendor", vendor.id, reason, alias=alias)
    return [invoice.id]


def approve(session, invoice_id: int, user: User, reason: str, note: str = "") -> list[int]:
    _need_reason(reason)
    invoice = _invoice(session, invoice_id, InvoiceStatus.EXCEPTION)
    fired = {r["id"] for r in (invoice.view or {}).get("rules", [])}
    if invoice.po_id is None:
        raise Refused("Choose a purchase order before approving.")
    blocked = fired & {"VENDOR_UNKNOWN", "VENDOR_BLOCKED", "PO_VENDOR_MISMATCH", "PO_CLOSED"}
    if blocked:
        raise Refused("This cannot be approved over: fix the vendor or the PO first.")
    if invoice.total > APPROVAL_LIMIT and user.role == UserRole.ANALYST:
        raise Refused(f"Above {money(APPROVAL_LIMIT)}: only a lead can approve this.")

    # The gate repeats the duplicate check at the moment of approval.
    found = groups.find_look_alike(session, invoice)
    if found and found[1].forms_group:
        groups.form(session, found[0], invoice, found[1])
        audit(session, user, "approve_blocked", "invoice", invoice.id, reason)
        return []

    po = session.get(PurchaseOrder, invoice.po_id)
    amount = invoice.total if po.amount_basis == "gross" else invoice.net_amount
    ledger.bill(session, invoice, po.id, amount, user.name)
    ledger.refresh_status(session, po)
    # D-78. Approving over a bank or registration change means the person verified it: the
    # record takes the new values, or every later bill from this vendor would be held again.
    verified = set()
    if "VENDOR_BANK_CHANGED" in fired:
        verified.add("bank")
    if "VENDOR_ID_CHANGED" in fired:
        verified |= {"mc", "usdot", "ein"}
    updated = data.learn_vendor_facts(session, invoice, frozenset(verified))
    if updated and verified & set(updated):
        audit(
            session,
            user,
            "update_vendor_facts",
            "vendor",
            invoice.vendor_id,
            reason,
            changed=sorted(verified & set(updated)),
        )
    invoice.approved_at, invoice.approved_by = utcnow(), user.name
    invoice.decision = "approved"
    invoice.overrides = [*(invoice.overrides or []), {"approved": sorted(fired), "by": user.name}]
    if "PO_CONFIRM_INFERRED" in fired:
        session.get(Vendor, invoice.vendor_id).allow_po_inference = True
    left = ledger.balances(session, po)["left"]
    balance = (
        f"{po.po_no} is now over by {money(-left)}" if left < 0 else f"{money(left)} is left on it"
    )
    invoice.view = {
        **(invoice.view or {}),
        "headline": f"Approved by {user.name}",
        "why": f"{reason}. Billed to {po.po_no}; {balance}.",
        "reason": reason,
        "suggested": None,
        "rules": [],
    }
    audit(session, user, "approve", "invoice", invoice.id, reason, note=note, amount=str(amount))
    return []


def reject(session, invoice_id: int, user: User, reason: str, note: str = "") -> list[int]:
    _need_reason(reason)
    invoice = _invoice(
        session,
        invoice_id,
        InvoiceStatus.EXCEPTION,
        InvoiceStatus.DATA_REVIEW,
        InvoiceStatus.EXTRACTION_FAILED,
        InvoiceStatus.STAGE_ERROR,
        InvoiceStatus.RECEIVED,
    )
    ledger.release_all(session, invoice, user.name)
    if invoice.po_id:
        ledger.refresh_status(session, session.get(PurchaseOrder, invoice.po_id))
    problems = [r["text"] for r in (invoice.view or {}).get("rules", [])]
    invoice.status, invoice.decision = InvoiceStatus.REJECTED, "rejected"
    invoice.decision_reason = reason
    dated = f" dated {invoice.invoice_date:%d %b %Y}" if invoice.invoice_date else ""
    total = f" for {money(invoice.total)}" if invoice.total is not None else ""
    detail = f" Details: {'; '.join(problems)}." if problems else ""
    number = invoice.invoice_no or invoice.filename
    invoice.vendor_draft = {
        "text": f"We cannot process invoice {number}{dated}{total}: {reason.lower()}.{detail} "
        "Please send a corrected invoice."
    }
    invoice.view = {
        **(invoice.view or {}),
        "headline": f"Rejected by {user.name}",
        "why": f"{reason}.",
        "reason": reason,
        "suggested": "Send the vendor the note below.",
        "rules": [],
    }
    audit(session, user, "reject", "invoice", invoice.id, reason, note=note)
    return []


SEEN_SIGNATURE = "I can see the signature or stamp"


def reopen(session, invoice_id: int, user: User, reason: str) -> list[int]:
    _need_reason(reason)
    invoice = _invoice(session, invoice_id, InvoiceStatus.REJECTED)
    invoice.status, invoice.vendor_draft = InvoiceStatus.QUEUED, None
    if reason == SEEN_SIGNATURE:  # the person's eyes over the model's, on the record
        invoice.overrides = [*(invoice.overrides or []), {"signed": True, "by": user.name}]
    audit(session, user, "reopen", "invoice", invoice.id, reason)
    return [invoice.id]


_IN_FLIGHT = (InvoiceStatus.EXTRACTING, InvoiceStatus.VALIDATING)


def delete_invoice(session, invoice_id: int, user: User, reason: str) -> list[int]:
    """D-93: move an invoice to the recycle bin. Nothing is erased; nothing compares against it."""
    _need_reason(reason)
    invoice = _invoice(session, invoice_id)
    if invoice.status == InvoiceStatus.DELETED:
        raise Refused("It is already in the recycle bin.")
    if invoice.status in _IN_FLIGHT:
        raise Refused("It is being read right now. Try again in a moment.")
    if invoice.paid_at:
        raise Refused("It is already paid, so it cannot be deleted.")
    if invoice.status == InvoiceStatus.APPROVED and user.role != UserRole.LEAD:
        raise Refused("Only the AP lead can delete an approved invoice.")

    again: list[int] = []
    group = groups.open_group_of(session, invoice.id)
    if group is not None:
        other_id = next(i for i in group.members if i != invoice.id)
        groups.drop_reservation(session, group, user.name)
        for match in session.scalars(
            select(DuplicateMatch).where(DuplicateMatch.group_id == group.id)
        ):
            match.resolution, match.resolved_by = "deleted", user.id
        group.status, group.resolution = GroupStatus.RESOLVED, "deleted"
        group.resolved_by, group.resolved_at, group.reason_code = user.id, utcnow(), reason[:60]
        group.suggestion = {**(group.suggestion or {}), "pending": None}
        other = session.get(Invoice, other_id)
        if other is not None and other.status != InvoiceStatus.DELETED:
            other.payment_hold = False
            if other.status in (InvoiceStatus.DUPLICATE_REVIEW, InvoiceStatus.EXCEPTION):
                again.append(other.id)  # no longer a look-alike: checked afresh
        for waiting in session.scalars(
            select(Invoice).where(Invoice.status == InvoiceStatus.DUPLICATE_REVIEW)
        ):
            if (waiting.view or {}).get("waitingFor") == group.id and waiting.id not in again:
                again.append(waiting.id)

    ledger.release_all(session, invoice, user.name)
    if invoice.po_id:
        ledger.refresh_status(session, session.get(PurchaseOrder, invoice.po_id))
    for job in session.scalars(
        select(Job).where(Job.invoice_id == invoice.id, Job.status == JobStatus.PENDING)
    ):
        job.status, job.last_error = JobStatus.DONE, "invoice deleted"
    audit(
        session,
        user,
        "delete_invoice",
        "invoice",
        invoice.id,
        reason,
        was=str(invoice.status),
    )
    invoice.deleted_from = str(invoice.status)
    invoice.status = InvoiceStatus.DELETED
    invoice.deleted_at, invoice.deleted_by, invoice.deleted_reason = (
        utcnow(),
        user.name,
        reason[:60],
    )
    invoice.approved_at = invoice.approved_by = None
    invoice.payment_hold = False
    return again


def restore_invoice(session, invoice_id: int, user: User, reason: str) -> list[int]:
    """Take an invoice out of the recycle bin; it is checked again from the start."""
    _need_reason(reason)
    invoice = _invoice(session, invoice_id, InvoiceStatus.DELETED)
    audit(session, user, "restore_invoice", "invoice", invoice.id, reason)
    invoice.deleted_at = invoice.deleted_by = invoice.deleted_reason = invoice.deleted_from = None
    invoice.vendor_draft = None
    return [invoice.id]


def reverse(session, invoice_id: int, user: User, reason: str) -> list[int]:
    """E64: an approved, unpaid invoice turns out to be wrong."""
    _need_reason(reason)
    invoice = _invoice(session, invoice_id, InvoiceStatus.APPROVED)
    if invoice.paid_at:
        raise Refused("It is already paid, so the approval cannot be reversed here.")
    ledger.release_all(session, invoice, user.name)
    if invoice.po_id:
        ledger.refresh_status(session, session.get(PurchaseOrder, invoice.po_id))
    invoice.status, invoice.decision = InvoiceStatus.EXCEPTION, "exception"
    invoice.approved_at = invoice.approved_by = None
    invoice.view = {
        **(invoice.view or {}),
        "headline": f"Approval reversed by {user.name}",
        "why": f"{reason}. The amount is back on the PO.",
        "reason": "Approval reversed",
        "suggested": "Approve again or reject.",
        "rules": [],
    }
    audit(session, user, "reverse", "invoice", invoice.id, reason)
    return []


def mark_paid(session, invoice_id: int, user: User) -> list[int]:
    invoice = _invoice(session, invoice_id, InvoiceStatus.APPROVED)
    if invoice.paid_at:
        raise Refused("Already marked as paid.")
    invoice.paid_at = utcnow()
    audit(session, user, "mark_paid", "invoice", invoice.id, "payment cleared")
    return []


def choose_po(session, invoice_id: int, user: User, po_no: str, reason: str) -> list[int]:
    _need_reason(reason)
    invoice = _invoice(session, invoice_id, InvoiceStatus.EXCEPTION)
    po = session.scalars(select(PurchaseOrder).where(PurchaseOrder.po_no == po_no)).first()
    if po is None:
        raise Refused(f"There is no purchase order {po_no}.")
    invoice.overrides = [*(invoice.overrides or []), {"po": po.po_no, "by": user.name}]
    invoice.status = InvoiceStatus.QUEUED
    audit(session, user, "choose_po", "invoice", invoice.id, reason, po=po.po_no)
    return [invoice.id]


TAX_REJECT_REASONS = (
    "Tax charged that we do not owe",
    "Tax missing",
    "Wrong tax rate",
    "Tax included but not stated",
)


def set_pre_tax(session, invoice_id: int, user: User, amount: str, reason: str) -> list[int]:
    """The amount before tax that is compared with the PO, as the person reads the page."""
    _need_reason(reason)
    invoice = _invoice(session, invoice_id, InvoiceStatus.EXCEPTION)
    value = n.money(str(amount))
    if value is None or value <= 0:
        raise Refused("Enter the amount before tax as a number, such as 1000.00.")
    if invoice.total is not None and value > invoice.total:
        raise Refused(
            f"The amount before tax cannot be more than the total, {money(invoice.total)}."
        )
    before = str(invoice.net_amount) if invoice.net_amount is not None else None
    invoice.overrides = [*(invoice.overrides or []), {"net": str(value), "by": user.name}]
    ledger.release_all(session, invoice, user.name)
    invoice.status = InvoiceStatus.QUEUED
    audit(
        session, user, "set_pre_tax", "invoice", invoice.id, reason, before=before, after=str(value)
    )
    return [invoice.id]


def accept_tax(session, invoice_id: int, user: User, reason: str) -> list[int]:
    """The tax as shown is right: the rest of the checks go on."""
    _need_reason(reason)
    invoice = _invoice(session, invoice_id, InvoiceStatus.EXCEPTION)
    invoice.overrides = [*(invoice.overrides or []), {"tax_ok": True, "by": user.name}]
    ledger.release_all(session, invoice, user.name)
    invoice.status = InvoiceStatus.QUEUED
    audit(session, user, "accept_tax", "invoice", invoice.id, reason)
    return [invoice.id]


def save_tax_rules(session, user: User, text: str, reason: str, recheck: bool) -> list[int]:
    """Only the AP lead. Held invoices are checked again if asked; approved ones never are."""
    _need_reason(reason)
    if user.role != UserRole.LEAD:
        raise Refused("Only the AP lead can change the tax rules.")
    before = tax_rules.current(session).version
    try:
        saved = tax_rules.save(session, text, user.name, reason)
    except ValueError as error:
        raise Refused(str(error)) from None
    again = []
    if recheck:
        held = select(Invoice).where(Invoice.status == InvoiceStatus.EXCEPTION)
        for invoice in session.scalars(held):
            ledger.release_all(session, invoice, user.name)
            invoice.status = InvoiceStatus.QUEUED
            again.append(invoice.id)
    audit(
        session,
        user,
        "change_tax_rules",
        "settings",
        "tax_rules",
        reason,
        before=before,
        after=saved.version,
        rechecked=len(again),
    )
    return again


EDITABLE = {
    "vendor_name": "Vendor",
    "invoice_number": "Invoice number",
    "invoice_date": "Invoice date",
    "total_amount": "Total",
    "currency": "Currency",
    "po_number": "PO number",
    "shipment_references": "Shipment reference",
}


def confirm_values(session, invoice_id: int, user: User, values: dict, reason: str) -> list[int]:
    """The person has looked at the page: what they submit is certain (E19, E62)."""
    _need_reason(reason)
    invoice = _invoice(session, invoice_id, InvoiceStatus.DATA_REVIEW, InvoiceStatus.EXCEPTION)
    current = data.current_fields(session, invoice.id)
    changed = {}
    for name in EDITABLE:
        if name not in values:
            continue
        text = (values[name] or "").strip() or None
        if name == "invoice_date" and text and n.parse_date(text) is None:
            raise Refused("Write the date as MM/DD/YYYY or YYYY-MM-DD.")
        if name == "total_amount" and text and n.money(text) is None:
            raise Refused("The total must be a number.")
        old = current.get(name)
        if text != (old.text if old else None):
            changed[name] = [old.text if old else None, text]
        data.set_field(session, invoice.id, name, Value(text, 1.0, "analyst"), edited_by=user.id)
    lines = current.get("line_confidence")
    if lines:
        data.set_field(session, invoice.id, "line_confidence", Value(lines.text, 1.0, "analyst"))
    ledger.release_all(session, invoice, user.name)
    invoice.status = InvoiceStatus.QUEUED
    audit(session, user, "confirm_values", "invoice", invoice.id, reason, changed=changed)
    return [invoice.id]


def recheck(session, invoice_id: int, user: User) -> list[int]:
    invoice = _invoice(session, invoice_id, InvoiceStatus.EXCEPTION)
    invoice.status = InvoiceStatus.QUEUED
    audit(session, user, "recheck", "invoice", invoice.id, "check again")
    return [invoice.id]


# --- duplicate groups -------------------------------------------------------------------------


def group_choices(session, group: DuplicateGroup, user: User):
    older, newer = (session.get(Invoice, i) for i in group.members)
    a, b = data.dup_doc(session, older), data.dup_doc(session, newer)
    match = groups.compare_pair(session, older, newer)
    found = options(
        a,
        b,
        match,
        older_paid=bool(older.paid_at),
    )
    return older, newer, a, b, match, found


def _open_group(session, group_id: int) -> DuplicateGroup:
    group = session.get(DuplicateGroup, group_id)
    if group is None or group.status != GroupStatus.OPEN:
        raise Refused("That group is already settled.")
    return group


def resolve_group(
    session, group_id: int, user: User, action: str, reason: str, note: str = ""
) -> list[int]:
    _need_reason(reason)
    group = _open_group(session, group_id)
    *_, found = group_choices(session, group, user)
    option = next((o for o in found if o.action == action), None)
    if option is None:
        raise Refused("That choice is not available for this group.")
    if option.second_approver:
        group.suggestion = {
            **(group.suggestion or {}),
            "pending": {"action": action, "reason": reason, "note": note, "by": user.name},
        }
        audit(session, user, "propose_resolution", "group", group.id, reason, action=action)
        return []
    return _apply(session, group, user, option, reason, note, second=None)


def second_approval(session, group_id: int, user: User, accept: bool) -> list[int]:
    group = _open_group(session, group_id)
    pending = (group.suggestion or {}).get("pending")
    if not pending:
        raise Refused("Nothing is waiting for approval on this group.")
    if not accept:
        group.suggestion = {**group.suggestion, "pending": None}
        audit(session, user, "decline_resolution", "group", group.id, "declined")
        return []
    *_, found = group_choices(session, group, user)
    option = next(o for o in found if o.action == pending["action"])
    proposer = session.scalars(select(User).where(User.name == pending["by"])).one()
    return _apply(session, group, proposer, option, pending["reason"], pending["note"], second=user)


def _apply(session, group, user, option, reason, note, second) -> list[int]:
    older, newer = (session.get(Invoice, i) for i in group.members)
    groups.drop_reservation(session, group, user.name)
    again: list[int] = []
    for member, other in ((older, newer), (newer, older)):
        fate = option.fate[str(member.id)]
        member.payment_hold = False
        other_name = other.invoice_no or "the other invoice"
        if fate == "rerun":
            member.status = InvoiceStatus.QUEUED
            member.approved_at = member.approved_by = None
            again.append(member.id)
            continue
        if fate == "paid":
            continue
        if fate == "difference":
            delta = member.total - other.total
            po_id = member.po_id or other.po_id
            if po_id is None:
                raise Refused("There is no PO to bill the difference to.")
            ledger.bill(session, member, po_id, delta, user.name)
            member.approved_at, member.approved_by = utcnow(), user.name
            member.view = {
                **(member.view or {}),
                "headline": f"Approved for the difference: {money(delta)}",
                "why": f"{other_name} is paid; only the extra amount is approved. {reason}.",
                "reason": "Difference only",
                "suggested": None,
                "rules": [],
            }
            ledger.refresh_status(session, session.get(PurchaseOrder, po_id))
            continue
        ledger.release_all(session, member, user.name)
        status, headline = {
            "superseded": (InvoiceStatus.SUPERSEDED, f"Superseded by {other_name}"),
            "duplicate": (InvoiceStatus.DUPLICATE, f"Closed: duplicate of {other_name}"),
            "rejected": (InvoiceStatus.REJECTED, "Rejected: one clean invoice requested"),
        }[fate]
        member.status, member.decision = status, status.value
        member.approved_at = member.approved_by = None
        if fate == "rejected":
            member.vendor_draft = {
                "text": f"We received two versions of invoice {older.invoice_no} that disagree. "
                "Please send one corrected invoice."
            }
        member.view = {
            **(member.view or {}),
            "headline": headline,
            "why": f"{user.name}: {reason.lower()}.",
            "reason": headline,
            "suggested": None,
            "rules": [],
        }

    for match in session.scalars(select(DuplicateMatch).where(DuplicateMatch.group_id == group.id)):
        match.resolution, match.resolved_by = option.action, user.id
    group.status, group.resolution = GroupStatus.RESOLVED, option.action
    group.resolved_by, group.resolved_at, group.reason_code = user.id, utcnow(), reason[:60]
    group.second_approver = second.id if second else None
    group.kept_invoice_ids = [int(k) for k, v in option.fate.items() if v in ("rerun", "paid")]
    group.suggestion = {**(group.suggestion or {}), "pending": None, "note": note}
    audit(session, second or user, "resolve", "group", group.id, reason, action=option.action)
    session.flush()

    # Copies that arrived while this group was open are checked now.
    for waiting in session.scalars(
        select(Invoice).where(Invoice.status == InvoiceStatus.DUPLICATE_REVIEW)
    ):
        if (waiting.view or {}).get("waitingFor") == group.id:
            waiting.status = InvoiceStatus.QUEUED
            again.append(waiting.id)
    return again


# --- vendors and purchase orders ----------------------------------------------------------------


def find_vendor(session, name: str) -> Vendor | None:
    wanted = normalise_name(name)
    return next(
        (v for v in session.scalars(select(Vendor)) if normalise_name(v.name) == wanted), None
    )


def add_vendor(session, name: str, user: User) -> Vendor:
    name = " ".join((name or "").split())
    if not normalise_name(name):
        raise Refused("A vendor name is required.")
    vendor = find_vendor(session, name)
    if vendor is None:
        vendor = Vendor(name=name[:200])
        session.add(vendor)
        session.flush()
        audit(session, user, "add_vendor", "vendor", vendor.id, "added", name=vendor.name)
    return vendor


_DOMAIN = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+$")
_REGISTRATIONS = (
    # field, column, label, digits allowed
    ("mc", "mc_number", "MC number", (4, 8)),
    ("usdot", "usdot_number", "USDOT number", (5, 8)),
    ("ein", "ein", "Tax ID (EIN)", (9, 9)),
)


def _digits_only(value) -> str:
    return re.sub(r"\D", "", str(value or ""))


def save_vendor(
    session, form: dict, user: User, fingerprint, existing: int | None = None, recheck=False
) -> list[int]:
    """D-81: the AP lead adds or changes an approved vendor. A bank account number is never
    stored: only its keyed fingerprint and last four digits. Returns invoices to check again."""
    _need_reason(str(form.get("reason") or ""))
    if user.role != UserRole.LEAD:
        raise Refused("Only the AP lead can add or change vendors.")
    name = " ".join(str(form.get("name") or "").split())[:200]
    if not normalise_name(name):
        raise Refused("A vendor name is required.")
    same_name = find_vendor(session, name)
    if existing is None:
        if same_name:
            raise Refused(f"{same_name.name} is already a vendor.")
        vendor = Vendor(name=name)
        session.add(vendor)
        session.flush()
        before = {}
    else:
        vendor = session.get(Vendor, existing)
        if vendor is None:
            raise Refused("There is no such vendor.")
        if same_name and same_name.id != vendor.id:
            raise Refused(f"{same_name.name} is already a vendor.")
        before = _vendor_record(session, vendor)
    others = [v for v in session.scalars(select(Vendor)) if v.id != vendor.id]

    status = str(form.get("status") or "active")
    if status not in {s.value for s in VendorStatus}:
        raise Refused("Status must be active, blocked or inactive.")
    vendor.name, vendor.status = name, VendorStatus(status)
    for key, column, label, (low, high) in _REGISTRATIONS:
        raw = str(form.get(key) or "").strip()
        digits = _digits_only(raw)
        if raw and not low <= len(digits) <= high:
            size = f"{low}" if low == high else f"{low} to {high}"
            raise Refused(f"{label} must have {size} digits.")
        clash = next(
            (v for v in others if digits and _digits_only(getattr(v, column)) == digits), None
        )
        if clash:
            raise Refused(f"{clash.name} already has {label} {digits}.")
        setattr(vendor, column, digits or None)
    domain = str(form.get("domain") or "").strip().lower().removeprefix("www.")
    domain = domain.split("@")[-1]
    if domain and not _DOMAIN.match(domain):
        raise Refused("Email domain should look like lonestardrayage.com.")
    vendor.web_domain = domain or None
    vendor.remit_to = str(form.get("remitTo") or "").strip()[:1000] or None
    vendor.tax_exempt = bool(form.get("taxExempt"))
    vendor.allow_po_inference = bool(form.get("allowInference"))
    bank = _digits_only(form.get("bankAccount")) if form.get("bankAccount") else ""
    if form.get("bankAccount") and not 6 <= len(bank) <= 17:
        raise Refused("A bank account number has 6 to 17 digits.")
    if bank:
        vendor.bank_hash, vendor.bank_last4 = fingerprint(bank), bank[-4:]
    elif form.get("clearBank"):
        vendor.bank_hash = vendor.bank_last4 = None

    wanted = []
    for alias in form.get("aliases") or []:
        alias = " ".join(str(alias).split())[:200]
        if normalise_name(alias) and alias not in wanted and alias != name:
            wanted.append(alias)
    current = {
        a.alias: a
        for a in session.scalars(select(VendorAlias).where(VendorAlias.vendor_id == vendor.id))
    }
    for alias, row in current.items():
        if alias not in wanted:
            session.delete(row)
    for alias in wanted:
        if alias not in current:
            session.add(VendorAlias(vendor_id=vendor.id, alias=alias, source="person"))
    session.flush()

    after = _vendor_record(session, vendor)
    changed = {k: [before.get(k), v] for k, v in after.items() if before.get(k) != v}
    audit(
        session,
        user,
        "add_vendor" if existing is None else "change_vendor",
        "vendor",
        vendor.id,
        str(form["reason"]),
        changed=changed,
    )
    if not recheck:
        return []
    # Invoices held because their vendor was unknown or blocked may now go through.
    again = []
    held = select(Invoice).where(Invoice.status == InvoiceStatus.EXCEPTION)
    for invoice in session.scalars(held):
        fired = {r["id"] for r in (invoice.view or {}).get("rules", [])}
        if fired & {"VENDOR_UNKNOWN", "VENDOR_BLOCKED"}:
            ledger.release_all(session, invoice, user.name)
            invoice.status = InvoiceStatus.QUEUED
            again.append(invoice.id)
    return again


def _vendor_record(session, vendor: Vendor) -> dict:
    """What the audit log keeps of a vendor: the bank only as its last four digits."""
    aliases = sorted(
        session.scalars(select(VendorAlias.alias).where(VendorAlias.vendor_id == vendor.id))
    )
    return {
        "name": vendor.name,
        "status": str(vendor.status),
        "aliases": aliases,
        "mc": vendor.mc_number,
        "usdot": vendor.usdot_number,
        "ein": vendor.ein,
        "domain": vendor.web_domain,
        "remit_to": vendor.remit_to,
        "bank": f"ending {vendor.bank_last4}" if vendor.bank_hash else None,
        "tax_exempt": vendor.tax_exempt,
        "allow_inference": vendor.allow_po_inference,
    }


TERM_KEYS = (
    "issued_on",
    "buyer_name",
    "buyer_email",
    "payment_terms",
    "freight_terms",
    "ship_via",
    "vendor_contact",
    "ship_from",
    "ship_to",
    "description",
    "notes",
)


def _amount(value, label: str, required=False) -> Decimal | None:
    if value in (None, ""):
        if required:
            raise Refused(f"{label} is required.")
        return None
    parsed = n.money(str(value))
    if parsed is None or parsed < 0:
        raise Refused(f"{label} must be a positive number.")
    return parsed


def _number(value, label: str) -> Decimal | None:
    if value in (None, ""):
        return None
    parsed = n.decimal(str(value))
    if parsed is None or parsed < 0:
        raise Refused(f"{label} must be a positive number.")
    return parsed


def _date(value, label: str):
    if not value:
        return None
    parsed = n.parse_date(value)
    if parsed is None:
        raise Refused(f"{label} is not a date.")
    return parsed


def save_po(session, form: dict, user: User, existing: str | None = None) -> str:
    """Create a PO, or change the one called `existing`. Past decisions are not rewritten."""
    reason = form.get("reason") or ("PO created" if existing is None else "")
    _need_reason(reason)
    number = (form.get("po") or existing or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9\-/]{1,49}", number):
        raise Refused("PO number: use letters, digits, - or /.")
    approved = _amount(form.get("approved"), "Approved amount", required=True)
    if approved <= 0:
        raise Refused("Approved amount must be more than zero.")
    valid_from = _date(form.get("validFrom"), "Valid from")
    valid_till = _date(form.get("validTill"), "Valid till")
    if valid_from and valid_till and valid_till < valid_from:
        raise Refused("Valid till is before valid from.")

    clash = session.scalars(select(PurchaseOrder).where(PurchaseOrder.po_no == number)).first()
    if existing is None:
        if clash:
            raise Refused(f"{number} already exists.")
        # PO5521 beside PO-5521 would make every invoice naming either one ambiguous.
        look_alike = session.scalars(
            select(PurchaseOrder).where(PurchaseOrder.po_no_norm == normalise_po_no(number))
        ).first()
        if look_alike:
            raise Refused(f"{look_alike.po_no} already exists; {number} would read the same.")
        vendor = add_vendor(session, form.get("vendor", ""), user)
        po = PurchaseOrder(
            po_no=number,
            po_no_norm=normalise_po_no(number),
            vendor_id=vendor.id,
            approved_amount=approved,
        )
        session.add(po)
    else:
        po = session.scalars(select(PurchaseOrder).where(PurchaseOrder.po_no == existing)).first()
        if po is None:
            raise Refused(f"There is no purchase order {existing}.")
        used = ledger.balances(session, po)
        floor = used["billed"] + used["reserved"]
        if approved < floor:
            raise Refused(f"{money(floor)} is already billed or reserved; it cannot go below that.")
        vendor = add_vendor(session, form.get("vendor", ""), user)
        if vendor.id != po.vendor_id and floor > 0:
            raise Refused("Invoices are already on this PO, so the vendor cannot change.")
        po.vendor_id = vendor.id

    before = None if existing is None else {"approved": str(po.approved_amount)}
    po.approved_amount = approved
    po.currency = n.currency(form.get("currency"))
    po.amount_basis = "gross" if form.get("basis") == "gross" else "net"
    po.valid_from, po.valid_till = valid_from, valid_till
    pct = _number(form.get("tolerancePct"), "Tolerance %")
    rate = _number(form.get("rateThreshold"), "Rate threshold %")
    for value, label in ((pct, "Tolerance %"), (rate, "Rate threshold %")):
        if value is not None and value > 100:
            raise Refused(f"{label} cannot be more than 100.")
    po.tolerance_pct = None if pct is None else pct / 100
    po.tolerance_cap = _amount(form.get("toleranceCap"), "Tolerance cap")
    po.rate_tolerance_pct = None if rate is None else rate / 100
    po.rate_ceiling_only = bool(form.get("rateCeilingOnly"))
    po.requires_itemisation = bool(form.get("requiresItemisation"))
    po.single_shipment = bool(form.get("singleShipment"))
    po.allowed_charge_types = [str(x) for x in form.get("extras") or []]
    po.freight_refs = [str(x).strip() for x in form.get("refs") or [] if str(x).strip()]
    po.terms = {k: str(form[k]).strip()[:2000] for k in TERM_KEYS if str(form.get(k) or "").strip()}
    if form.get("status") in ("closed", "cancelled"):
        po.status = POStatus(form["status"])
    elif po.status in (POStatus.CLOSED, POStatus.CANCELLED):
        po.status = POStatus.OPEN
    session.flush()
    _save_lines(session, po, form.get("lines") or [])
    ledger.refresh_status(session, po)
    audit(
        session,
        user,
        "create_po" if existing is None else "change_po",
        "purchase_order",
        po.po_no,
        reason,
        approved=str(approved),
        before=before,
    )
    return po.po_no


def _save_lines(session, po: PurchaseOrder, rows: list[dict]) -> None:
    current = {x.line_no: x for x in data.po_lines_of(session, po.id)}
    keep = set()
    number = max(current, default=0)
    for row in rows:
        description = " ".join(str(row.get("description") or "").split())
        if not description:
            continue
        line_no = row.get("no")
        line = current.get(line_no)
        if line is None:
            number += 1
            line_no = number
            line = PurchaseOrderLine(po_id=po.id, line_no=line_no)
            session.add(line)
        keep.add(line_no)
        line.description = description[:500]
        line.charge_type = row.get("type") or classify(description)
        line.unit = (row.get("unit") or "").strip()[:20] or None
        line.unit_rate = _number(row.get("rate"), f"Rate for {description}")
        line.max_qty = _number(row.get("maxQty"), f"Maximum quantity for {description}")
        line.max_amount = _amount(row.get("maxAmount"), f"Maximum amount for {description}")
    for line_no, line in current.items():
        if line_no not in keep:
            for item in session.scalars(select(LineItem).where(LineItem.po_line_id == line.id)):
                item.po_line_id = None
            session.flush()
            session.delete(line)
    session.flush()


def next_po_number(session) -> str:
    highest = 5000
    for number in session.scalars(select(PurchaseOrder.po_no)):
        if found := re.search(r"(\d+)$", number):
            highest = max(highest, int(found[1]))
    return f"PO-{highest + 1}"
