"""Duplicate scoring (LOGIC doc section 5; DECISIONS D-01 to D-03 and D-50).

Pure functions: two invoices in, a score with the reason for every point out. The caller picks
which earlier invoices to compare (same vendor or a shared freight reference, 18 months back) and
never passes pairs an analyst already marked "keep both".
"""

import re
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from difflib import SequenceMatcher

from app.rules.charge_types import classify
from app.rules.types import ZERO, InvoiceLine

PROBABLE, POSSIBLE, SIMILAR = 85, 60, 40
LINE_SAME, LINE_MAYBE = 0.85, 0.60

_COPY_MARKS = re.compile(r"\(\s*\d+\s*\)|\b(?:COPY|DUPLICATE|DUP|REPRINT)\b")
_PREFIX = re.compile(r"^(?:INVOICE|INV|BILL|NO)(?![A-Z])[\s\-/._#:]*")
_SUFFIX = re.compile(r"^(.*\d)(?:[\s\-/._#]*(REV\d*|[A-Z])|\s*-\s*(\d))$")
_CONFUSABLES = str.maketrans({"O": "0", "I": "1", "L": "1", "S": "5", "B": "8", "Z": "2"})
_REVISION = re.compile(
    r"\b(revised|corrected|amended|replaces|supersedes|credit and rebill)\b", re.IGNORECASE
)
_ABBREVIATIONS = {"lh": "linehaul", "fsc": "fuel surcharge", "det": "detention"}
_STOP_WORDS = frozenset({"a", "an", "the", "of", "for", "at", "to", "from", "and", "on", "per"})


def money(value: Decimal, currency: str = "USD") -> str:
    return f"${value:,.2f}" if currency == "USD" else f"{currency} {value:,.2f}"


@dataclass(frozen=True)
class DupDoc:
    """What duplicate scoring needs to know about one invoice."""

    id: str
    vendor_id: str
    number: str | None
    total: Decimal | None
    invoice_date: date | None = None
    po_number: str | None = None
    freight_refs: tuple[str, ...] = ()
    lines: tuple[InvoiceLine, ...] = ()
    file_hash: str | None = None
    text: str = ""
    sender: str | None = None
    attachment: str | None = None
    recurring_vendor: bool = False
    billing_period: str | None = None
    currency: str = "USD"


@dataclass(frozen=True)
class Signal:
    key: str
    label: str
    possible: int
    earned: int
    available: bool
    detail: str


@dataclass(frozen=True)
class Match:
    score: int
    label: str  # certain, probable, possible, similar, none
    hard_rules: tuple[str, ...]
    signals: tuple[Signal, ...]
    forms_group: bool


@dataclass(frozen=True)
class DiffRow:
    status: str  # same, changed, added, removed
    description: str
    older: Decimal | None
    newer: Decimal | None


def normalise_invoice_no(value: str | None) -> tuple[str, str]:
    """(core, suffix): 'Invoice 1041 (2)' -> ('1041', '')."""
    text = _COPY_MARKS.sub(" ", (value or "").upper()).strip()
    while (stripped := _PREFIX.sub("", text)) != text:
        text = stripped
    suffix = ""
    if found := _SUFFIX.match(text):
        text, suffix = found[1], found[2] or found[3]
    return re.sub(r"[^A-Z0-9]", "", text).lstrip("0"), suffix


def _edits(a: str, b: str) -> int:
    previous = list(range(len(b) + 1))
    for i, left in enumerate(a, 1):
        current = [i]
        for j, right in enumerate(b, 1):
            current.append(
                min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (left != right))
            )
        previous = current
    return previous[-1]


def _words(description: str) -> str:
    words = re.findall(r"[a-z0-9]+", description.lower())
    return " ".join(_ABBREVIATIONS.get(w, w) for w in words if w not in _STOP_WORDS)


def _price(line: InvoiceLine) -> Decimal | None:
    return line.unit_price if line.unit_price is not None else line.amount


def pair_lines(older: DupDoc, newer: DupDoc) -> list[tuple[int, int, Decimal]]:
    """(older index, newer index, weight): 1 for the same line, 0.5 for a possible one."""
    scored = []
    for i, a in enumerate(older.lines):
        for j, b in enumerate(newer.lines):
            if a.qty != b.qty:
                continue
            pa, pb = _price(a), _price(b)
            if pa is None or pb is None or abs(pa - pb) > max(abs(pa), abs(pb)) * Decimal("0.01"):
                continue
            similarity = SequenceMatcher(None, _words(a.description), _words(b.description)).ratio()
            if similarity >= LINE_MAYBE:
                scored.append((similarity, i, j))
    pairs, used_a, used_b = [], set(), set()
    for similarity, i, j in sorted(scored, reverse=True):
        if i not in used_a and j not in used_b:
            used_a.add(i)
            used_b.add(j)
            weight = Decimal(1) if similarity >= LINE_SAME else Decimal("0.5")
            pairs.append((i, j, weight))
    return sorted(pairs)


def line_diff(older: DupDoc, newer: DupDoc) -> list[DiffRow]:
    paired = {i: j for i, j, _ in pair_lines(older, newer)}
    left = [i for i in range(len(older.lines)) if i not in paired]
    right = [j for j in range(len(newer.lines)) if j not in paired.values()]
    # The same words with a different figure is one changed line, not one gone and one added.
    changed = {}
    for i in left:
        for j in right:
            same_words = _words(older.lines[i].description) == _words(newer.lines[j].description)
            if same_words and j not in changed.values():
                changed[i] = j
                break

    rows = []
    for i, a in enumerate(older.lines):
        if i in paired or i in changed:
            b = newer.lines[paired.get(i, changed.get(i))]
            status = "same" if i in paired and a.amount == b.amount else "changed"
            rows.append(DiffRow(status, b.description, a.amount, b.amount))
        else:
            rows.append(DiffRow("removed", a.description, a.amount, None))
    rows += [
        DiffRow("added", newer.lines[j].description, None, newer.lines[j].amount)
        for j in right
        if j not in changed.values()
    ]
    return rows


# --- signals ---------------------------------------------------------------------------------


def _signal(key, label, possible, found: tuple[int, str] | None) -> Signal:
    if found is None:
        return Signal(key, label, possible, 0, False, "Not on both invoices")
    return Signal(key, label, possible, found[0], True, found[1])


def _number(a: DupDoc, b: DupDoc):
    (core_a, suffix_a), (core_b, suffix_b) = (
        normalise_invoice_no(a.number),
        normalise_invoice_no(b.number),
    )
    if not core_a or not core_b:
        return None
    shown = f"{a.number} and {b.number}"
    if core_a == core_b:
        if suffix_a == suffix_b:
            return 30, f"{shown} are the same number once punctuation and copy marks are ignored"
        return 24, f"{shown} differ only by a suffix"
    confusable = core_a.translate(_CONFUSABLES) == core_b.translate(_CONFUSABLES)
    distance = _edits(core_a, core_b)
    if confusable or distance == 1:
        return 20, f"{shown} differ by one character"
    if distance == 2:
        return 10, f"{shown} differ by two characters"
    return 0, f"{shown} are different"


def _refs(doc: DupDoc) -> dict[str, str]:
    return {re.sub(r"[^A-Z0-9]", "", r.upper()): r for r in doc.freight_refs}


def _reference(a: DupDoc, b: DupDoc):
    left, right = _refs(a), _refs(b)
    if not left or not right:
        return None
    if shared := left.keys() & right.keys():
        return 20, f"Both are for {left[min(shared)]}"
    return 0, "Different shipment references"


def _lines(a: DupDoc, b: DupDoc):
    if not a.lines or not b.lines:
        return None, 0
    matched = sum((w for _, _, w in pair_lines(a, b)), ZERO)
    larger = max(len(a.lines), len(b.lines))
    share = matched * 100 / larger
    earned = 25 if share >= 90 else 18 if share >= 70 else 10 if share >= 50 else 0
    detail = f"{matched.normalize():f} of {larger} charge lines match"
    return (earned, detail), int(share)


def _amount(a: DupDoc, b: DupDoc):
    if a.total is None or b.total is None:
        return None
    if a.total == b.total:
        return 15, f"Both total {money(a.total, a.currency)}"
    gap = abs(a.total - b.total)
    pairs = pair_lines(a, b)
    only_a = [x for i, x in enumerate(a.lines) if i not in {p[0] for p in pairs}]
    only_b = [x for j, x in enumerate(b.lines) if j not in {p[1] for p in pairs}]
    unmatched = sum((x.amount or ZERO for x in only_b), ZERO) - sum(
        (x.amount or ZERO for x in only_a), ZERO
    )
    if (only_a or only_b) and abs(gap - abs(unmatched)) <= 1:
        return 10, f"The {money(gap, a.currency)} difference is exactly the lines that do not match"
    if gap <= max(abs(a.total), abs(b.total)) * Decimal("0.02"):
        return 10, f"Totals are within 2% ({money(gap, a.currency)} apart)"
    return 0, f"Totals are {money(gap, a.currency)} apart"


def _po(a: DupDoc, b: DupDoc):
    if not a.po_number or not b.po_number:
        return None
    left, right = (re.sub(r"[^A-Z0-9]", "", d.po_number.upper()) for d in (a, b))
    return (10, f"Both quote {a.po_number}") if left == right else (0, "Different PO numbers")


def _date(a: DupDoc, b: DupDoc):
    if not a.invoice_date or not b.invoice_date:
        return None
    days = abs((b.invoice_date - a.invoice_date).days)
    earned = 8 if days == 0 else 5 if days <= 7 else 2 if days <= 30 else 0
    apart = "1 day" if days == 1 else f"{days} days"
    words = "Same invoice date" if days == 0 else f"Invoice dates are {apart} apart"
    return earned, words


def _revision(a: DupDoc, b: DupDoc):
    for doc in (b, a):
        if found := _REVISION.search(doc.text):
            return 5, f"One says “{found[1].lower()}”"
    return 0, "Neither says it replaces the other"


def _channel(a: DupDoc, b: DupDoc):
    if not (a.sender and b.sender and a.attachment and b.attachment):
        return None
    stems = [re.sub(r"[\s_\-]*(\(\d+\)|copy)?\.pdf$", "", d.attachment.lower()) for d in (a, b)]
    same = a.sender.lower() == b.sender.lower() and stems[0] == stems[1]
    return (3, "Same sender and file name") if same else (0, "Different sender or file name")


def _recurring_guard(a: DupDoc, b: DupDoc, signal: Signal) -> Signal:
    """A fixed weekly or monthly charge repeats by design (LOGIC section 5, step 6)."""
    same_period = a.billing_period is not None and a.billing_period == b.billing_period
    if signal.key in ("amount", "date") and (a.recurring_vendor or b.recurring_vendor):
        if not same_period:
            return Signal(
                signal.key,
                signal.label,
                signal.possible,
                0,
                signal.available,
                "Ignored: this vendor bills the same charge regularly",
            )
    return signal


def _same_charge_types(a: DupDoc, b: DupDoc) -> bool:
    types = [{classify(x.description) for x in d.lines} - {"tax", "discount"} for d in (a, b)]
    return bool(types[0] & types[1])


def _hard_rules(a: DupDoc, b: DupDoc) -> tuple[str, ...]:
    if a.file_hash and a.file_hash == b.file_hash:
        return ("DUP-01",)
    core_a, suffix_a = normalise_invoice_no(a.number)
    core_b, suffix_b = normalise_invoice_no(b.number)
    if a.vendor_id == b.vendor_id and core_a and core_a == core_b:
        if a.total == b.total and suffix_a == suffix_b:
            return ("DUP-02",)
        return ("DUP-03",)
    # D-50: DUP-04 is for the same load billed under another number or by another company.
    if _refs(a).keys() & _refs(b).keys() and _same_charge_types(a, b):
        return ("DUP-04",)
    return ()


def compare(older: DupDoc, newer: DupDoc) -> Match:
    line_found, line_share = _lines(older, newer)
    signals = tuple(
        _recurring_guard(older, newer, signal)
        for signal in (
            _signal("number", "Invoice number", 30, _number(older, newer)),
            _signal("reference", "Shipment reference", 20, _reference(older, newer)),
            _signal("lines", "Charge lines", 25, line_found),
            _signal("amount", "Amount", 15, _amount(older, newer)),
            _signal("po", "PO number", 10, _po(older, newer)),
            _signal("date", "Invoice date", 8, _date(older, newer)),
            _signal("wording", "Revision wording", 5, _revision(older, newer)),
            _signal("channel", "Sender and file name", 3, _channel(older, newer)),
        )
    )

    possible = min(100, sum(s.possible for s in signals if s.available))
    earned = sum(s.earned for s in signals)
    ratio = Decimal(earned * 100) / possible if possible else ZERO
    score = min(100, int(ratio.quantize(Decimal(1), rounding=ROUND_HALF_UP)))

    hard = _hard_rules(older, newer)
    if hard and hard[0] != "DUP-03":
        return Match(100, "certain", hard, signals, True)

    identity = any(
        s.earned and (s.key in ("number", "reference") or (s.key == "lines" and line_share >= 70))
        for s in signals
    )
    trusted = identity and sum(bool(s.earned) for s in signals) >= 2
    if hard:  # DUP-03: always a group, shown at its signal score (D-01)
        label = "probable" if score >= PROBABLE else "possible"
        return Match(score, label, hard, signals, True)
    if score >= POSSIBLE and trusted:
        return Match(score, "probable" if score >= PROBABLE else "possible", hard, signals, True)
    label = "similar" if score >= SIMILAR else "none"
    return Match(score, label, hard, signals, False)
