"""One fixed sentence per rule, filled with values. No model writes a reason."""

from decimal import Decimal

from app.rules.duplicates import money

# rule id -> (sentence, the field to highlight on screen)
_SENTENCES: dict[str, tuple[str, str]] = {
    "INTAKE_EMPTY_FILE": ("The file is empty", "file"),
    "INTAKE_UNSUPPORTED_FILE": ("The file is not a PDF", "file"),
    "FILE_ENCRYPTED": ("The PDF is password-protected", "file"),
    "FILE_CORRUPT": ("The PDF could not be opened", "file"),
    "FILE_TOO_LARGE": ("The file is too large to process", "file"),
    "DOC_NOT_INVOICE": ("This is a {doc_type}, not an invoice", "number"),
    "MISSING_INVOICE_NO": ("No invoice number on the page", "number"),
    "MISSING_INVOICE_DATE": ("No invoice date on the page", "date"),
    "MISSING_VENDOR": ("No vendor name could be read", "vendor"),
    "UNREAD_INVOICE_NO": ("Type the invoice number: it is on the page but was not read", "number"),
    "UNREAD_INVOICE_DATE": ("Type the invoice date: it is on the page but was not read", "date"),
    "DOC_TYPE_DISPUTED": (
        "Titled like a {doc_type}, but Jev reads it as a bill to pay: check before paying",
        "number",
    ),
    "DOC_SPLIT_UNCHECKED": (
        "Could not check whether this file holds more than one invoice",
        "file",
    ),
    "MISSING_SIGNATURE": ("No signature, stamp or named sign-off on any page", "file"),
    "SIGNATURE_UNCLEAR": ("Check the page for a signature or stamp: could not tell", "file"),
    "SIGNATURE_UNCHECKED": (
        "The signature check did not run: look for a signature or stamp",
        "file",
    ),
    "JEV_REVIEW": ("Jev's second look: check the page before paying", "total"),
    "JEV_NOT_PAYABLE": ("Jev's second look: the page may not ask for payment", "total"),
    "MISSING_TOTAL": ("No total could be read", "total"),
    "LOW_CONF_VENDOR": ("Check the vendor name: read with {pct}% confidence", "vendor"),
    "LOW_CONF_INVOICE_NO": ("Check the invoice number: read with {pct}% confidence", "number"),
    "LOW_CONF_INVOICE_DATE": ("Check the invoice date: read with {pct}% confidence", "date"),
    "LOW_CONF_TOTAL": ("Check the total: read with {pct}% confidence", "total"),
    "LOW_CONF_PO": ("Check the PO number: read with {pct}% confidence", "po"),
    "LOW_CONF_LINES": ("Check the charge lines: read with {pct}% confidence", "total"),
    "INVOICE_NO_IS_PO": ("The invoice number is the same as the PO number", "number"),
    "AMBIGUOUS_DATE": ("The invoice date could not be understood: {value}", "date"),
    "MATH_LINE": ("Quantity times rate is not the line amount: {line}", "total"),
    "MATH_LINES_SUBTOTAL": ("Lines add to {lines_sum}, subtotal says {subtotal}", "total"),
    "MATH_TOTAL": ("Lines {lines_sum} plus tax {tax} do not make the total {total}", "total"),
    "VENDOR_UNKNOWN": ("{name} is not in the vendor list", "vendor"),
    "VENDOR_BLOCKED": ("{name} is {status}", "vendor"),
    "VENDOR_ID_CHANGED": (
        "The {what} on the page differs from this vendor's earlier bills: verify the vendor",
        "vendor",
    ),
    "VENDOR_FACTS_OTHER": (
        "The {what} on the page belongs to {other}: check which company sent this",
        "vendor",
    ),
    "VENDOR_BANK_CHANGED": (
        "Bank details differ from the vendor record: verify by phone",
        "vendor",
    ),
    "PO_NOT_FOUND": ("No purchase order matches", "po"),
    "PO_AMBIGUOUS": ("More than one PO fits", "po"),
    "PO_NUMBER_CONFLICT": (
        "{stated_po} is printed, but the charges and references point to {other}: "
        "choose the right PO",
        "po",
    ),
    "PO_NUMBER_NOT_OURS": (
        "{stated_po} is printed but is not one of our POs; the charges fit {po}: confirm it",
        "po",
    ),
    "PO_NUMBER_UNSURE": (
        "The PO number was read as {po} with {pct}% confidence and nothing else confirms it: "
        "check the page",
        "po",
    ),
    "PO_CONFIRM_INFERRED": ("{po} was inferred and needs a person to confirm it", "po"),
    "PO_VENDOR_MISMATCH": ("{po} belongs to another vendor", "po"),
    "PO_CLOSED": ("{po} is {status}", "po"),
    "PO_EXPIRED": ("Service date is outside the dates of {po}", "date"),
    "CURRENCY_MISMATCH": ("Invoice is in {invoice_currency}, PO is in {po_currency}", "total"),
    "TOL_EXCEEDED": ("Over what is left on {po} by {over}", "total"),
    "PO_INSUFFICIENT_FUNDS": ("{po} has {available} left; this invoice is {amount}", "total"),
    "PO_CUMULATIVE_OVERRUN": ("Total billed on {po} would pass the approved amount", "total"),
    "ACCESSORIAL_NOT_ON_PO": ("Extra charges of {total} are not on the PO (limit {cap})", "total"),
    "ACCESSORIAL_UNSPECIFIED": ("Unexplained charges of {total}: ask for a breakdown", "total"),
    "BREAKDOWN_REQUIRED": ("{po} needs an itemised invoice", "total"),
    "PO_ITEMS_MISMATCH": ("None of the main charges are on {po}", "po"),
    "PO_LINE_NOT_ON_PO": ("Not on {po}: {lines}", "po"),
    "PO_LINE_UNVERIFIED": ("Could not confirm against {po}: {lines}", "po"),
    "RATE_MISMATCH": ("{line} is billed at a different rate from {po}", "total"),
    "PO_QTY_EXCEEDED": ("More {description} than {po} allows", "total"),
    "PO_LINE_CAP_EXCEEDED": ("{description} is over its limit on {po}", "total"),
    "DATE_FUTURE": ("The invoice is dated in the future", "date"),
    "DATE_STALE": ("The invoice is more than 180 days old", "date"),
    "TAX_ON_EXEMPT": ("A tax-exempt vendor has charged tax", "total"),
    "TAX_NOT_EXPECTED": (
        "Tax is charged, but the tax rules expect none on these charges",
        "total",
    ),
    "TAX_MISSING": (
        "No tax is charged, but the tax rules expect it: it may be inside the prices, "
        "or use tax may be owed",
        "total",
    ),
    "TAX_INCLUDED_UNSTATED": (
        "The page says prices include tax but gives no amount: enter the amount before tax",
        "total",
    ),
    "TAX_UNSURE": ("Check the tax: Gemini is only {pct}% sure it is {case}", "total"),
    "TAX_UNCHECKED": ("The tax check did not run: check the tax on the page", "total"),
    "TAX_READINGS_DIFFER": (
        "{which}: check the tax on the page",
        "total",
    ),
    "TAX_NOT_ADDED": (
        "Tax of {tax} is shown but not added to the total, and the page does not say the "
        "prices include it",
        "total",
    ),
    "TAX_RATE_HIGH": (
        "Tax is {rate}% of the amount before tax, above the {limit}% maximum",
        "total",
    ),
    "APPROVAL_LIMIT": ("Above {limit}: a lead has to approve it", "total"),
    "DUP_CERTAIN": ("Certain duplicate", "number"),
    "DUP_PROBABLE": ("Probable duplicate", "number"),
    "DUP_POSSIBLE_REVISION": ("Possible duplicate", "number"),
    "ROUNDING": ("Totals differ by a rounding amount", "total"),
}
_MONEY = {"over", "available", "amount", "total", "cap", "lines_sum", "subtotal", "tax", "limit"}

VENDOR_REQUESTS = {
    "MISSING_SIGNATURE": "Invoice {no} for {total} is not signed off. Please resend it signed, "
    "stamped, or naming who authorised it.",
    "MISSING_INVOICE_NO": "Your invoice dated {date} for {total} has no invoice number. "
    "Please resend it with an invoice number.",
    "MISSING_INVOICE_DATE": "Invoice {no} for {total} has no invoice date. "
    "Please resend it with the date of issue.",
    "INTAKE_UNSUPPORTED_FILE": "The attachment {file} is not a PDF. "
    "Please resend the invoice as a PDF.",
    "INTAKE_EMPTY_FILE": "The attachment {file} is empty. Please resend the invoice.",
    "FILE_ENCRYPTED": "Invoice {file} is password-protected. Please resend an unlocked PDF.",
    "FILE_CORRUPT": "We could not open {file}. Please resend the invoice as a PDF.",
    "DOC_NOT_INVOICE": "The document {file} appears not to be an invoice, so it has not been "
    "entered for payment.",
}


def _some(items: list, show: int = 3, width: int = 70) -> str:
    """The first few, shortened: a message is read, not scrolled."""
    short = [s if len(s) <= width else f"{s[: width - 1].rstrip()}…" for s in map(str, items)]
    more = f" and {len(short) - show} more" if len(short) > show else ""
    return "; ".join(short[:show]) + more


def finding(rule_id: str, kind: str = "exception", **params) -> dict:
    sentence, field = _SENTENCES.get(rule_id, (rule_id.replace("_", " ").capitalize(), "total"))
    shown = {}
    for key, value in params.items():
        if isinstance(value, list):
            value = _some(value)
        elif key in _MONEY and value is not None:
            value = money(Decimal(str(value)))
        shown[key] = value
    try:
        text = sentence.format(**shown)
    except (KeyError, IndexError):
        text = rule_id.replace("_", " ").capitalize()
    return {"id": rule_id, "text": text, "field": field, "kind": kind}
