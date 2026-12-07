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
    (
        charge_type,
        re.compile(
            r"\b(?:" + "|".join(map(re.escape, words)) + r")(?:es|s)?\b",  # plurals included
            re.IGNORECASE,
        ),
    )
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
_OCEAN_WORDS = frozenset({"freight", "cargo", "shipment", "waybill", "container"})


def _expanded(description: str) -> list[str]:
    """Words in order, with abbreviations expanded and numbers dropped."""
    text = (description or "").lower().replace("\u2192", " to ").replace("->", " to ")
    for pattern, replacement in _PHRASES:
        text = re.sub(pattern, replacement, text)
    tokens = re.findall(r"[a-z0-9]+", text)
    found: list[str] = []
    for token, following in zip(tokens, [*tokens[1:], ""], strict=True):
        if any(c.isdigit() for c in token):
            continue
        if token == "sea" and following in _OCEAN_WORDS:  # sea freight, not Seattle
            found.append(token)
        else:
            found.extend(_ALIASES.get(token, token).split())
    return found


def words(description: str) -> frozenset[str]:
    return frozenset(_expanded(description)) - _STOP


_CITIES = (
    "chicago", "dallas", "atlanta", "houston", "los angeles", "memphis", "denver", "seattle",
    "phoenix", "newark", "savannah", "long beach",
)  # fmt: skip
_CITY = re.compile(r"\b(?:" + "|".join(_CITIES) + r")\b")


def _route(description: str) -> tuple[str, str] | None:
    """(origin, destination) from the known cities named; "to B from A" reads as A to B."""
    tokens = _expanded(description)
    cities = _CITY.findall(" ".join(tokens))
    if len(cities) < 2:
        return None
    backwards = "to" in tokens and "from" in tokens and tokens.index("to") < tokens.index("from")
    return (cities[-1], cities[0]) if backwards else (cities[0], cities[-1])


def different_route(a: str, b: str) -> bool:
    """Both name two known cities and the routes differ, including the same pair reversed."""
    first, second = _route(a), _route(b)
    return bool(first and second) and first != second


_HYPHEN_ROUTE = re.compile(r"\b([a-z]{3,})\s*-\s*([a-z]{3,})\b")


def reversed_direction(a: str, b: str) -> bool:
    """For places not in the city list: "X to Y" or "X-Y" against its mirror image."""

    def ends(description):
        tokens = _expanded(description)
        if "to" not in tokens:
            pair = _HYPHEN_ROUTE.search((description or "").lower())
            return pair.groups() if pair else None
        if tokens.count("to") != 1 or "from" in tokens:
            return None
        at = tokens.index("to")
        before = [t for t in tokens[:at] if t not in _STOP]
        after = [t for t in tokens[at + 1 :] if t not in _STOP]
        return (before[-1], after[0]) if before and after else None

    first, second = ends(a), ends(b)
    return bool(first and second) and first == second[::-1] and first != second


def _has(word: str, others: frozenset[str]) -> bool:
    return word in others or any(
        SequenceMatcher(None, word, other).ratio() >= SAME_WORD for other in others
    )


def contains(outer: frozenset[str], inner: frozenset[str]) -> bool:
    return all(_has(word, outer) for word in inner)


def identical(a: frozenset[str], b: frozenset[str]) -> bool:
    return contains(a, b) and contains(b, a)
