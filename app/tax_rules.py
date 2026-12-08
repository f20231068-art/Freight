"""The tax rules: one document the AP lead can edit. Every version is kept in the rules table.

Version 0 is docs/TAX_RULES.md. Code takes only the maximum tax rates from the text; Gemini reads
the rest (DECISIONS.md D-76).
"""

import re
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select

from app.models import Rule
from app.settings import ROOT

RULE_ID = "TAX_RULES"
DEFAULT_FILE = ROOT / "docs" / "TAX_RULES.md"
MAX_TEXT = 60_000
_RATE = re.compile(r"more than \*\*(\d{1,2}(?:\.\d+)?)%\*\*")
_FUEL_RATE = re.compile(r"\*\*(\d{1,2}(?:\.\d+)?)%\*\* on fuel")


@dataclass(frozen=True)
class TaxRules:
    text: str
    version: int
    changed_by: str | None = None
    reason: str | None = None
    at: datetime | None = None

    @property
    def max_rate(self) -> Decimal:
        return limits(self.text)[0]

    @property
    def fuel_max_rate(self) -> Decimal:
        return limits(self.text)[1]


def limits(text: str) -> tuple[Decimal, Decimal]:
    """(maximum rate, maximum rate on fuel bills) as percentages, from section 9."""
    rate, fuel = _RATE.search(text), _FUEL_RATE.search(text)
    if rate is None or fuel is None:
        raise ValueError(
            "Section 9 must keep both maximum rates in the form 'more than **12%**' and "
            "'**15%** on fuel bills'."
        )
    return Decimal(rate.group(1)), Decimal(fuel.group(1))


def default_text() -> str:
    return DEFAULT_FILE.read_text(encoding="utf-8")


def current(session) -> TaxRules:
    row = session.scalars(
        select(Rule).where(Rule.rule_id == RULE_ID).order_by(Rule.version.desc())
    ).first()
    if row is None:
        return TaxRules(default_text(), 0)
    return TaxRules(
        row.params_json["text"], row.version, row.changed_by, row.reason, row.active_from
    )


def save(session, text: str, who: str, reason: str) -> TaxRules:
    text = text.replace("\r\n", "\n").strip() + "\n"
    if len(text) > MAX_TEXT:
        raise ValueError(f"The rules are longer than {MAX_TEXT:,} characters.")
    limits(text)
    now = current(session)
    if text == now.text:
        raise ValueError("Nothing has changed.")
    row = Rule(
        rule_id=RULE_ID,
        version=now.version + 1,
        params_json={"text": text},
        changed_by=who,
        reason=reason,
    )
    session.add(row)
    session.flush()
    return current(session)
