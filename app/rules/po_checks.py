"""One function per PO rule (docs/PO_MATCHING.md sections 4 and 5)."""

from collections import defaultdict
from decimal import ROUND_DOWN, Decimal

from app.rules import charge_types as ct
from app.rules.types import PO, ZERO, Invoice, LineCheck, RuleResult

CENT = Decimal("0.01")
DEFAULT_TOLERANCE_PCT = Decimal("0.02")
DEFAULT_TOLERANCE_CAP = Decimal("500.00")
RATE_TOLERANCE = Decimal("0.01")
ACCESSORIAL_CAP_AMOUNT = Decimal("250.00")
ACCESSORIAL_CAP_PCT = Decimal("0.05")
UNDER_BILLED_BELOW = Decimal("0.50")

_UNITS = {
    "mi": "mile", "mile": "mile", "miles": "mile",
    "hr": "hour", "hrs": "hour", "hour": "hour", "hours": "hour",
    "gal": "gallon", "gals": "gallon", "gallon": "gallon", "gallons": "gallon",
    "load": "load", "loads": "load", "flat": "load", "trip": "load", "trips": "load",
    "day": "day", "days": "day",
    "pallet": "pallet", "pallets": "pallet",
    "ea": "each", "each": "each",
}  # fmt: skip


def _exception(rule_id: str, **params) -> RuleResult:
    return RuleResult(rule_id, "exception", params)


def _note(rule_id: str, **params) -> RuleResult:
    return RuleResult(rule_id, "note", params)


def unit_of(unit: str | None) -> str | None:
    if not unit or not unit.strip():
        return None
    unit = unit.strip().lower().rstrip(".")
    return _UNITS.get(unit, unit)


def amount_on_basis(invoice: Invoice, po: PO) -> Decimal:
    return invoice.total if po.amount_basis == "gross" else invoice.net_amount


def tolerance(po: PO, base: Decimal) -> Decimal:
    if base <= 0:
        return ZERO
    pct = DEFAULT_TOLERANCE_PCT if po.tolerance_pct is None else po.tolerance_pct
    cap = DEFAULT_TOLERANCE_CAP if po.tolerance_cap is None else po.tolerance_cap
    return min((base * pct).quantize(CENT, rounding=ROUND_DOWN), cap)


def service_date(invoice: Invoice):
    return invoice.service_date or invoice.invoice_date


def outside_window(invoice: Invoice, po: PO) -> bool:
    when = service_date(invoice)
    if when is None:
        return False
    return bool(
        (po.valid_from and when < po.valid_from) or (po.valid_till and when > po.valid_till)
    )


# --- header ---------------------------------------------------------------------------------


def po_vendor_mismatch(invoice: Invoice, po: PO) -> RuleResult | None:
    if po.vendor_id != invoice.vendor_id:
        return _exception("PO_VENDOR_MISMATCH", po=po.po_no, po_vendor=po.vendor_id)
    return None


def po_closed(invoice: Invoice, po: PO) -> RuleResult | None:
    if po.status in ("closed", "cancelled"):
        return _exception("PO_CLOSED", po=po.po_no, status=po.status)
    return None


def po_expired(invoice: Invoice, po: PO) -> RuleResult | None:
    if po.status == "expired" or outside_window(invoice, po):
        return _exception(
            "PO_EXPIRED",
            po=po.po_no,
            service_date=str(service_date(invoice)),
            valid_from=str(po.valid_from),
            valid_till=str(po.valid_till),
        )
    return None


def currency_mismatch(invoice: Invoice, po: PO) -> RuleResult | None:
    if invoice.currency != po.currency:
        return _exception(
            "CURRENCY_MISMATCH", invoice_currency=invoice.currency, po_currency=po.currency
        )
    return None


# --- balance --------------------------------------------------------------------------------


def tol_exceeded(invoice: Invoice, po: PO) -> RuleResult | None:
    amount, available = amount_on_basis(invoice, po), po.available
    allowed = tolerance(po, available)
    if amount > available + allowed:
        return _exception(
            "TOL_EXCEEDED",
            po=po.po_no,
            amount=str(amount),
            available=str(available),
            over=str(amount - available),
            tolerance=str(allowed),
        )
    return None


def po_insufficient_funds(invoice: Invoice, po: PO) -> RuleResult | None:
    consumed_by_others = po.billed + po.reserved > 0
    if (
        po.available <= 0
        or po.status == "fully_billed"
        or (consumed_by_others and tol_exceeded(invoice, po))
    ):
        return _exception(
            "PO_INSUFFICIENT_FUNDS",
            po=po.po_no,
            available=str(po.available),
            amount=str(amount_on_basis(invoice, po)),
        )
    return None


def within_tolerance(invoice: Invoice, po: PO) -> RuleResult | None:
    amount, available = amount_on_basis(invoice, po), po.available
    if available < amount <= available + tolerance(po, available):
        return _note("WITHIN_TOLERANCE", po=po.po_no, over=str(amount - available))
    return None


def po_cumulative_overrun(invoice: Invoice, po: PO) -> RuleResult | None:
    amount = amount_on_basis(invoice, po)
    ceiling = po.approved_amount + tolerance(po, po.approved_amount)
    if po.billed > 0 and po.billed + amount > ceiling:
        return _exception(
            "PO_CUMULATIVE_OVERRUN",
            po=po.po_no,
            billed_after=str(po.billed + amount),
            approved=str(po.approved_amount),
        )
    return None


def under_billed(invoice: Invoice, po: PO) -> RuleResult | None:
    amount = amount_on_basis(invoice, po)
    if po.single_shipment and amount < po.available * UNDER_BILLED_BELOW:
        return _note("UNDER_BILLED", po=po.po_no, amount=str(amount), available=str(po.available))
    return None


def credit_applied(invoice: Invoice, po: PO) -> RuleResult | None:
    """E37: a credit inside a positive invoice is shown, not checked against the PO."""
    credits = [
        line.description for line in invoice.lines if line.amount is not None and line.amount < 0
    ]
    return _note("CREDIT_APPLIED", po=po.po_no, lines=credits) if credits else None


BALANCE_RULES = (
    tol_exceeded,
    po_insufficient_funds,
    within_tolerance,
    po_cumulative_overrun,
    under_billed,
)


# --- lines ----------------------------------------------------------------------------------


def breakdown_required(invoice: Invoice, po: PO, compare_amounts: bool) -> RuleResult | None:
    """Only for bundled invoices."""
    over_base = compare_amounts and po.base_rate is not None and invoice.net_amount > po.base_rate
    if po.requires_itemisation or over_base:
        return _exception(
            "BREAKDOWN_REQUIRED",
            po=po.po_no,
            amount=str(invoice.net_amount),
            po_base=None if po.base_rate is None else str(po.base_rate),
        )
    return None


def _uncovered(checks, *, primary: bool | None = None) -> list[LineCheck]:
    return [
        c
        for c in checks
        if c.status == "uncovered" and (primary is None or (c.charge_type in ct.PRIMARY) is primary)
    ]


def po_items_mismatch(invoice: Invoice, po: PO, checks) -> RuleResult | None:
    if any(c.covered or c.status == "unverified" for c in checks):
        return None
    wrong = [c for c in _uncovered(checks) if c.charge_type in ct.PRIMARY | {"other"}]
    if wrong:
        return _exception(
            "PO_ITEMS_MISMATCH",
            po=po.po_no,
            lines=[invoice.lines[c.line_index].description for c in wrong],
        )
    return None


def po_line_not_on_po(invoice: Invoice, po: PO, checks) -> RuleResult | None:
    missing = _uncovered(checks, primary=True)
    if missing and not po_items_mismatch(invoice, po, checks):
        return _exception(
            "PO_LINE_NOT_ON_PO",
            po=po.po_no,
            lines=[invoice.lines[c.line_index].description for c in missing],
        )
    return None


def po_line_unverified(invoice: Invoice, po: PO, checks) -> RuleResult | None:
    unsure = [c for c in checks if c.status == "unverified"]
    if unsure:
        return _exception(
            "PO_LINE_UNVERIFIED",
            po=po.po_no,
            lines=[invoice.lines[c.line_index].description for c in unsure],
        )
    return None


def accessorial_cap(invoice: Invoice) -> Decimal:
    return min(ACCESSORIAL_CAP_AMOUNT, invoice.net_amount * ACCESSORIAL_CAP_PCT)


def accessorials(invoice: Invoice, po: PO, checks) -> list[RuleResult]:
    """TOL-05 for named charges, and the same cap for unexplained lumps."""
    cap = accessorial_cap(invoice)
    named, lumped = [], []
    for check in checks:
        if check.status != "uncovered" or check.charge_type in ct.PRIMARY:
            continue
        (lumped if check.charge_type == ct.UNSPECIFIED else named).append(check)

    results = []
    for rule_id, group in (("ACCESSORIAL_NOT_ON_PO", named), ("ACCESSORIAL_UNSPECIFIED", lumped)):
        if not group:
            continue
        total = sum((invoice.lines[c.line_index].amount or ZERO for c in group), ZERO)
        params = {
            "po": po.po_no,
            "total": str(total),
            "cap": str(cap.quantize(CENT, rounding=ROUND_DOWN)),
            "lines": [invoice.lines[c.line_index].description for c in group],
        }
        if total > cap:
            results.append(_exception(rule_id, **params))
        else:
            results.append(_note("ACCESSORIAL_WITHIN_CAP", **params))
    return results


def _units_differ(invoice_unit: str | None, po_unit: str | None) -> bool:
    return bool(unit_of(invoice_unit) and unit_of(po_unit)) and unit_of(invoice_unit) != unit_of(
        po_unit
    )


def rate_checks(invoice: Invoice, po: PO, checks) -> list[RuleResult]:
    """TOL-06: matched lines must be billed at the PO rate, within the PO's rate threshold."""
    po_lines = {p.line_no: p for p in po.lines}
    threshold = RATE_TOLERANCE if po.rate_tolerance_pct is None else po.rate_tolerance_pct
    results = []
    for check in checks:
        if check.status != "matched":
            continue
        line, agreed = invoice.lines[check.line_index], po_lines[check.po_line_no]
        if agreed.unit_rate is None:
            continue
        params = {"po": po.po_no, "line": line.description, "po_line": agreed.line_no}
        if _units_differ(line.unit, agreed.unit):
            results.append(
                _exception("RATE_MISMATCH", **params, unit=line.unit, po_unit=agreed.unit)
            )
            continue

        price = line.unit_price
        if price is None and line.amount is not None:
            if line.qty:
                price = line.amount / line.qty
            elif unit_of(agreed.unit) in (None, "load"):
                price = line.amount
        if price is None:
            results.append(_note("RATE_NOT_VERIFIABLE", **params))
        else:
            difference = price - agreed.unit_rate
            if not po.rate_ceiling_only:
                difference = abs(difference)
            if difference > agreed.unit_rate * threshold:
                results.append(
                    _exception(
                        "RATE_MISMATCH",
                        **params,
                        price=str(price),
                        po_rate=str(agreed.unit_rate),
                        threshold_pct=str(threshold),
                    )
                )
    return results


def quantity_and_line_caps(invoice: Invoice, po: PO, checks) -> list[RuleResult]:
    billed = defaultdict(list)
    for check in checks:
        if check.status == "matched":
            billed[check.po_line_no].append(invoice.lines[check.line_index])

    results = []
    for agreed in po.lines:
        lines = billed.get(agreed.line_no)
        if not lines:
            continue
        params = {"po": po.po_no, "po_line": agreed.line_no, "description": agreed.description}

        if agreed.max_qty is not None:
            quantity, unknown = agreed.consumed_qty or ZERO, False
            for line in lines:
                if _units_differ(line.unit, agreed.unit):
                    unknown = True
                elif line.qty is not None:
                    quantity += line.qty
                elif unit_of(agreed.unit) == "load":
                    quantity += 1
                else:
                    unknown = True
            if quantity > agreed.max_qty:
                results.append(
                    _exception(
                        "PO_QTY_EXCEEDED",
                        **params,
                        quantity=str(quantity),
                        max_qty=str(agreed.max_qty),
                    )
                )
            elif unknown:
                results.append(_note("QTY_NOT_VERIFIABLE", **params))

        if agreed.max_amount is not None:
            amount = (agreed.consumed_amount or ZERO) + sum(
                (line.amount or ZERO for line in lines), ZERO
            )
            if amount > agreed.max_amount:
                results.append(
                    _exception(
                        "PO_LINE_CAP_EXCEEDED",
                        **params,
                        amount=str(amount),
                        max_amount=str(agreed.max_amount),
                    )
                )
    return results
