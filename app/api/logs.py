"""Everything that happened to one invoice, step by step, from the stored records.

Per-step rules and notes come from the run that produced them. Values, scores and balances are
the ones on record for the invoice now.
"""

from sqlalchemy import or_, select

from app.api.views import _FIELDS, _STATUS, iso, text
from app.models import (
    AuditLog,
    DuplicateGroup,
    DuplicateMatch,
    File,
    Invoice,
    InvoiceField,
    Message,
    POLedgerEntry,
    PurchaseOrder,
    Run,
    RunStep,
    User,
    Vendor,
)
from app.pipeline import data, groups
from app.pipeline.engine import APPROVAL_LIMIT, STAGES, STALE_DAYS
from app.rules.duplicates import money

ABOUT = (
    "The original file is stored unchanged, with where it came from.",
    "Is it a real PDF that is not empty, locked, damaged or too large?",
    "Has exactly this file been received before?",
    "Does the file hold more than one invoice? If so it is split, one each.",
    "Sarvam Document AI reads every value from the page. Gemini looks at each page for a "
    "signature, stamp or named sign-off. Jev checks anything that looks unpayable or missing.",
    "Dates, amounts, currency and references are put into one standard form.",
    "A signature, stamp or named sign-off on some page, and the vendor, invoice number, date, "
    "total and charge lines each read with at least 70% confidence.",
    "Quantity times rate must give each amount, and the lines plus tax must give the total "
    "(within $1).",
    "The vendor must be on file and active, with unchanged bank details.",
    "Compared with earlier invoices. A close enough match holds both until a person chooses.",
    "Which purchase order is this for? The company must match; items, shipment reference, rates, "
    "dates and balance are then scored.",
    "Each charge against the PO's rates and allowed extras, and the amount against what is left.",
    f"Dates (not in the future, not older than {STALE_DAYS} days), tax, and the "
    f"{money(APPROVAL_LIMIT)} approval limit.",
    "Approved automatically only when a PO matched, nothing was flagged and Jev's second look "
    "raised nothing.",
)

HOW = {
    "text_layer": "Text inside the PDF",  # invoices read before D-73
    "sarvam": "Sarvam Document AI",
    "sample": "Sample data",
    "jev": "Jev",
    "gemini": "Gemini",
    "person": "A person",
}
EVENTS = {
    "upload": "Uploaded",
    "receive": "Received by email",
    "approve": "Approved",
    "approve_blocked": "Approval stopped: a look-alike arrived",
    "reject": "Rejected",
    "reopen": "Reopened",
    "reverse": "Approval reversed",
    "mark_paid": "Marked as paid",
    "split": "Cut from a file holding several invoices",
    "mark_paid_refused": "Payment refused",
    "choose_po": "PO chosen",
    "confirm_values": "Values confirmed",
    "recheck": "Check again requested",
    "propose_resolution": "Duplicate choice sent for a second approval",
    "decline_resolution": "Duplicate choice sent back",
    "resolve": "Duplicate settled",
}
MOVEMENTS = {"reserve": "reserved", "release": "released", "bill": "billed", "reverse": "reversed"}
TRIGGERS = {
    "upload": "Upload",
    "email": "Email",
    "process": "Process button",
    "recheck": "Check again",
}


def _fields(session, invoice: Invoice) -> list[list[str]]:
    current = data.current_fields(session, invoice.id)
    rows = []
    for _key, name, label in _FIELDS:
        value = current.get(name)
        if value is None or value.text is None:
            rows.append([label, "Not on the page", "", ""])
        else:
            how = HOW.get(value.extractor, value.extractor.replace("_", " "))
            rows.append([label, value.text, f"{int(value.confidence * 100)}%", how])
    return rows


def _lines(session, invoice: Invoice) -> list[list[str]]:
    return [
        [
            row.description or "",
            text(row.qty) or "",
            money(row.unit_price) if row.unit_price is not None else "",
            money(row.amount) if row.amount is not None else "",
        ]
        for row in data.lines_of(session, invoice.id)
    ]


def _table(head: list[str], rows: list[list[str]], title: str | None = None) -> dict | None:
    return {"title": title, "head": head, "rows": rows} if rows else None


def _received(session, invoice: Invoice, message: Message, file: File | None) -> list[list[str]]:
    uploader = session.get(User, message.uploaded_by) if message.uploaded_by else None
    facts = [["How it arrived", "By email" if message.channel == "email" else "Uploaded"]]
    if message.channel == "email":
        facts += [["From", message.sender or "Unknown"], ["Subject", message.subject or "(none)"]]
    else:
        facts.append(["Uploaded by", uploader.name if uploader else "System"])
    facts += [["Received", iso(message.received_at)], ["File name", invoice.filename or ""]]
    if file:
        facts += [
            ["Size", f"{file.size_bytes / 1024:,.1f} KB"],
            ["Fingerprint (SHA-256)", file.file_hash],
        ]
    return facts


def _step_detail(session, invoice: Invoice, stage: int, message, file) -> tuple[list, list]:
    """(label and value pairs, tables) for one stage."""
    view = invoice.view or {}
    facts: list[list[str]] = []
    tables: list[dict | None] = []
    if stage == 0:
        facts = _received(session, invoice, message, file)
    elif stage == 1 and file:
        if file.pages:
            facts = [
                ["Pages", str(file.pages)],
                ["Text inside the PDF", "Yes" if file.has_text_layer else "No: a scanned image"],
            ]
    elif stage == 4:
        tables = [
            _table(["Value", "Read as", "Confidence", "Read by"], _fields(session, invoice)),
            _table(["Charge", "Qty", "Rate", "Amount"], _lines(session, invoice), "Charge lines"),
        ]
        edits = session.scalars(
            select(InvoiceField)
            .where(InvoiceField.invoice_id == invoice.id, InvoiceField.edited_by.is_not(None))
            .order_by(InvoiceField.id)
        )
        tables.append(
            _table(
                ["Value", "Changed to", "By"],
                [
                    [e.field.replace("_", " "), e.value or "", session.get(User, e.edited_by).name]
                    for e in edits
                ],
                "Corrected by a person",
            )
        )
    elif stage in (5, 7) and invoice.total is not None:
        facts = [
            ["Invoice date", iso(invoice.invoice_date) or "Not read"],
            ["Currency", invoice.currency or ""],
            ["Subtotal", money(invoice.subtotal) if invoice.subtotal is not None else "Not shown"],
            ["Tax", money(invoice.tax) if invoice.tax is not None else "None"],
            ["Total", money(invoice.total)],
        ]
        if stage == 7 and invoice.net_amount is not None:
            facts.append(["Amount before tax", money(invoice.net_amount)])
    elif stage == 8 and invoice.vendor_id:
        vendor = session.get(Vendor, invoice.vendor_id)
        facts = [["Matched vendor", vendor.name], ["Vendor status", str(vendor.status)]]
    elif stage == 9:
        rows = []
        for match in session.scalars(
            select(DuplicateMatch)
            .where(
                or_(
                    DuplicateMatch.invoice_id == invoice.id,
                    DuplicateMatch.matched_invoice_id == invoice.id,
                )
            )
            .order_by(DuplicateMatch.id)
        ):
            mine = match.invoice_id == invoice.id
            other = session.get(Invoice, match.matched_invoice_id if mine else match.invoice_id)
            signals = ", ".join(
                f"{key.replace('_', ' ')} +{earned}"
                for key, earned in (match.signals_json or {}).items()
                if earned
            )
            rows.append(
                [
                    other.invoice_no or other.filename,
                    f"{match.score} of 100",
                    match.hard_rule or "",
                    signals,
                ]
            )
        tables = [_table(["Compared with", "Score", "Hard rule", "What matched"], rows)]
    elif stage == 10:
        rows = [
            [
                a["po"],
                f"{a['score']} of 100",
                a.get("blocker") or "",
                "; ".join(c["detail"] for c in a.get("criteria", [])),
            ]
            for a in view.get("allocation", [])
        ]
        tables = [_table(["Purchase order", "Score", "Ruled out because", "Details"], rows)]
        if invoice.po_id:
            po = session.get(PurchaseOrder, invoice.po_id)
            facts = [["Chosen", f"{po.po_no} ({invoice.po_match_method})"]]
    elif stage == 11:
        balance = view.get("balance")
        if balance:
            facts = [
                ["PO", balance["po"]],
                ["Approved on the PO", money_text(balance["approved"])],
                ["Already billed", money_text(balance["billed"])],
                ["Reserved by others", money_text(balance["reserved"])],
                ["Available", money_text(balance["available"])],
                ["This invoice", money_text(balance["invoice"])],
                ["Left afterwards", money_text(balance["after"])],
            ]
        words = {
            "matched": "On the PO",
            "type_allowed": "Allowed extra",
            "uncovered": "Not on the PO",
            "unverified": "Could not confirm",
        }
        checks = view.get("lineChecks", {})
        rows = []
        for index, row in enumerate(data.lines_of(session, invoice.id)):
            status, po_line = checks.get(str(index)) or [None, None]
            if status:
                rows.append([row.description or "", words.get(status, status), str(po_line or "")])
        tables = [_table(["Charge", "Result", "PO line"], rows)]
    elif stage == 13:
        if invoice.approved_at:
            facts = [
                ["Approved by", invoice.approved_by],
                ["Approved at", iso(invoice.approved_at)],
            ]
        movements = session.scalars(
            select(POLedgerEntry)
            .where(POLedgerEntry.invoice_id == invoice.id)
            .order_by(POLedgerEntry.id)
        )
        tables = [
            _table(
                ["When", "Money", "PO", "By"],
                [
                    [
                        iso(m.at),
                        f"{money(m.amount)} {MOVEMENTS.get(str(m.movement), str(m.movement))}",
                        session.get(PurchaseOrder, m.po_id).po_no,
                        m.actor,
                    ]
                    for m in movements
                ],
                "Movements on the purchase order",
            )
        ]
    return facts, [t for t in tables if t]


def money_text(value: str) -> str:
    from decimal import Decimal

    return money(Decimal(value))


def invoice_logs(session, invoice: Invoice) -> dict:
    message = session.get(Message, invoice.message_id)
    file = session.get(File, invoice.file_id) if invoice.file_id else None
    runs = list(session.scalars(select(Run).where(Run.invoice_id == invoice.id).order_by(Run.id)))
    latest: dict[int, tuple[Run, RunStep]] = {}
    for run in runs:
        # A re-run replaces everything from where it started and keeps what came before.
        latest = {k: v for k, v in latest.items() if k < run.from_stage}
        for step in session.scalars(select(RunStep).where(RunStep.run_id == run.id)):
            latest[step.stage] = (run, step)

    steps = []
    for index, name in enumerate(STAGES):
        run, step = latest.get(index, (None, None))
        output = (step.output_json or {}) if step else {}
        facts, tables = ([], [])
        # Stage 0 is known even before processing; later stages only once they have run.
        if step or index == 0:
            facts, tables = _step_detail(session, invoice, index, message, file)
        steps.append(
            {
                "name": name,
                "about": ABOUT[index],
                "state": step.status if step else ("done" if index == 0 else "waiting"),
                "found": output.get("found"),
                "ms": step.duration_ms if step else None,
                "at": iso(run.started_at) if run else None,
                "rules": output.get("rules", []),
                "notes": output.get("notes", []),
                "facts": facts,
                "tables": tables,
            }
        )

    mine = {g.id for g in session.scalars(select(DuplicateGroup)) if invoice.id in g.members}
    events = [
        {
            "at": iso(row.at),
            "who": row.actor,
            "what": EVENTS.get(row.action, row.action.replace("_", " ")),
            "detail": ". ".join(x for x in (row.reason_code, row.note) if x),
        }
        for row in session.scalars(select(AuditLog).order_by(AuditLog.id))
        if (row.object_type == "invoice" and row.object_id == str(invoice.id))
        or (row.object_type == "group" and row.object_id in {str(g) for g in mine})
    ]
    events += [
        {
            "at": iso(run.started_at),
            "who": "System",
            "what": f"Checks started: {TRIGGERS.get(run.trigger, run.trigger)}",
            "detail": f"From step {run.from_stage + 1}, {STAGES[run.from_stage]}. "
            f"Ended: {run.status}.",
        }
        for run in runs
    ]
    view = invoice.view or {}
    return {
        "id": str(invoice.id),
        "file": invoice.filename,
        "number": invoice.invoice_no,
        "status": _STATUS[invoice.status],
        "paidAt": iso(invoice.paid_at),
        "amount": text(invoice.total),
        "headline": view.get("headline") or "Not processed yet",
        "why": view.get("why") or "",
        "rules": view.get("rules", []),
        "groups": [groups.label(g) for g in sorted(mine)],
        "steps": steps,
        "events": sorted(events, key=lambda e: e["at"]),
    }
