"""Tier 1: read a digital PDF's own text. Free, local and deterministic.

A value is trusted (0.95) when it passes its shape check and, for money, the page adds up.
Anything else is left low or empty so tier 2 or a person looks at it.
"""

import re
from decimal import Decimal

from app.external import Redactor
from app.extraction import normalise as n
from app.extraction.schema import Extraction, Value

TRUSTED, PLAUSIBLE, WEAK = 0.95, 0.88, 0.6
MONEY = r"\(?-?\$?\s?\d[\d,]*\.\d{2}\)?"
_UNITS = r"loads?|miles?|mi|hours?|hrs?|days?|pallets?|gallons?|gal|ea|each|trips?|cwt"

_NEXT_LABEL = re.compile(r"\s{2,}|\s(?=(?:Bill To|Invoice|PO|Shipment|Terms|Date)\b[^:]{0,12}:)")
_NUMBER = re.compile(r"\b(?:invoice|inv)\.?\s*(?:no\.?|number|num|#)\s*[:#]?\s*(.+)", re.I)
_DATE = re.compile(r"\b(?:invoice date|date of issue|date)\s*[:#]?\s*(.+)", re.I)
_PO = re.compile(r"\b(?:p\.?o\.?|purchase order)\s*(?:number|no\.?|#)?\s*[:#]\s*(\S+)", re.I)
_REF = re.compile(r"\b(?:shipment ref(?:erence)?|load no\.?|bol|pro)\s*[:#]\s*(.+)", re.I)
_TERMS = re.compile(r"\bterms\s*[:#]\s*(.+)", re.I)
_BILL_TO = re.compile(r"\bbill(?:ed)? to\s*[:#]?\s*(.+)", re.I)
_TOTAL = re.compile(
    r"\b(?:total due|amount due|balance due|grand total|invoice total|^total)\b"
    r"(?:\s*\([A-Z]{3}\))?"  # a currency in brackets after the label
    rf"[^\d$(-]*({MONEY})",
    re.I | re.M,
)
_SUBTOTAL = re.compile(rf"\bsub\s?total\b[^\d$(-]*({MONEY})", re.I)
_TAX = re.compile(
    rf"\b(?:sales tax|tax)\b(?!\s*id)[^\d$(-]*(?:\d+(?:\.\d+)?%[^\d$(-]*)?({MONEY})", re.I
)
_ITEM = re.compile(
    rf"^(?P<desc>.*?[A-Za-z].*?)"
    rf"(?:\s+(?P<qty>\d+(?:\.\d+)?)(?:\s+(?P<unit>{_UNITS}))?\s+(?P<rate>{MONEY}))?"
    rf"\s+(?P<amount>{MONEY})$",
    re.I,
)
_NOT_AN_ITEM = re.compile(r"^(sub\s?total|total|sales tax|tax|amount due|balance|paid)\b", re.I)
_TITLE = re.compile(
    r"\s+(?:tax\s+)?(?:commercial\s+)?(invoice|credit memo|credit note|statement|"
    r"quote|quotation|estimate|pro ?forma(?: invoice)?|payment reminder)\s*$",
    re.I,
)
_REVISION = re.compile(
    r"\b(revised|corrected|amended|replaces|supersedes|credit and rebill)\b", re.I
)
_BANK = re.compile(r"\b(?:account|acct)\.?\s*(?:number|no\.?|#)?\s*[:#]?\s*(\d[\d -]{5,}\d)", re.I)

DOC_TYPES = (
    ("credit_note", r"credit (memo|note)"),
    ("statement", r"\bstatement\b|balance forward"),
    ("quote", r"\b(quote|quotation|estimate|pro ?forma)\b"),
    ("reminder", r"payment reminder|past due notice"),
)


def document_type(text: str) -> str:
    head = text[:600].lower()
    for name, pattern in DOC_TYPES:
        if re.search(pattern, head):
            return name
    return "invoice" if "invoice" in text.lower() else "other"


def _labelled(pattern: re.Pattern, lines: list[str]) -> str | None:
    for line in lines:
        if found := pattern.search(line):
            return _NEXT_LABEL.split(found[1].strip())[0].strip() or None
    return None


def read_text(text: str, redactor: Redactor) -> Extraction:
    bank = _BANK.search(text)
    text = redactor(text)  # nothing past here sees a full account number
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    result = Extraction(text=text, extractor="text_layer")
    if not lines:
        return result

    def put(name: str, value: str | None, confidence: float) -> None:
        if value:
            result.fields[name] = Value(value, confidence, "text_layer", 1)

    title = _TITLE.search(lines[0])
    put("vendor_name", _TITLE.sub("", lines[0]).strip(), PLAUSIBLE if title else WEAK)
    put("document_type", document_type(text), TRUSTED)

    number = _labelled(_NUMBER, lines)
    if number:
        shaped = bool(re.search(r"\d", number)) and len(number) <= 40
        put("invoice_number", number, TRUSTED if shaped else WEAK)
    for line in lines:
        found = _DATE.search(line)
        if found:
            words = _NEXT_LABEL.split(found[1].strip())[0].strip()
            put("invoice_date", words, TRUSTED if n.parse_date(words) else WEAK)
            break
    put("po_number", _labelled(_PO, lines), TRUSTED)
    put("shipment_references", _labelled(_REF, lines), TRUSTED)
    put("payment_terms", _labelled(_TERMS, lines), PLAUSIBLE)
    put("bill_to_name", _labelled(_BILL_TO, lines), PLAUSIBLE)
    put("currency", "CAD" if re.search(r"\bCAD\b", text) else "USD", TRUSTED)
    if found := _REVISION.search(text):
        put("revision_note", found[1], PLAUSIBLE)
    if bank:
        digits = re.sub(r"\D", "", bank[1])
        put("bank_last4", digits[-4:], 1.0)
        put("bank_fingerprint", redactor.fingerprint(digits), 1.0)

    start = next(
        (
            i + 1
            for i, x in enumerate(lines)
            if "description" in x.lower() and "amount" in x.lower()
        ),
        None,
    )
    if start is not None:
        for line in lines[start:]:
            if re.match(r"(sub\s?total|total)\b", line, re.I):
                break
            found = _ITEM.match(line)
            if found and not _NOT_AN_ITEM.match(found["desc"]):
                result.lines.append(
                    {
                        "description": found["desc"].strip(),
                        "quantity": found["qty"],
                        "unit": found["unit"],
                        "unit_price": found["rate"],
                        "amount": found["amount"],
                    }
                )

    totals = _TOTAL.findall(text)
    subtotal = _SUBTOTAL.search(text)
    tax = _TAX.search(text)
    amounts = [n.money(x["amount"]) for x in result.lines]
    lines_sum = sum((a for a in amounts if a is not None), Decimal(0)) if amounts else None
    total = n.money(totals[-1]) if totals else None
    tax_value = n.money(tax[1]) if tax else Decimal(0)
    adds_up = (
        total is not None
        and lines_sum is not None
        and (abs(lines_sum + tax_value - total) <= 1 or abs(lines_sum - total) <= 1)
    )
    if totals:
        distinct = {n.money(t) for t in totals}
        confidence = WEAK if len(distinct) > 1 else TRUSTED if adds_up else 0.92
        put("total_amount", totals[-1], confidence)
    put("subtotal", subtotal[1] if subtotal else None, TRUSTED)
    put("tax_total", tax[1] if tax else None, TRUSTED)
    result.line_confidence = TRUSTED if adds_up else PLAUSIBLE if result.lines else 0.0
    return result
