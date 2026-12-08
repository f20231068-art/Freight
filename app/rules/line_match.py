"""Match invoice lines to PO lines (docs/PO_MATCHING.md section 4)."""

from dataclasses import replace

from app.rules import charge_types as ct
from app.rules.types import PO, Invoice, InvoiceLine, LineCheck, LineJudge, POLine

JUDGE_MIN_CONFIDENCE = 0.80


def charge_type_of(line: InvoiceLine) -> str:
    return line.charge_type or ct.classify(line.description)


def is_bundled(invoice: Invoice) -> bool:
    """No line table, or one lump equal to the total with no unit price."""
    charges = [line for line in invoice.lines if charge_type_of(line) != "tax"]
    if not charges:
        return True
    only = charges[0]
    return (
        len(charges) == 1
        and only.unit_price is None
        and only.amount in (invoice.net_amount, invoice.total)
    )


def checkable_lines(invoice: Invoice) -> list[tuple[int, InvoiceLine, str]]:
    found = []
    for index, line in enumerate(invoice.lines):
        charge_type = charge_type_of(line)
        if charge_type in ct.NOT_CHECKED or (line.amount is not None and line.amount < 0):
            continue
        found.append((index, line, charge_type))
    return found


def line_checks_apply(po: PO) -> bool:
    return bool(po.lines or po.allowed_charge_types)


def _text_match(line: InvoiceLine, charge_type: str, candidates) -> POLine | None:
    mine = ct.words(line.description)
    if not mine:  # nothing but filler words: it says nothing about which item this is
        return None
    candidates = [
        c
        for c in candidates
        if ct.words(c.description)  # a PO line of filler words says nothing either
        and not ct.reversed_direction(line.description, c.description)
    ]
    same = [c for c in candidates if ct.identical(mine, ct.words(c.description))]
    if len(same) == 1:
        return same[0]
    if same or charge_type == "other":
        return None
    compatible = [
        c
        for c in candidates
        if ct.contains(mine, ct.words(c.description)) or ct.contains(ct.words(c.description), mine)
    ]
    return compatible[0] if len(compatible) == 1 else None


def match_line(
    index: int,
    line: InvoiceLine,
    charge_type: str,
    po: PO,
    judge: LineJudge | None,
) -> LineCheck:
    allowed = set(po.allowed_charge_types) or {p.charge_type for p in po.lines}

    def unmatched(method: str | None = None) -> LineCheck:
        covered_by_type = charge_type in allowed and not any(
            p.charge_type == charge_type for p in po.lines
        )
        status = "type_allowed" if covered_by_type else "uncovered"
        return LineCheck(index, charge_type, status, method=method)

    if charge_type == ct.UNSPECIFIED:
        return LineCheck(index, charge_type, "uncovered")

    candidates = tuple(
        p
        for p in po.lines
        if (charge_type == "other" or p.charge_type == charge_type)
        # A different route is a different charge; no model is needed to say so.
        and not ct.different_route(line.description, p.description)
    )
    if not candidates:
        return unmatched()

    if hit := _text_match(line, charge_type, candidates):
        return LineCheck(index, charge_type, "matched", hit.line_no, "text")

    unverified = LineCheck(index, charge_type, "unverified")
    if judge is None:
        return unverified
    try:
        answer = judge.ask(index, line, po, candidates)
    except Exception:  # a model failure must never decide anything
        return unverified
    if answer.answer == "unsure" or answer.confidence < JUDGE_MIN_CONFIDENCE:
        if answer.answer in {c.line_no for c in candidates}:
            return replace(unverified, guess=answer.answer, sure=answer.confidence)
        return unverified
    if answer.answer == "none":
        return unmatched("judge")
    if answer.answer not in {c.line_no for c in candidates}:
        return unverified
    return LineCheck(index, charge_type, "matched", answer.answer, "judge")


def match_lines(invoice: Invoice, po: PO, judge: LineJudge | None) -> tuple[LineCheck, ...]:
    return tuple(
        match_line(index, line, charge_type, po, judge)
        for index, line, charge_type in checkable_lines(invoice)
    )
