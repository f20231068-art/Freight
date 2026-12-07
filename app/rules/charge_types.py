"""Charge types and description wording (docs/PO_MATCHING.md sections 2 and 4)."""

import re
from difflib import SequenceMatcher

# Order matters: the first group with a keyword in the description wins.
KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("tax", ("tax", "vat")),
    ("discount", ("discount", "credit")),
    ("fuel_surcharge", ("fuel surcharge", "fsc")),
    ("detention", ("detention", "det")),
    ("layover", ("layover",)),
    ("lumper", ("lumper", "unloading")),
    ("tonu", ("tonu", "truck ordered not used")),
    ("liftgate", ("liftgate", "lift gate")),
    ("inside_delivery", ("inside delivery",)),
    ("hazmat", ("hazmat", "hazardous")),
    ("tolls", ("toll", "tolls")),
    ("chassis", ("chassis",)),
    ("demurrage", ("demurrage",)),
    ("drayage", ("drayage",)),
    ("customs_duty", ("duty", "duties", "tariff")),
    ("documentation_fee", ("documentation", "doc fee")),
    ("terminal_fee", ("terminal", "port fee", "wharfage")),
    ("storage", ("storage", "warehousing")),
    ("handling", ("handling", "pick and pack")),
    ("labour", ("labor", "labour", "technician")),
    ("parts", ("parts", "filter", "filters", "tire", "tires", "brake", "brakes")),
    ("fuel", ("diesel", "fuel", "def fluid")),
    ("base_rate", ("linehaul", "line haul", "lh", "freight", "transportation", "base rate")),
    (
        "unspecified_accessorial",
        ("accessorial", "accessorials", "misc", "miscellaneous", "other charges", "surcharges"),
    ),
)

_PATTERNS = tuple(
    (charge_type, re.compile(r"\b(?:" + "|".join(map(re.escape, words)) + r")\b", re.IGNORECASE))
    for charge_type, words in KEYWORDS
)

PRIMARY = frozenset({"base_rate", "drayage", "fuel", "storage", "handling", "labour", "parts"})
NOT_CHECKED = frozenset({"tax", "discount"})
UNSPECIFIED = "unspecified_accessorial"


def classify(description: str) -> str:
    for charge_type, pattern in _PATTERNS:
        if pattern.search(description or ""):
            return charge_type
    return "other"


_PHRASES = ((r"\bline[\s-]+haul\b", "linehaul"), (r"\blift[\s-]+gate\b", "liftgate"))
_ALIASES = {
    "lh": "linehaul",
    "fsc": "fuel surcharge",
    "det": "detention",
    "labor": "labour",
    "chi": "chicago",
    "dal": "dallas",
    "atl": "atlanta",
    "hou": "houston",
    "lax": "los angeles",
    "mem": "memphis",
    "den": "denver",
    "sea": "seattle",
    "phx": "phoenix",
    "ewr": "newark",
    "sav": "savannah",
    "lgb": "long beach",
}
_STOP = frozenset(
    "to from the a of for per and charge charges fee service services load flat".split()
)
SAME_WORD = 0.85


def words(description: str) -> frozenset[str]:
    text = (description or "").lower()
    for pattern, replacement in _PHRASES:
        text = re.sub(pattern, replacement, text)
    found: set[str] = set()
    for token in re.findall(r"[a-z0-9]+", text):
        if any(c.isdigit() for c in token):
            continue
        found.update(_ALIASES.get(token, token).split())
    return frozenset(found - _STOP)


def _has(word: str, others: frozenset[str]) -> bool:
    return word in others or any(
        SequenceMatcher(None, word, other).ratio() >= SAME_WORD for other in others
    )


def contains(outer: frozenset[str], inner: frozenset[str]) -> bool:
    return all(_has(word, outer) for word in inner)


def identical(a: frozenset[str], b: frozenset[str]) -> bool:
    return contains(a, b) and contains(b, a)
