"""Turn printed strings into values. Anything doubtful becomes None, never a guess."""

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

CENT = Decimal("0.01")
_DATE_FORMATS = (
    "%m/%d/%Y",  # US vendors write month first
    "%Y-%m-%d",
    "%m-%d-%Y",
    "%d %b %Y",
    "%d %B %Y",
    "%b %d, %Y",
    "%B %d, %Y",
    "%m/%d/%y",
    "%m-%d-%y",
    "%d-%b-%Y",
)


def decimal(text: str | None) -> Decimal | None:
    if text is None:
        return None
    cleaned = re.sub(r"(?i)usd|cad|mxn|[$,\s]", "", str(text))
    if cleaned.startswith("(") and cleaned.endswith(")"):
        cleaned = "-" + cleaned[1:-1]
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        return None
    return value if value.is_finite() and abs(value) < Decimal("1e12") else None


def money(text: str | None) -> Decimal | None:
    value = decimal(text)
    return None if value is None else value.quantize(CENT)


def parse_date(text: str | None) -> date | None:
    if not text:
        return None
    cleaned = re.sub(r"\s+", " ", text.strip().rstrip("."))
    for pattern in _DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, pattern).date()
        except ValueError:
            continue
    return None


def currency(text: str | None) -> str:
    code = (text or "").strip().upper()
    return code if re.fullmatch(r"[A-Z]{3}", code) else "USD"


def references(text: str | None) -> list[str]:
    return [part.strip() for part in re.split(r"[;,]", text or "") if part.strip()]


def reference_key(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", text.upper())
