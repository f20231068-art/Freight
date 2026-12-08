"""Facts on the page that identify a company, other than its name (D-78).

A name can be shortened, a logo or a trading name; these cannot. They are learned from a vendor's
approved bills and used to confirm Jev's guess at a name we do not know. A fact that two of our
vendors share (a factoring company's bank, a broker's MC number, our own email domain) proves
nothing and is ignored.
"""

import re
from dataclasses import dataclass
from difflib import SequenceMatcher

from app.rules.vendor import normalise_name

_NO = r"\s*(?:#|no\.?|num(?:ber)?\.?)?\s*[:#.\-]?\s*"
_MC = re.compile(rf"\bMC{_NO}(\d{{4,8}})\b", re.IGNORECASE)
_DOT = re.compile(rf"\b(?:US\s*)?DOT{_NO}(\d{{5,8}})\b", re.IGNORECASE)
_EIN = re.compile(
    rf"\b(?:F?EIN|Tax\s*ID|TIN|Federal\s*(?:Tax\s*)?ID){_NO}(\d{{2}}-?\d{{7}})\b", re.IGNORECASE
)
_DOMAIN = r"([a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)*\.[a-z]{2,})"
_EMAIL = re.compile(rf"[\w.+-]+@{_DOMAIN}", re.IGNORECASE)
_WEB = re.compile(rf"\b(?:https?://)?www\.{_DOMAIN}", re.IGNORECASE)
# Anyone can have an address here: it says nothing about which company sent the bill.
FREE_MAIL = frozenset(
    {
        "gmail.com",
        "googlemail.com",
        "yahoo.com",
        "ymail.com",
        "outlook.com",
        "hotmail.com",
        "live.com",
        "msn.com",
        "aol.com",
        "icloud.com",
        "me.com",
        "comcast.net",
        "att.net",
        "sbcglobal.net",
        "verizon.net",
        "proton.me",
        "protonmail.com",
        "zoho.com",
    }
)
LABELS = {
    "bank": "bank details",
    "mc": "MC number",
    "usdot": "USDOT number",
    "ein": "tax ID",
    "domain": "email domain",
}
SHORTLIST = 20


def _digits(value: str | None) -> str:
    return re.sub(r"\D", "", value or "")


@dataclass(frozen=True)
class PageFacts:
    mc: frozenset[str] = frozenset()
    usdot: frozenset[str] = frozenset()
    ein: frozenset[str] = frozenset()
    domains: frozenset[str] = frozenset()

    def to_json(self) -> dict:
        return {k: sorted(getattr(self, k)) for k in ("mc", "usdot", "ein", "domains")}

    @classmethod
    def from_json(cls, data: dict | None) -> "PageFacts":
        data = data or {}
        return cls(**{k: frozenset(data.get(k) or ()) for k in ("mc", "usdot", "ein", "domains")})


def facts_in(text: str) -> PageFacts:
    text = text or ""
    domains = {m.lower() for m in _EMAIL.findall(text)} | {m.lower() for m in _WEB.findall(text)}
    return PageFacts(
        mc=frozenset(_digits(m) for m in _MC.findall(text)),
        usdot=frozenset(_digits(m) for m in _DOT.findall(text)),
        ein=frozenset(_digits(m) for m in _EIN.findall(text)),
        domains=frozenset(d for d in domains if d not in FREE_MAIL),
    )


@dataclass(frozen=True)
class VendorRecord:
    """What we hold about one vendor, for comparing with a page."""

    id: int
    name: str
    aliases: tuple[str, ...] = ()
    bank: str | None = None  # keyed fingerprint, never the number
    mc: str | None = None
    usdot: str | None = None
    ein: str | None = None
    domain: str | None = None

    def held(self) -> dict[str, str]:
        found = {
            "bank": self.bank or "",
            "mc": _digits(self.mc),
            "usdot": _digits(self.usdot),
            "ein": _digits(self.ein),
            "domain": (self.domain or "").lower(),
        }
        return {k: v for k, v in found.items() if v}


def _shared(records: list[VendorRecord]) -> set[tuple[str, str]]:
    """(kind, value) pairs that more than one vendor holds."""
    seen: dict[tuple[str, str], set[int]] = {}
    for record in records:
        for kind, value in record.held().items():
            seen.setdefault((kind, value), set()).add(record.id)
    return {key for key, ids in seen.items() if len(ids) > 1}


def agreeing(
    record: VendorRecord, page: PageFacts, bank: str | None, records: list[VendorRecord]
) -> list[str]:
    """The facts on this page that match this vendor and no other: the labels, in order."""
    shared = _shared(records)
    on_page = {
        "bank": {bank} if bank else set(),
        "mc": page.mc,
        "usdot": page.usdot,
        "ein": page.ein,
        "domain": page.domains,
    }
    return [
        LABELS[kind]
        for kind, value in record.held().items()
        if value in on_page[kind] and (kind, value) not in shared
    ]


def differing(record: VendorRecord, page: PageFacts) -> list[str]:
    """Registration numbers we hold for this vendor that the page shows, but with other values.

    Bank changes have their own check. An email domain may change freely, so it is not compared.
    """
    shown = {"mc": page.mc, "usdot": page.usdot, "ein": page.ein}
    return [
        LABELS[kind]
        for kind, value in record.held().items()
        if kind in shown and shown[kind] and value not in shown[kind]
    ]


def resembles(domain: str, name: str) -> bool:
    """lonestardrayage.com or lsd.com for Lone Star Drayage; not our own domain beside it."""
    parts = domain.lower().split(".")
    label = parts[-2] if len(parts) >= 2 else parts[0]
    label = re.sub(r"[^a-z0-9]", "", label)
    words = normalise_name(name).split()
    compact = "".join(words)
    initials = "".join(w[0] for w in words)
    if not label or not compact:
        return False
    return (
        label in compact
        or compact in label
        or (len(initials) >= 2 and label.startswith(initials))
        or SequenceMatcher(None, label, compact).ratio() >= 0.6
    )


def learnable(page: PageFacts, bank: str | None, name: str) -> dict[str, str]:
    """What an approved bill can teach us about its vendor: only facts with a single value on
    the page, so that a broker's number beside the vendor's is not taken, and only a domain that
    looks like the vendor's name, so that our own is not."""
    found = {"bank": bank or ""}
    for kind, values in (("mc", page.mc), ("usdot", page.usdot), ("ein", page.ein)):
        found[kind] = next(iter(values)) if len(values) == 1 else ""
    domains = [d for d in page.domains if resembles(d, name)]
    found["domain"] = domains[0] if len(domains) == 1 else ""
    return {k: v for k, v in found.items() if v}


def shortlist(
    records: list[VendorRecord],
    name: str | None,
    text: str,
    page: PageFacts,
    bank: str | None,
    size: int = SHORTLIST,
) -> list[VendorRecord]:
    """The vendors most likely to have sent this page, best first: those whose facts are on it,
    then those whose name is printed on it, then by how close their name is to the name read."""
    wanted = normalise_name(name or "")
    words = f" {normalise_name(text)} "

    def score(record: VendorRecord) -> float:
        names = [normalise_name(n) for n in (record.name, *record.aliases)]
        names = [n for n in names if n]
        best = 0.0
        if wanted:
            best = max((SequenceMatcher(None, wanted, n).ratio() for n in names), default=0.0)
        if any(f" {n} " in words for n in names):
            best += 1.0
        if agreeing(record, page, bank, records):
            best += 2.0
        return best

    ranked = sorted(records, key=lambda r: (-score(r), r.name.lower()))
    return ranked[:size]
