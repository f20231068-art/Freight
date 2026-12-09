"""Database rows to the JSON the screens read. Money leaves as decimal strings."""

from datetime import date
from decimal import Decimal

from sqlalchemy import select

from app import ledger, tax_rules
from app.enums import GroupStatus, InvoiceStatus, JobStatus
from app.models import (
    AuditLog,
    DuplicateGroup,
    File,
    Invoice,
    Job,
    Message,
    PurchaseOrder,
    Rule,
    Run,
    RunStep,
    User,
    Vendor,
    VendorAlias,
)
from app.pipeline import actions, data, groups
from app.pipeline.engine import STAGES
from app.rules.charge_types import classify
from app.rules.duplicate_resolution import describe, explain, suggest
from app.rules.duplicates import line_diff, normalise_invoice_no
from app.rules.po_checks import RATE_TOLERANCE, tolerance

_STATUS = {
    InvoiceStatus.RECEIVED: "ready",
    InvoiceStatus.QUEUED: "processing",
    InvoiceStatus.EXTRACTING: "processing",
    InvoiceStatus.VALIDATING: "processing",
    InvoiceStatus.APPROVAL_GATE: "processing",
    InvoiceStatus.EXTRACTION_FAILED: "failed",
    InvoiceStatus.STAGE_ERROR: "failed",
    InvoiceStatus.DATA_REVIEW: "review",
    InvoiceStatus.EXCEPTION: "exception",
    InvoiceStatus.DUPLICATE_REVIEW: "held",
    InvoiceStatus.APPROVED: "approved",
    InvoiceStatus.REJECTED: "rejected",
    InvoiceStatus.DUPLICATE: "duplicate",
    InvoiceStatus.SUPERSEDED: "superseded",
    InvoiceStatus.ON_HOLD: "exception",
    InvoiceStatus.DELETED: "deleted",
}
_FIELDS = (
    ("vendor", "vendor_name", "Vendor"),
    ("number", "invoice_number", "Invoice number"),
    ("date", "invoice_date", "Invoice date"),
    ("total", "total_amount", "Total"),
    ("currency", "currency", "Currency"),
    ("po", "po_number", "PO number"),
    ("ref", "shipment_references", "Shipment reference"),
)


def text(value) -> str | None:
    return (
        None if value is None else format(value, "f") if isinstance(value, Decimal) else str(value)
    )


def iso(value) -> str | None:
    return None if value is None else value.isoformat().replace("+00:00", "Z")


def _stages(session, invoice: Invoice) -> list[dict]:
    run = session.scalars(
        select(Run).where(Run.invoice_id == invoice.id).order_by(Run.id.desc())
    ).first()
    steps: dict[int, RunStep] = {}
    if run:
        # A re-run keeps the reading stages of the run before it.
        for older in session.scalars(
            select(RunStep)
            .join(Run, Run.id == RunStep.run_id)
            .where(Run.invoice_id == invoice.id, RunStep.stage < run.from_stage)
            .order_by(RunStep.run_id)
        ):
            steps[older.stage] = older
        for step in session.scalars(select(RunStep).where(RunStep.run_id == run.id)):
            steps[step.stage] = step
    rows = []
    for index, name in enumerate(STAGES):
        step = steps.get(index)
        state = step.status if step else ("done" if index == 0 else "waiting")
        if invoice.status == InvoiceStatus.QUEUED and run and index >= run.from_stage:
            step, state = None, "waiting"
        rows.append(
            {
                "name": name,
                "state": state,
                "found": (step.output_json or {}).get("found") if step else None,
                "ms": step.duration_ms if step else None,
            }
        )
    return rows


def invoice_view(session, invoice: Invoice) -> dict:
    view = invoice.view or {}
    fields = data.current_fields(session, invoice.id)
    message = session.get(Message, invoice.message_id)
    uploader = session.get(User, message.uploaded_by) if message.uploaded_by else None
    vendor = session.get(Vendor, invoice.vendor_id) if invoice.vendor_id else None
    po = session.get(PurchaseOrder, invoice.po_id) if invoice.po_id else None
    status = _STATUS[invoice.status]
    rules = view.get("rules", []) if status != "processing" else []
    to_check = {r["field"] for r in rules if r.get("kind") == "review"}
    checks = view.get("lineChecks", {})
    group = groups.open_group_of(session, invoice.id) or next(
        (
            g
            for g in session.scalars(select(DuplicateGroup).order_by(DuplicateGroup.id.desc()))
            if invoice.id in g.members
        ),
        None,
    )
    read_vendor = fields.get("vendor_name")

    def shown(key, name):
        value = fields.get(name)
        if value is None or value.text is None:
            return None
        if key == "total" and invoice.total is not None:
            return f"${invoice.total:,.2f}"
        if key == "date" and invoice.invoice_date:
            return invoice.invoice_date.strftime("%d %b %Y")
        return value.text

    headline = view.get("headline") or {
        "ready": "Ready to process",
        "processing": "Checking this invoice",
    }.get(status, "Held")
    why = view.get("why") or (
        "The file has been received. Processing has not started." if status == "ready" else ""
    )
    return {
        "id": str(invoice.id),
        "file": invoice.filename,
        "vendor": vendor.name
        if vendor
        else (read_vendor.text if read_vendor and read_vendor.text else invoice.filename),
        "vendorKnown": vendor is not None,
        "number": invoice.invoice_no,
        "issued": iso(invoice.invoice_date),
        "received": iso(message.received_at),
        "channel": str(message.channel),
        # For mail, the address it came from.
        "uploadedBy": message.sender or (uploader.name if uploader else "System"),
        "amount": text(invoice.total),
        "tax": text(invoice.tax),
        "beforeTax": text(invoice.net_amount),
        "status": status,
        "po": po.po_no if po else None,
        "poMethod": invoice.po_match_method,
        "reason": view.get("reason")
        or ("Not processed yet" if status == "ready" else "Processing"),
        "headline": headline,
        "why": why,
        "suggested": view.get("suggested"),
        "vendorGuess": view.get("vendorGuess"),
        "rules": [{"id": r["id"], "text": r["text"], "field": r["field"]} for r in rules],
        "balance": view.get("balance"),
        "lines": [
            {
                "description": row.description,
                "type": classify(row.description or ""),
                "qty": text(row.qty),
                "rate": text(row.unit_price),
                "amount": text(row.amount),
                "onPo": (checks.get(str(i)) or [None, None])[0],
                "poLine": (checks.get(str(i)) or [None, None])[1],
            }
            for i, row in enumerate(data.lines_of(session, invoice.id))
        ],
        "stages": _stages(session, invoice),
        "fields": [
            {
                "key": key,
                "label": label,
                "value": shown(key, name),
                "raw": fields[name].text if name in fields else None,
                "name": name,
                "confidence": int(fields[name].confidence * 100) if name in fields else None,
                "check": key in to_check,
            }
            for key, name, label in _FIELDS
        ]
        if fields
        else [],
        "allocation": view.get("allocation", []),
        "candidates": view.get("candidates", []) if status == "exception" else [],
        "vendorNote": (invoice.vendor_draft or {}).get("text") if status == "rejected" else None,
        "group": groups.label(group.id) if group else None,
        "approvedAt": iso(invoice.approved_at),
        "approvedBy": invoice.approved_by,
        "approvedAmount": text(invoice.approved_amount) if status == "approved" else None,
        "paidAt": iso(invoice.paid_at),
        "rejectedBecause": view.get("reason") if status == "rejected" else None,
        "pages": session.get(File, invoice.file_id).pages if invoice.file_id else None,
    }


def group_view(session, group: DuplicateGroup, me: User) -> dict:
    older, newer, a, b, match, found = actions.group_choices(session, group, me)
    extra = group.suggestion or {}
    was = extra.get("was") or ["", ""]
    older_paid = bool(older.paid_at)
    action, why = suggest(a, b, match, older_paid=older_paid)

    def printed(invoice, doc):
        return {
            "vendor": session.get(Vendor, invoice.vendor_id).name if invoice.vendor_id else None,
            "number": normalise_invoice_no(doc.number)[0],
            "date": doc.invoice_date,
            "total": doc.total,
            "po": doc.po_number,
            "ref": ",".join(doc.freight_refs) or None,
        }

    left, right = printed(older, a), printed(newer, b)
    both = [k for k in left if left[k] is not None and right[k] is not None]
    decision = None
    if pending := extra.get("pending"):
        decision = {**pending, "waiting": True}
    elif group.status != GroupStatus.OPEN:
        resolver = session.get(User, group.resolved_by) if group.resolved_by else None
        decision = {
            "action": group.resolution,
            "reason": group.reason_code,
            "note": extra.get("note") or "",
            "by": resolver.name if resolver else "",
            "waiting": False,
        }
    return {
        "id": groups.label(group.id),
        "vendor": left["vendor"] or older.filename,
        "label": match.label if match.forms_group else "possible",
        "score": match.score,
        "rules": list(match.hard_rules),
        "note": explain(a, b, match),
        "difference": text((b.total or 0) - (a.total or 0)),
        "members": [
            {"id": str(older.id), "was": was[0], "locked": older_paid},
            {"id": str(newer.id), "was": was[1], "locked": False},
        ],
        "signals": [
            {
                "key": s.key,
                "label": s.label,
                "earned": s.earned,
                "possible": s.possible,
                "available": s.available,
                "detail": s.detail,
            }
            for s in match.signals
        ],
        "diff": [
            {
                "status": r.status,
                "description": r.description,
                "older": text(r.older),
                "newer": text(r.newer),
            }
            for r in line_diff(a, b)
        ],
        "sameFields": [k for k in both if left[k] == right[k]],
        "differentFields": [k for k in both if left[k] != right[k]],
        "suggestion": {"action": action, "why": why},
        "options": [
            {
                "action": o.action,
                "secondApprover": list(o.second_approver),
                "effects": describe(o, a, b),
                "fate": o.fate,
            }
            for o in found
        ],
        **({"decision": decision} if decision else {}),
    }


def po_view(session, po: PurchaseOrder, today: date) -> dict:
    totals = ledger.balances(session, po)
    vendor = session.get(Vendor, po.vendor_id)
    invoices = []
    for invoice in session.scalars(
        select(Invoice)
        .where(Invoice.po_id == po.id, Invoice.status != InvoiceStatus.DELETED)
        .order_by(Invoice.id.desc())
    ):
        if invoice.status == InvoiceStatus.APPROVED:
            counted = "paid" if invoice.paid_at else "unpaid"
            amount = invoice.approved_amount
        else:
            counted = (
                "held"
                if invoice.status in (InvoiceStatus.EXCEPTION, InvoiceStatus.DUPLICATE_REVIEW)
                else None
            )
            amount = invoice.total
            # An invoice bigger than what is left holds none of the PO's money.
            if (
                invoice.status == InvoiceStatus.EXCEPTION
                and totals["reserved"]
                == (ledger.balances(session, po, ignoring=invoice.id)["reserved"])
            ):
                counted = "unreserved"
        invoices.append(
            {
                "id": str(invoice.id),
                "number": invoice.invoice_no or invoice.filename,
                "status": _STATUS[invoice.status],
                "amount": text(amount),
                "counted": counted,
                "date": iso(invoice.invoice_date),
            }
        )
    days = (po.valid_till - today).days if po.valid_till else None
    status = str(po.status)
    changes = session.scalars(
        select(AuditLog)
        .where(AuditLog.object_type == "purchase_order", AuditLog.object_id == po.po_no)
        .order_by(AuditLog.id.desc())
    ).all()
    return {
        "po": po.po_no,
        "vendor": vendor.name,
        "currency": po.currency,
        "approved": text(totals["approved"]),
        "billed": text(totals["billed"]),
        "paid": text(totals["paid"]),
        "unpaid": text(totals["unpaid"]),
        "reserved": text(totals["reserved"]),
        "available": text(totals["left"]),
        "validFrom": iso(po.valid_from),
        "validTill": iso(po.valid_till),
        "daysLeft": days,
        "ended": days is not None and days < 0,
        "status": status,
        "basis": str(po.amount_basis),
        "tolerance": text(tolerance(data.po_snapshot(session, po), totals["left"])),
        "tolerancePct": text((po.tolerance_pct * 100).normalize())
        if po.tolerance_pct is not None
        else None,
        "toleranceCap": text(po.tolerance_cap),
        "rateThreshold": format(
            (
                (po.rate_tolerance_pct if po.rate_tolerance_pct is not None else RATE_TOLERANCE)
                * 100
            ).normalize(),
            "f",
        ),
        "rateCeilingOnly": po.rate_ceiling_only,
        "requiresItemisation": po.requires_itemisation,
        "singleShipment": po.single_shipment,
        "refs": po.freight_refs or [],
        "extras": po.allowed_charge_types or [],
        "terms": po.terms or {},
        # Every saved change after creation is a new revision.
        "revision": sum(1 for a in changes if a.action == "change_po"),
        "lines": [
            {
                "no": x.line_no,
                "type": x.charge_type,
                "description": x.description,
                "unit": x.unit,
                "rate": text(x.unit_rate),
                "maxQty": text(x.max_qty),
                "maxAmount": text(x.max_amount),
            }
            for x in data.po_lines_of(session, po.id)
        ],
        "invoices": invoices,
        "history": [
            {"at": iso(row.at), "actor": row.actor, "action": row.action, "reason": row.reason_code}
            for row in changes
        ],
    }


def tax_rules_view(session, checking: bool) -> dict:
    rules = tax_rules.current(session)
    history = session.scalars(
        select(Rule).where(Rule.rule_id == tax_rules.RULE_ID).order_by(Rule.version.desc())
    ).all()
    held = session.scalars(select(Invoice.id).where(Invoice.status == InvoiceStatus.EXCEPTION))
    return {
        "text": rules.text,
        "version": rules.version,
        "maxRate": text(rules.max_rate),
        "fuelMaxRate": text(rules.fuel_max_rate),
        "checking": checking,
        "held": len(held.all()),
        "history": [
            {"version": r.version, "by": r.changed_by, "reason": r.reason, "at": iso(r.active_from)}
            for r in history
        ]
        + [{"version": 0, "by": None, "reason": "As written in docs/TAX_RULES.md", "at": None}],
    }


def vendors_view(session) -> dict:
    """D-81: the approved vendors, what identifies each, and names held as unknown."""
    aliases: dict[int, list[str]] = {}
    for row in session.scalars(select(VendorAlias).order_by(VendorAlias.alias)):
        aliases.setdefault(row.vendor_id, []).append(row.alias)
    pos: dict[int, list[PurchaseOrder]] = {}
    for po in session.scalars(select(PurchaseOrder)):
        pos.setdefault(po.vendor_id, []).append(po)
    invoices: dict[int, list[Invoice]] = {}
    unknown: dict[str, list[str]] = {}
    live = select(Invoice).where(Invoice.status != InvoiceStatus.DELETED)
    for invoice in session.scalars(live.order_by(Invoice.id.desc())):
        if invoice.vendor_id:
            invoices.setdefault(invoice.vendor_id, []).append(invoice)
        elif invoice.status == InvoiceStatus.EXCEPTION:
            fired = {r["id"] for r in (invoice.view or {}).get("rules", [])}
            read = data.current_fields(session, invoice.id).get("vendor_name")
            if "VENDOR_UNKNOWN" in fired and read and read.text:
                unknown.setdefault(read.text, []).append(str(invoice.id))
    rows = []
    for v in session.scalars(select(Vendor).order_by(Vendor.name)):
        mine = invoices.get(v.id, [])
        approved = [i for i in mine if i.status == InvoiceStatus.APPROVED]
        rows.append(
            {
                "id": str(v.id),
                "name": v.name,
                "status": str(v.status),
                "aliases": aliases.get(v.id, []),
                "mc": v.mc_number,
                "usdot": v.usdot_number,
                "ein": v.ein,
                "domain": v.web_domain,
                "remitTo": v.remit_to,
                "bankLast4": v.bank_last4 if v.bank_hash else None,
                "taxExempt": v.tax_exempt,
                "allowInference": v.allow_po_inference,
                "openPos": sum(
                    str(p.status) in ("open", "partially_billed") for p in pos.get(v.id, [])
                ),
                "pos": len(pos.get(v.id, [])),
                "invoices": len(mine),
                "held": sum(
                    i.status in (InvoiceStatus.EXCEPTION, InvoiceStatus.DATA_REVIEW) for i in mine
                ),
                "approvedTotal": text(
                    sum((i.approved_amount or Decimal(0) for i in approved), Decimal("0.00"))
                ),
                "lastInvoice": iso(max((i.created_at for i in mine), default=None)),
            }
        )
    return {
        "vendors": rows,
        "unknown": [
            {"name": name, "invoices": ids}
            for name, ids in sorted(unknown.items(), key=lambda x: (-len(x[1]), x[0].lower()))
        ],
    }


def state(session, me: User, today: date) -> dict:
    everything = session.scalars(select(Invoice).order_by(Invoice.id.desc())).all()
    invoices = [i for i in everything if i.status != InvoiceStatus.DELETED]
    binned = sorted(
        (i for i in everything if i.status == InvoiceStatus.DELETED),
        key=lambda i: i.deleted_at or i.created_at,
        reverse=True,
    )
    return {
        "invoices": [invoice_view(session, i) for i in invoices],
        "bin": [
            {
                **invoice_view(session, i),
                "deletedAt": iso(i.deleted_at),
                "deletedBy": i.deleted_by,
                "deletedReason": i.deleted_reason,
                "deletedFrom": i.deleted_from,
            }
            for i in binned
        ],
        "groups": [
            group_view(session, g, me)
            for g in session.scalars(select(DuplicateGroup).order_by(DuplicateGroup.id.desc()))
        ],
        "pos": [
            po_view(session, p, today)
            for p in session.scalars(select(PurchaseOrder).order_by(PurchaseOrder.po_no))
        ],
        "vendors": [v.name for v in session.scalars(select(Vendor).order_by(Vendor.name))],
        "users": [
            {"name": u.name, "role": str(u.role)}
            for u in session.scalars(select(User).order_by(User.id))
        ],
        "me": me.name,
        "nextPo": actions.next_po_number(session),
        "busy": session.scalars(
            select(Job.id).where(Job.status.in_((JobStatus.PENDING, JobStatus.RUNNING)))
        ).first()
        is not None,
    }
