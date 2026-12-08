"""Which company sent this? (LOGIC doc S8, E39; brief C1.)

Registration numbers beat names, because names vary. A fuzzy hit passes but suggests an alias for a
person to confirm.
"""

import re
from dataclasses import dataclass
from difflib import SequenceMatcher

FUZZY_MIN = 0.90
_SUFFIXES = frozenset(
    {
        "llc",
        "inc",
        "co",
        "corp",
        "corporation",
        "ltd",
        "company",
        "incorporated",
        "limited",
        "lp",
        "llp",
    }
)


@dataclass(frozen=True)
class KnownVendor:
    id: str
    name: str
    aliases: tuple[str, ...] = ()
    mc_number: str | None = None
    usdot_number: str | None = None


@dataclass(frozen=True)
class VendorMatch:
    vendor_id: str
    method: str  # mc_number, usdot_number, name, alias, similar_name
    matched_on: str
    suggest_alias: bool = False


def normalise_name(name: str) -> str:
    words = re.findall(r"[a-z0-9]+", (name or "").lower().replace("&", " and "))
    while words and words[-1] in _SUFFIXES:
        words.pop()
    return " ".join(words)


def _digits(value: str | None) -> str:
    return re.sub(r"\D", "", value or "")


def match_vendor(
    vendors: tuple[KnownVendor, ...],
    name: str | None,
    mc_number: str | None = None,
    usdot_number: str | None = None,
) -> VendorMatch | None:
    """None when nothing matches, or when two companies match equally (never guess)."""

    def only(hits: list[tuple[KnownVendor, str]], method: str, **extra) -> VendorMatch | None:
        if len({v.id for v, _ in hits}) != 1:
            return None
        vendor, matched_on = hits[0]
        return VendorMatch(vendor.id, method, matched_on, **extra)

    for method, value in (("mc_number", mc_number), ("usdot_number", usdot_number)):
        wanted = _digits(value)
        hits = [(v, wanted) for v in vendors if wanted and _digits(getattr(v, method)) == wanted]
        if hits:
            return only(hits, method)

    wanted = normalise_name(name or "")
    if not wanted:
        return None
    hits = [(v, v.name) for v in vendors if normalise_name(v.name) == wanted]
    if hits:
        return only(hits, "name")
    hits = [(v, a) for v in vendors for a in v.aliases if normalise_name(a) == wanted]
    if hits:
        return only(hits, "alias")
    hits = [
        (v, candidate)
        for v in vendors
        for candidate in (v.name, *v.aliases)
        if SequenceMatcher(None, wanted, normalise_name(candidate)).ratio() >= FUZZY_MIN
    ]
    return only(hits, "similar_name", suggest_alias=True) if hits else None
