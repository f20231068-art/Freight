"""Remove bank details before anything is cached, logged or returned (DECISIONS.md D-32)."""

import hashlib
import hmac
import re

from app.scrub import scrub

SENSITIVE_KEYS = frozenset(
    {
        "aba_number",
        "account_number",
        "bank_account",
        "bank_account_number",
        "bank_details",
        "iban",
        "routing_number",
        "swift_code",
    }
)

# "Account No: 1234 5678 90", "ABA# 021000021", "IBAN: GB82 WEST 1234 5698 7654 32".
# "Customer account" is a reference number used for PO matching, not a bank detail.
_IN_TEXT = re.compile(
    r"(?P<label>(?<!customer )\b(?:account|acct|a/c|routing|aba|iban)\b\.?"
    r"(?:[ \t]*(?:number|no\.?|#))?[ \t]*[:#]?[ \t]*)"
    r"(?P<number>(?:[A-Z]{2}\d{2}[ ]?(?:[A-Z0-9]{4}[ ]?){2,7}[A-Z0-9]{0,4})|\d(?:[ -]?\d){5,})",
    re.IGNORECASE,
)


def _digits(text: str) -> int:
    return sum(c.isdigit() for c in text)


def _canonical(number: str) -> str:
    return "".join(c for c in number if c.isalnum()).upper()


class Redactor:
    def __init__(self, fingerprint_key: str):
        self._key = fingerprint_key.encode()

    def fingerprint(self, number: str) -> str:
        """Keyed hash, so two invoices can be compared without keeping the number."""
        return hmac.new(self._key, _canonical(number).encode(), hashlib.sha256).hexdigest()

    def __call__(self, value, *, sensitive: bool = False):
        if isinstance(value, dict):
            return {
                k: self(v, sensitive=sensitive or str(k).lower() in SENSITIVE_KEYS)
                for k, v in value.items()
            }
        if isinstance(value, list | tuple):
            return [self(v, sensitive=sensitive) for v in value]
        if isinstance(value, bool):
            return value
        if sensitive and isinstance(value, str | int) and _digits(str(value)) >= 6:
            number = _canonical(str(value))
            return {
                "redacted": True,
                "last4": number[-4:],
                "fingerprint": self.fingerprint(number),
            }
        if isinstance(value, str):
            value = _IN_TEXT.sub(lambda m: f"{m['label']}****{_canonical(m['number'])[-4:]}", value)
            return scrub(value)
        return value
