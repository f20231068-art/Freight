"""Allot an invoice with no PO number to a PO by weighted criteria (docs/PO_MATCHING.md section 3).

Company decides which POs are in the running. The criteria then score them. Allotment is not
approval: every PO check still runs on the PO chosen.
"""

import re
from decimal import ROUND_HALF_UP, Decimal

from app.rules import po_checks as checks_
from app.rules.charge_types import PRIMARY
from app.rules.line_match import is_bundled, line_checks_apply, match_lines
from app.rules.types import PO, ZERO, Allocation, Criterion, Invoice, LineJudge

ITEMS, REFERENCE, RATES, DATES, BALANCE = 40, 30, 15, 15, 15
MIN_SCORE = 60  # out of 100, of what could be measured
MIN_LEAD = 15  # points the winner needs over the next contender


def _normalise_ref(value: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", value.upper())


def gate(invoice: Invoice, po: PO) -> str | None:
    """Why this PO of the same company cannot be considered at all."""
    if po.status not in ("open", "partially_billed"):
        return f"status is {po.status}"
    if po.currency != invoice.currency:
        return f"currency is {po.currency}, invoice is {invoice.currency}"
    return None


def _line_criteria(invoice: Invoice, po: PO, lines) -> list[Criterion]:
    """Items, weighted by money, and the rates of the lines that matched."""
    if not lines:
        return []

    weights = [abs(invoice.lines[c.line_index].amount or ZERO) for c in lines]
    if not sum(weights):
        weights = [Decimal(1)] * len(lines)
    share = Decimal(0)
    for check, weight in zip(lines, weights, strict=True):
        if check.covered:
            share += weight
        elif check.status == "unverified":
            share += weight / 2
    share /= sum(weights)
    on_po = sum(c.covered for c in lines)
    found = [
        Criterion("items", ITEMS * share, ITEMS, f"{on_po} of {len(lines)} charges are on this PO")
    ]

    rated = {p.line_no for p in po.lines if p.unit_rate is not None}
    comparable = [c for c in lines if c.status == "matched" and c.po_line_no in rated]
    if comparable:
        results = checks_.rate_checks(invoice, po, tuple(comparable))
        wrong = sum(r.outcome == "exception" for r in results)
        unknown = sum(r.outcome == "note" for r in results)
        measured = len(comparable) - unknown
        if measured:
            agree = measured - wrong
            found.append(
                Criterion(
                    "rates",
                    Decimal(RATES) * agree / measured,
                    RATES,
                    f"Rates within the PO threshold: {agree} of {measured}",
                )
            )
    return found


def score(invoice: Invoice, po: PO, judge: LineJudge | None) -> Allocation:
    lines = ()
    if line_checks_apply(po) and not is_bundled(invoice):
        lines = match_lines(invoice, po, judge)
    criteria = _line_criteria(invoice, po, lines)
    main_missing = None  # unknown when the PO gives nothing to compare items with
    if lines:
        main_missing = sum(c.status == "uncovered" and c.charge_type in PRIMARY for c in lines)

    if po.freight_refs and invoice.freight_refs:
        shared = {_normalise_ref(r) for r in po.freight_refs} & {
            _normalise_ref(r) for r in invoice.freight_refs
        }
        detail = "Shipment reference matches" if shared else "Shipment references differ"
        points = Decimal(REFERENCE if shared else 0)
        criteria.append(Criterion("reference", points, REFERENCE, detail))

    if (po.valid_from or po.valid_till) and checks_.service_date(invoice):
        inside = not checks_.outside_window(invoice, po)
        detail = "Service date is in the PO period" if inside else "Service date is outside it"
        criteria.append(Criterion("dates", Decimal(DATES if inside else 0), DATES, detail))

    amount = checks_.amount_on_basis(invoice, po)
    fits = amount <= po.available + checks_.tolerance(po, po.available)
    detail = f"{po.currency} {po.available:,.2f} available, invoice needs {amount:,.2f}"
    criteria.append(Criterion("balance", Decimal(BALANCE if fits else 0), BALANCE, detail))

    earned = sum((c.earned for c in criteria), ZERO)
    possible = sum(c.possible for c in criteria)
    total = int((earned * 100 / possible).quantize(Decimal(1), rounding=ROUND_HALF_UP))

    blocker = None
    by_key = {c.key: c for c in criteria}
    if "items" in by_key and not by_key["items"].earned:
        blocker = "none of the invoice items are on this PO"
    elif "reference" in by_key and not by_key["reference"].earned:
        blocker = "shipment references differ"
    elif total < MIN_SCORE:
        blocker = f"scored {total}, below {MIN_SCORE}"
    return Allocation(po.po_no, total, earned, tuple(criteria), blocker, main_missing)


def allot(
    invoice: Invoice, pos: tuple[PO, ...], judge: LineJudge | None
) -> tuple[PO | None, list[PO], tuple[Allocation, ...], dict[str, str]]:
    """Returns (winner, contenders best first, every score, why others were not offered)."""
    excluded: dict[str, str] = {}
    scored: list[tuple[Allocation, PO]] = []
    for po in pos:
        if po.vendor_id != invoice.vendor_id:
            continue
        if reason := gate(invoice, po):
            excluded[po.po_no] = reason
        else:
            scored.append((score(invoice, po, judge), po))

    scored.sort(key=lambda pair: (-pair[0].earned, -pair[0].score, pair[1].po_no))
    contenders = [(a, po) for a, po in scored if a.blocker is None]
    excluded |= {a.po_no: a.blocker for a, _ in scored if a.blocker}

    if contenders:
        # A PO carrying all the main charges beats one that is missing any. A PO with no item
        # details proves nothing either way, so it neither wins nor loses on this.
        known = [a.main_missing for a, _ in contenders if a.main_missing is not None]
        fewest = min(known, default=0)
        contenders = [(a, po) for a, po in contenders if a.main_missing in (None, fewest)]
        best = contenders[0][0].earned
        contenders = [(a, po) for a, po in contenders if best - a.earned < MIN_LEAD]
    winner = contenders[0][1] if len(contenders) == 1 else None
    return winner, [po for _, po in contenders], tuple(a for a, _ in scored), excluded
