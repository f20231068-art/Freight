"""Write the sample data the front end runs on until the API exists.

    uv run python -m scripts.make_ui_sample

Every company and invoice here is fictional. PO matching, PO scores and PO balances come from the
real rule engine, and so do duplicate scores, notes and choices, so the screens show what it
decides. The other pipeline stages are not built yet and their text is illustrative.
"""

import json
from dataclasses import replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from app.rules.charge_types import classify
from app.rules.duplicate_resolution import describe, explain, options, suggest
from app.rules.duplicates import DupDoc, compare, line_diff, normalise_invoice_no
from app.rules.po_checks import RATE_TOLERANCE, tolerance
from app.rules.po_match import check_po
from app.rules.types import PO, Invoice, InvoiceLine, POLine, Vendor

OUT = Path(__file__).resolve().parent.parent / "web" / "src" / "sample" / "data.json"
D = Decimal
TODAY = date(2026, 12, 7)  # the day the sample is set on

STAGES = [
    "Intake",
    "File checks",
    "Exact copy check",
    "Document type",
    "Reading",
    "Tidying values",
    "Completeness",
    "Arithmetic",
    "Vendor",
    "Look-alike check",
    "PO match",
    "Tolerance and balance",
    "Policy checks",
    "Approval",
]
PO_MATCH, BALANCE = 10, 11
DURATIONS = [40, 120, 15, 210, 3400, 30, 12, 9, 65, 180, 90, 25, 18, 40]


def money(value: Decimal) -> str:
    return f"${value:,.2f}"


def line(description, amount, qty=None, unit=None, price=None):
    return InvoiceLine(
        description,
        D(amount),
        None,
        None if qty is None else D(qty),
        unit,
        None if price is None else D(price),
    )


def lane_po(po_no, vendor_id, lane, rate, approved, billed="0", **extra):
    return PO(
        po_no=po_no,
        vendor_id=vendor_id,
        approved_amount=D(approved),
        billed=D(billed),
        status="partially_billed" if D(billed) else "open",
        lines=(
            POLine(1, "base_rate", f"Linehaul {lane}", unit="load", unit_rate=D(rate)),
            POLine(2, "fuel_surcharge", "Fuel surcharge"),
        ),
        allowed_charge_types=("detention",),
        **extra,
    )


WINDOW = {"valid_from": date(2026, 10, 1), "valid_till": date(2026, 12, 31)}

POS = (
    lane_po(
        "PO-5521",
        "acme",
        "Chicago to Dallas",
        "9000",
        "10000",
        "730",
        freight_refs=("LOAD-4471",),
        **WINDOW,
    ),
    lane_po("PO-5488", "acme", "Chicago to Atlanta", "7800", "15600", **WINDOW),
    lane_po(
        "PO-5390",
        "acme",
        "Chicago to Dallas",
        "8600",
        "9500",
        valid_from=date(2026, 7, 1),
        valid_till=date(2026, 9, 30),
    ),
    PO(
        po_no="PO-5602",
        vendor_id="lonestar",
        approved_amount=D("5800"),
        billed=D("2900"),
        status="partially_billed",
        lines=(
            POLine(1, "drayage", "Drayage Port of Houston to Katy", "load", D("1200")),
            POLine(2, "chassis", "Chassis", None, None),
            POLine(3, "fuel_surcharge", "Fuel surcharge", None, None),
        ),
        **WINDOW,
    ),
    lane_po("PO-5710", "greatlakes", "Detroit to Columbus", "2150", "8600", **WINDOW),
    lane_po("PO-5744", "greatlakes", "Detroit to Columbus", "2150", "6450", **WINDOW),
    lane_po("PO-5801", "prairie", "Omaha to Denver", "9000", "10500", **WINDOW),
)

NAMES = {
    "acme": "Acme Trucking",
    "lonestar": "Lone Star Drayage",
    "greatlakes": "Great Lakes Carriers",
    "blueridge": "Blue Ridge Haulage",
    "cascade": "Cascade Freight",
    "prairie": "Prairie Line Logistics",
}


def stages(stopped: int | None, state: str, notes: dict[int, str], upto: int = 14):
    rows = []
    for index, name in enumerate(STAGES):
        if stopped is not None and index == stopped:
            status = state
        elif (stopped is not None and index > stopped) or index >= upto:
            status = "waiting"
        else:
            status = "done"
        found = notes.get(index) if status != "waiting" else None
        rows.append(
            {
                "name": name,
                "state": status,
                "found": found,
                "ms": DURATIONS[index] if status in ("done", "flagged") else None,
            }
        )
    return rows


def fields(number, issued, vendor, total, po_number, refs, low=None):
    low = low or {}
    rows = [
        ("vendor", "Vendor", vendor, 99),
        ("number", "Invoice number", number, 99),
        ("date", "Invoice date", issued.strftime("%d %b %Y") if issued else None, 98),
        ("total", "Total", money(total) if total is not None else None, 99),
        ("currency", "Currency", "USD", 99),
        ("po", "PO number", po_number, 99),
        ("ref", "Shipment reference", ", ".join(refs) or None, 97),
    ]
    return [
        {
            "key": key,
            "label": label,
            "value": value,
            "confidence": None if value is None else low.get(key, confidence),
            "check": key in low,
        }
        for key, label, value, confidence in rows
    ]


def allocation_rows(result):
    return [
        {
            "po": a.po_no,
            "score": a.score,
            "blocker": a.blocker,
            "criteria": [
                {
                    "key": c.key,
                    "earned": f"{c.earned.quantize(D('1'), rounding=ROUND_HALF_UP)}",
                    "possible": c.possible,
                    "detail": c.detail,
                }
                for c in a.criteria
            ],
        }
        for a in result.allocation
    ]


def balance_of(po: PO, amount: Decimal):
    return {
        "po": po.po_no,
        "approved": str(po.approved_amount),
        "billed": str(po.billed),
        "reserved": str(po.reserved),
        "available": str(po.available),
        "invoice": str(amount),
        "after": str(po.available - amount),
    }


def po_row(po: PO):
    """A purchase order as the screens show it, with the limits the rules will apply."""
    return {
        "po": po.po_no,
        "vendor": NAMES[po.vendor_id],
        "currency": po.currency,
        "approved": str(po.approved_amount),
        "billed": str(po.billed),
        "reserved": str(po.reserved),
        "available": str(po.available),
        "validFrom": po.valid_from.isoformat() if po.valid_from else None,
        "validTill": po.valid_till.isoformat() if po.valid_till else None,
        "ended": bool(po.valid_till and po.valid_till < TODAY),
        "basis": po.amount_basis,
        "tolerance": str(tolerance(po, po.available)),
        "rateThreshold": f"{(po.rate_tolerance_pct or RATE_TOLERANCE) * 100:f}".rstrip("0").rstrip(
            "."
        ),
        "rateCeilingOnly": po.rate_ceiling_only,
        "refs": list(po.freight_refs),
        "lines": [
            {
                "no": x.line_no,
                "description": x.description,
                "unit": x.unit,
                "rate": None if x.unit_rate is None else str(x.unit_rate),
            }
            for x in po.lines
        ],
        "extras": list(po.allowed_charge_types),
    }


def line_rows(lines, result):
    status = {c.line_index: c.status for c in result.line_checks} if result else {}
    po_line = {c.line_index: c.po_line_no for c in result.line_checks} if result else {}
    return [
        {
            "description": item.description,
            "type": classify(item.description),
            "qty": None if item.qty is None else str(item.qty),
            "rate": None if item.unit_price is None else str(item.unit_price),
            "amount": str(item.amount),
            "onPo": status.get(index),
            "poLine": po_line.get(index),
        }
        for index, item in enumerate(lines)
    ]


def matched(vendor_id, number, issued, lines, po_number=None, refs=(), pos=POS):
    total = sum((item.amount for item in lines), D(0))
    invoice = Invoice(
        vendor_id=vendor_id,
        net_amount=total,
        total=total,
        po_number=po_number,
        invoice_date=issued,
        freight_refs=tuple(refs),
        lines=tuple(lines),
    )
    return total, check_po(invoice, Vendor(vendor_id, allow_po_inference=True), pos)


def record(key, vendor_id, number, issued, received, lines, **rest):
    total = sum((item.amount for item in lines), D(0)) if lines else None
    base = {
        "id": key,
        "file": f"{(number or 'scan_0412').replace(' ', '_')}.pdf",
        "vendor": NAMES[vendor_id],
        "number": number,
        "issued": issued.isoformat() if issued else None,
        "received": received,
        "uploadedBy": "Priya",
        "amount": None if total is None else str(total),
        "po": None,
        "poMethod": None,
        "lines": line_rows(lines, rest.pop("result", None)),
        "rules": [],
        "allocation": [],
        "balance": None,
        "vendorNote": None,
        "group": None,
        "suggested": None,
        "approvedAt": None,
        "approvedBy": None,
        "paidAt": None,
    }
    return base | rest


def approved_on(po, total, lines, result, po_note):
    """What a clean run looks like, used for the screens that play a run."""
    return {
        "status": "approved",
        "po": po.po_no,
        "poMethod": result.match_method,
        "reason": "Matched the PO, no action needed",
        "headline": "Approved",
        "why": f"Every charge is on {po.po_no}, at the agreed rate, within the balance.",
        "suggested": None,
        "rules": [],
        "balance": balance_of(po, total),
        "lines": line_rows(lines, result),
        "stages": stages(
            None,
            "done",
            {
                4: "Read from the text layer",
                10: po_note,
                13: f"Approved and billed to {po.po_no}",
            },
        ),
    }


def over_po():
    number, issued, refs = "INV-1041", date(2026, 12, 4), ["LOAD-4471"]
    lines = [
        line("Linehaul Chicago to Dallas", "9000.00", "1", "load", "9000.00"),
        line("Fuel surcharge", "620.00"),
        line("Detention at delivery", "250.00", "5", "hr", "50.00"),
    ]
    total, result = matched("acme", number, issued, lines, refs=refs)
    po = next(p for p in POS if p.po_no == result.po_no)
    assert result.rules == {"TOL_EXCEEDED", "PO_INSUFFICIENT_FUNDS", "PO_CUMULATIVE_OVERRUN"}, (
        result.rules
    )
    over = total - po.available
    return record(
        "inv-1041",
        "acme",
        number,
        issued,
        "2026-12-07T03:32:00Z",
        lines,
        result=result,
        status="exception",
        po=result.po_no,
        poMethod=result.match_method,
        reason=f"Over {po.po_no} by {money(over)}",
        headline=f"Over {po.po_no} by {money(over)}",
        why=(
            f"The invoice is {money(total)} and {po.po_no} has {money(po.available)} left. "
            f"{money(po.billed)} of it has already been billed."
        ),
        suggested="Ask the buyer to raise the PO, or reject the invoice.",
        rules=[
            {
                "id": "TOL_EXCEEDED",
                "text": "More than the PO balance plus tolerance",
                "field": "total",
            },
            {
                "id": "PO_INSUFFICIENT_FUNDS",
                "text": "Earlier invoices used part of the PO",
                "field": "total",
            },
            {
                "id": "PO_CUMULATIVE_OVERRUN",
                "text": "Total billed would pass the approved amount",
                "field": "total",
            },
        ],
        fields=fields(number, issued, "Acme Trucking", total, None, refs),
        allocation=allocation_rows(result),
        balance=balance_of(po, total),
        stages=stages(
            BALANCE,
            "flagged",
            {
                4: "Read from the text layer",
                8: "Acme Trucking, exact name",
                9: "No earlier invoice looks like this one",
                10: f"{result.po_no} chosen from the invoice details",
                11: f"{money(over)} over the available balance",
            },
        ),
    )


def clean():
    number, issued = "LSD-2207", date(2026, 12, 3)
    lines = [
        line("Drayage Port of Houston to Katy", "1200.00", "1", "load", "1200.00"),
        line("Chassis, 3 days", "150.00", "3", "day", "50.00"),
        line("Fuel surcharge", "100.00"),
    ]
    # As PO-5602 stood when this one was checked: only the earlier invoice billed.
    po = replace(next(p for p in POS if p.po_no == "PO-5602"), billed=D("1450"))
    total, result = matched("lonestar", number, issued, lines, po_number="PO-5602", pos=(po,))
    assert result.outcome == "pass", (result.rules, result.notes)
    return record(
        "lsd-2207",
        "lonestar",
        number,
        issued,
        "2026-12-07T03:05:00Z",
        lines,
        result=result,
        status="approved",
        po=result.po_no,
        poMethod=result.match_method,
        reason="Matched the PO, no action needed",
        headline="Approved without review",
        approvedAt="2026-12-07T03:05:40Z",
        approvedBy="Automatic",
        why=f"Every charge is on {po.po_no}, at the agreed rate, within the balance.",
        fields=fields(number, issued, "Lone Star Drayage", total, "PO-5602", []),
        balance=balance_of(po, total),
        stages=stages(
            None,
            "done",
            {
                4: "Read from the text layer",
                8: "Lone Star Drayage, exact name",
                10: "PO-5602 is printed on the invoice",
                13: "Approved and billed to PO-5602",
            },
        ),
    )


def ambiguous():
    number, issued = "GL-0093", date(2026, 12, 2)
    lines = [
        line("Linehaul Detroit to Columbus", "2150.00", "1", "load", "2150.00"),
        line("Fuel surcharge", "250.00"),
    ]
    total, result = matched("greatlakes", number, issued, lines)
    assert result.rules == {"PO_AMBIGUOUS"}, result.rules
    choices = " and ".join(result.candidates)
    outcomes = {}
    for po_no in result.candidates:
        _, chosen = matched("greatlakes", number, issued, lines, po_number=po_no)
        assert chosen.outcome == "pass", (po_no, chosen.rules, chosen.notes)
        po = next(p for p in POS if p.po_no == po_no)
        outcomes[po_no] = approved_on(po, total, lines, chosen, f"{po_no} chosen by an analyst")
    return record(
        "gl-0093",
        "greatlakes",
        number,
        issued,
        "2026-12-06T11:48:00Z",
        lines,
        result=result,
        status="exception",
        reason=f"{len(result.candidates)} POs fit equally well",
        headline="Choose the PO",
        why=f"No PO number is printed, and {choices} fit this invoice equally well.",
        suggested="Pick the PO this load was booked on.",
        rules=[{"id": "PO_AMBIGUOUS", "text": "More than one PO fits", "field": "po"}],
        fields=fields(number, issued, "Great Lakes Carriers", total, None, []),
        allocation=allocation_rows(result),
        candidates=list(result.candidates),
        outcomes=outcomes,
        stages=stages(
            PO_MATCH,
            "flagged",
            {
                4: "Read from the text layer",
                8: "Great Lakes Carriers, exact name",
                10: f"{choices} fit equally",
            },
        ),
    )


def held_stages(note: str):
    return stages(9, "flagged", {4: "Read from the text layer", 9: note})


def dup_doc(rec_id, vendor_id, number, issued, lines, po_number=None, refs=(), file_hash=None):
    return DupDoc(
        id=rec_id,
        vendor_id=vendor_id,
        number=number,
        total=sum((item.amount for item in lines), D(0)),
        invoice_date=issued,
        po_number=po_number,
        freight_refs=tuple(refs),
        lines=tuple(lines),
        file_hash=file_hash or rec_id,
    )


def compared_fields(older_rec, newer_rec):
    """Which printed values agree, so both pages can highlight them the same way."""
    left = {f["key"]: f["value"] for f in older_rec["fields"]}
    right = {f["key"]: f["value"] for f in newer_rec["fields"]}
    same, differ = [], []
    for key, value in left.items():
        other = right.get(key)
        if value is None or other is None or key == "currency":
            continue
        equal = value == other
        if key == "number":
            equal = normalise_invoice_no(value)[0] == normalise_invoice_no(other)[0]
        (same if equal else differ).append(key)
    return same, differ


def group(group_id, older, newer, *, older_paid=False, was, outcomes=None):
    """One duplicate group, as the rules see it. `older` and `newer` are (record, DupDoc)."""
    (older_rec, a), (newer_rec, b) = older, newer
    match = compare(a, b)
    assert match.forms_group, match
    action, why = suggest(a, b, match, older_paid=older_paid)
    found = options(a, b, match, older_paid=older_paid, uploaders=("Sam", "Sam"), resolver="Priya")
    same, differ = compared_fields(older_rec, newer_rec)
    return {
        "id": group_id,
        "vendor": older_rec["vendor"],
        "label": match.label,
        "score": match.score,
        "rules": list(match.hard_rules),
        "note": explain(a, b, match),
        "difference": str(b.total - a.total),
        "members": [
            {"id": older_rec["id"], "was": was[0], "locked": older_paid},
            {"id": newer_rec["id"], "was": was[1], "locked": False},
        ],
        "signals": [
            {
                "key": x.key,
                "label": x.label,
                "earned": x.earned,
                "possible": x.possible,
                "available": x.available,
                "detail": x.detail,
            }
            for x in match.signals
        ],
        "diff": [
            {
                "status": r.status,
                "description": r.description,
                "older": None if r.older is None else str(r.older),
                "newer": None if r.newer is None else str(r.newer),
            }
            for r in line_diff(a, b)
        ],
        "sameFields": same,
        "differentFields": differ,
        "suggestion": {"action": action, "why": why},
        "options": [
            {
                "action": o.action,
                "secondApprover": list(o.second_approver),
                "effects": describe(o, a, b),
                "fate": o.fate,
                "outcomes": {} if o.second_approver else (outcomes or {}).get(o.action, {}),
            }
            for o in found
        ],
    }


def paid_resend():
    """An invoice that was already paid arrives again."""
    issued = date(2026, 11, 24)
    lines = [
        line("Linehaul Chicago to Dallas", "9000.00", "1", "load", "9000.00"),
        line("Fuel surcharge", "590.00"),
    ]
    total = sum((item.amount for item in lines), D(0))
    older = record(
        "inv-1032",
        "acme",
        "INV-1032",
        issued,
        "2026-11-25T08:00:00Z",
        lines,
        status="approved",
        group="DG-0001",
        uploadedBy="Sam",
        reason="Paid on 3 Dec",
        headline="Approved and paid",
        why="Approved without review and paid on 3 Dec.",
        approvedAt="2026-11-25T08:01:00Z",
        approvedBy="Automatic",
        paidAt="2026-12-03T10:00:00Z",
        fields=fields("INV-1032", issued, "Acme Trucking", total, None, ["LOAD-4390"]),
        stages=stages(None, "done", {13: "Approved. Paid on 3 Dec."}),
    )
    newer = record(
        "inv-1032-b",
        "acme",
        "INV 1032",
        issued,
        "2026-12-05T09:10:00Z",
        lines,
        status="held",
        group="DG-0001",
        uploadedBy="Sam",
        reason="Same as INV-1032, which is paid",
        headline="Held: looks like INV-1032",
        why="Nothing is paid until someone compares the two.",
        rules=[{"id": "DUP_CERTAIN", "text": "Certain duplicate", "field": "number"}],
        fields=fields("INV 1032", issued, "Acme Trucking", total, None, ["LOAD-4390"]),
        stages=held_stages("Held with INV-1032 in group DG-0001"),
    )
    refs = ["LOAD-4390"]
    found = group(
        "DG-0001",
        (older, dup_doc("inv-1032", "acme", "INV-1032", issued, lines, refs=refs)),
        (newer, dup_doc("inv-1032-b", "acme", "INV 1032", issued, lines, refs=refs)),
        older_paid=True,
        was=("Paid on 3 Dec", "New, not yet checked"),
    )
    return [newer, older], found


def revised():
    """The LOGIC doc's worked example: a second copy that adds one charge."""
    refs, po_number = ["PRO 881204"], "PO-5801"
    lines = [
        line("Linehaul Omaha to Denver", "9000.00", "1", "load", "9000.00"),
        line("Fuel surcharge", "620.00"),
        line("Detention at delivery", "250.00", "5", "hr", "50.00"),
    ]
    more = [*lines, line("Detention at pickup", "450.00", "9", "hr", "50.00")]
    po = next(p for p in POS if p.po_no == po_number)
    built = []
    outcomes = {}
    for key, number, issued, received, items, action in (
        ("pl-1055", "INV-1055", date(2026, 12, 3), "2026-12-04T03:32:00Z", lines, "keep_older"),
        (
            "pl-1055-b",
            "Invoice 1055 (2)",
            date(2026, 12, 4),
            "2026-12-05T04:15:00Z",
            more,
            "keep_newer",
        ),
    ):
        total, result = matched("prairie", number, issued, items, po_number=po_number, refs=refs)
        assert result.outcome == "pass", (number, result.rules, result.notes)
        outcomes[action] = {
            key: approved_on(po, total, items, result, "PO-5801 is printed on the invoice")
        }
        older = key == "pl-1055"
        rec = record(
            key,
            "prairie",
            number,
            issued,
            received,
            items,
            result=result,
            status="held",
            group="DG-0002",
            uploadedBy="Sam",
            po=po_number,
            poMethod="exact",
            reason=("Payment held: a second copy arrived" if older else "Second copy of INV-1055"),
            headline="Held: possible duplicate",
            why="Both copies are out of processing until someone chooses which to keep.",
            rules=[{"id": "DUP_PROBABLE", "text": "Probable duplicate", "field": "number"}],
            approvedAt="2026-12-04T03:33:00Z" if older else None,
            approvedBy="Automatic" if older else None,
            fields=fields(number, issued, "Prairie Line Logistics", total, po_number, refs),
            balance=balance_of(po, total),
            stages=held_stages("Held in group DG-0002"),
        )
        doc = dup_doc(key, "prairie", number, issued, items, po_number, refs)
        built.append((rec, doc))
    found = group(
        "DG-0002",
        *built,
        was=("Was approved. Payment is now held", "New, not yet checked"),
        outcomes=outcomes,
    )
    assert found["score"] == 93, found["score"]
    return [rec for rec, _ in built], found


def earlier_paid():
    number, issued = "LSD-2198", date(2026, 11, 28)
    lines = [
        line("Drayage Port of Houston to Katy", "1200.00", "1", "load", "1200.00"),
        line("Chassis, 3 days", "150.00", "3", "day", "50.00"),
        line("Fuel surcharge", "100.00"),
    ]
    total = sum((item.amount for item in lines), D(0))
    return record(
        "lsd-2198",
        "lonestar",
        number,
        issued,
        "2026-11-29T05:00:00Z",
        lines,
        status="approved",
        po="PO-5602",
        poMethod="exact",
        reason="Paid on 5 Dec",
        headline="Approved and paid",
        why="Approved without review and paid on 5 Dec.",
        approvedAt="2026-11-29T05:01:00Z",
        approvedBy="Automatic",
        paidAt="2026-12-05T10:00:00Z",
        fields=fields(number, issued, "Lone Star Drayage", total, "PO-5602", []),
        stages=stages(None, "done", {13: "Approved. Paid on 5 Dec."}),
    )


def data_review():
    issued = date(2026, 12, 1)
    lines = [line("Linehaul Seattle to Boise", "1875.00")]
    total = D("1875.00")
    return record(
        "cf-7781",
        "cascade",
        "CF-7781",
        issued,
        "2026-12-06T08:15:00Z",
        lines,
        status="review",
        reason="Total is hard to read (61%)",
        headline="Check the total",
        why="The scan is faint where the total is printed. The system will not guess it.",
        suggested="Compare the total with the page, then confirm or correct it.",
        rules=[
            {"id": "LOW_CONF_TOTAL", "text": "Total read with low confidence", "field": "total"}
        ],
        fields=fields("CF-7781", issued, "Cascade Freight", total, None, [], low={"total": 61}),
        stages=stages(
            6,
            "flagged",
            {
                4: "Scanned page, read by document AI",
                6: "Total is below the confidence threshold",
            },
        ),
    )


def rejected():
    issued = date(2026, 12, 2)
    lines = [line("Linehaul Nashville to Charlotte", "1640.00")]
    total = D("1640.00")
    return record(
        "br-noid",
        "blueridge",
        None,
        issued,
        "2026-12-05T06:40:00Z",
        lines,
        status="rejected",
        reason="No invoice number",
        headline="Rejected: no invoice number",
        why="An invoice number is required. None was found on the page.",
        suggested="Send the vendor the note below so they can resend it.",
        rules=[
            {"id": "MISSING_INVOICE_NO", "text": "Required value is missing", "field": "number"}
        ],
        fields=fields(None, issued, "Blue Ridge Haulage", total, None, []),
        vendorNote=(
            f"Your invoice dated 2 Dec 2026 for {money(total)} has no invoice number. "
            "Please resend it with an invoice number."
        ),
        stages=stages(
            6,
            "flagged",
            {
                4: "Read from the text layer",
                6: "No invoice number on the page",
            },
        ),
    )


def ready():
    number, issued = "LSD-2214", date(2026, 12, 6)
    lines = [
        line("Drayage Port of Houston to Katy", "1200.00", "1", "load", "1200.00"),
        line("Fuel surcharge", "100.00"),
    ]
    total, result = matched("lonestar", number, issued, lines, po_number="PO-5602")
    assert result.outcome == "pass", (result.rules, result.notes)
    po = next(p for p in POS if p.po_no == "PO-5602")
    outcome = approved_on(po, total, lines, result, "PO-5602 is printed on the invoice")
    return record(
        "lsd-2214",
        "lonestar",
        number,
        issued,
        "2026-12-07T04:20:00Z",
        lines,
        status="ready",
        reason="Not processed yet",
        headline="Ready to process",
        why="The file has been received. Processing has not started.",
        fields=fields(number, issued, "Lone Star Drayage", total, "PO-5602", []),
        stages=stages(None, "done", {}, upto=1),
        outcome=outcome,
    )


def main() -> None:
    resend_records, resend = paid_resend()
    revised_records, revision = revised()
    invoices = [
        ready(),
        over_po(),
        clean(),
        ambiguous(),
        *resend_records,
        *revised_records,
        data_review(),
        rejected(),
        earlier_paid(),
    ]
    data = {
        "invoices": invoices,
        "groups": [revision, resend],
        "pos": [po_row(p) for p in sorted(POS, key=lambda p: p.po_no)],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {len(invoices)} sample invoices and {len(data['groups'])} groups to {OUT}")


if __name__ == "__main__":
    main()
