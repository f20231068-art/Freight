"""Find the PO (M1-M4) and run every PO check (docs/PO_MATCHING.md)."""

import re
from dataclasses import dataclass

from app.rules import po_checks as checks_
from app.rules.line_match import is_bundled, line_checks_apply, match_lines
from app.rules.po_allocate import allot
from app.rules.types import (
    PO,
    Invoice,
    LineCheck,
    LineJudge,
    POResult,
    RuleResult,
    Vendor,
)

_CONFUSABLES = str.maketrans({"O": "0", "I": "1", "L": "1", "S": "5", "B": "8", "Z": "2"})


def normalise_po_no(value: str) -> str:
    text = re.sub(r"[^A-Z0-9]", "", (value or "").upper())
    return re.sub(r"^P[O0]", "", text).lstrip("0")


def confusables_key(value: str) -> str:
    return normalise_po_no(value).translate(_CONFUSABLES).lstrip("0")


@dataclass(frozen=True)
class _Found:
    pos: tuple[PO, ...]
    method: str


def _own_first(hits: tuple[PO, ...], vendor_id: str) -> tuple[PO, ...]:
    """Another vendor's look-alike number never competes with this vendor's own PO."""
    return tuple(p for p in hits if p.vendor_id == vendor_id) or hits


def find_stated(invoice: Invoice, pos: tuple[PO, ...]) -> _Found | None:
    """M1-M2 on the printed PO number; M3 on reference fields only when none is printed."""
    stated = (invoice.po_number or "").strip()
    if stated:
        exact = tuple(p for p in pos if p.po_no.upper() == stated.upper())
        if exact:
            return _Found(_own_first(exact, invoice.vendor_id), "exact")
        for key in (normalise_po_no, confusables_key):
            wanted = key(stated)
            hits = tuple(p for p in pos if wanted and key(p.po_no) == wanted)
            if hits:
                return _Found(_own_first(hits, invoice.vendor_id), "normalised")
        return None

    hits = _referenced(invoice, pos)
    return _Found(hits, "reference") if hits else None


def _referenced(invoice: Invoice, pos: tuple[PO, ...]) -> tuple[PO, ...]:
    tokens = {
        normalise_po_no(token)
        for value in invoice.reference_fields
        for token in re.split(r"[\s,;:#()]+", value)
    } - {""}
    return tuple(
        p for p in pos if p.vendor_id == invoice.vendor_id and normalise_po_no(p.po_no) in tokens
    )


def _line_rules(
    invoice: Invoice, po: PO, judge: LineJudge | None, same_currency: bool
) -> tuple[list[RuleResult], tuple[LineCheck, ...]]:
    if is_bundled(invoice):
        results = [RuleResult("BUNDLED_INVOICE", "note", {"po": po.po_no})]
        if breakdown := checks_.breakdown_required(invoice, po, same_currency):
            results.append(breakdown)
        return results, ()
    if not line_checks_apply(po):
        return [RuleResult("LINE_CHECKS_NOT_APPLICABLE", "note", {"po": po.po_no})], ()

    lines = match_lines(invoice, po, judge)
    results = [
        result
        for rule in (
            checks_.po_items_mismatch,
            checks_.po_line_not_on_po,
            checks_.po_line_unverified,
        )
        if (result := rule(invoice, po, lines))
    ]
    if same_currency:
        results += checks_.accessorials(invoice, po, lines)
        results += checks_.rate_checks(invoice, po, lines)
        results += checks_.quantity_and_line_caps(invoice, po, lines)
    return results, lines


def check_against(
    invoice: Invoice, po: PO, judge: LineJudge | None
) -> tuple[list[RuleResult], tuple[LineCheck, ...]]:
    """Every check for an invoice against one matched PO. Exceptions accumulate."""
    if mismatch := checks_.po_vendor_mismatch(invoice, po):
        return [mismatch], ()

    currency = checks_.currency_mismatch(invoice, po)
    results = [
        r for r in (checks_.po_closed(invoice, po), checks_.po_expired(invoice, po), currency) if r
    ]
    line_results, lines = _line_rules(invoice, po, judge, same_currency=currency is None)
    results += line_results
    if credit := checks_.credit_applied(invoice, po):
        results.append(credit)
    if currency is None:
        results += [r for rule in checks_.BALANCE_RULES if (r := rule(invoice, po))]
    return results, lines


def _unmatched(rule_id: str, invoice: Invoice, candidates, excluded, allocation=()) -> POResult:
    numbers = tuple(p.po_no for p in candidates)
    result = RuleResult(
        rule_id,
        "exception",
        {"stated_po": invoice.po_number, "candidates": list(numbers)},
        {"excluded": excluded},
    )
    return POResult(None, None, (result,), numbers, excluded=excluded, allocation=allocation)


def check_po(
    invoice: Invoice,
    vendor: Vendor,
    pos: tuple[PO, ...],
    judge: LineJudge | None = None,
) -> POResult:
    found = find_stated(invoice, pos)
    excluded: dict[str, str] = {}
    allocation = ()

    # Several hits that are all other vendors' POs are not offered as choices.
    if found and len(found.pos) > 1 and found.pos[0].vendor_id != invoice.vendor_id:
        found = None

    if found:
        if len(found.pos) > 1:
            return _unmatched("PO_AMBIGUOUS", invoice, found.pos, {})
        po, method = found.pos[0], found.method
    else:
        winner, contenders, allocation, excluded = allot(invoice, pos, judge)
        if (invoice.po_number or "").strip():
            # A number was printed and means nothing to us: suggest, never auto-match.
            referenced = _referenced(invoice, pos)
            others = [p for p in contenders if p not in referenced]
            return _unmatched(
                "PO_NOT_FOUND", invoice, [*referenced, *others], excluded, allocation
            )
        if winner is None:
            rule_id = "PO_AMBIGUOUS" if contenders else "PO_NOT_FOUND"
            return _unmatched(rule_id, invoice, contenders, excluded, allocation)
        po, method = winner, "inferred"

    results, lines = check_against(invoice, po, judge)
    if method == "inferred" and not vendor.allow_po_inference:
        results.append(RuleResult("PO_CONFIRM_INFERRED", "exception", {"po": po.po_no}))

    suggested = None
    wrong_po = {"PO_ITEMS_MISMATCH", "PO_LINE_NOT_ON_PO", "PO_VENDOR_MISMATCH"}
    if method != "inferred" and wrong_po & {r.rule_id for r in results}:
        better, _, _, _ = allot(invoice, tuple(p for p in pos if p.po_no != po.po_no), judge)
        suggested = better.po_no if better else None

    return POResult(
        po.po_no, method, tuple(results), (), suggested, lines, excluded, allocation
    )
