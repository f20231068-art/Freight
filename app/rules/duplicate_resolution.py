"""What an analyst may do with a pair of look-alikes (LOGIC doc section 5).

The system suggests and previews; it never applies a choice itself.
"""

from dataclasses import dataclass
from decimal import Decimal

from app.rules.duplicates import PROBABLE, DupDoc, Match, line_diff, money

SECOND_APPROVER_ABOVE = Decimal("25000.00")


@dataclass(frozen=True)
class Option:
    action: str  # keep_newer, keep_older, pay_difference, keep_both, discard_all
    fate: dict[str, str]  # invoice id -> rerun, superseded, duplicate, rejected, paid, difference
    second_approver: tuple[str, ...]  # reasons; empty when one person may decide


def _many(count: int, word: str) -> str:
    return f"one {word}" if count == 1 else f"{count} {word}s"


def suggest(
    older: DupDoc, newer: DupDoc, match: Match, *, older_paid: bool
) -> tuple[str | None, str]:
    rows = line_diff(older, newer)
    added = sum(r.status == "added" for r in rows)
    identical = older.total == newer.total and all(r.status == "same" for r in rows)
    higher = bool(newer.total and older.total and newer.total > older.total)

    if older_paid:
        if higher:
            extra = newer.total - older.total
            only = money(extra, newer.currency)
            return "pay_difference", f"The earlier one is paid. Only {only} is new."
        return "keep_older", "The earlier one is already paid and the new one asks for no more."
    if "DUP-01" in match.hard_rules or identical:
        return "keep_older", "The two ask for exactly the same thing, so keep the first one."
    reasons = []
    if any(s.key == "wording" and s.earned for s in match.signals):
        reasons.append("says it replaces the earlier one")
    if added and not any(r.status == "removed" for r in rows):
        reasons.append(f"adds {_many(added, 'charge')} and drops none")
    if reasons:
        return "keep_newer", f"The newer one {' and '.join(reasons)}."
    return None, "Nothing here says which one is right. Compare the pages or ask the vendor."


def options(
    older: DupDoc,
    newer: DupDoc,
    match: Match,
    *,
    older_paid: bool,
    uploaders: tuple[str, ...],
    resolver: str,
) -> list[Option]:
    shared = []
    total = (older.total or 0) + (newer.total or 0)
    if total > SECOND_APPROVER_ABOVE:
        shared.append(f"The group is over ${SECOND_APPROVER_ABOVE:,.0f}")
    if older_paid:
        shared.append("One of these is already paid")
    if resolver in uploaders:
        shared.append("You uploaded one of these")

    def option(action, older_fate, newer_fate, *extra):
        return Option(action, {older.id: older_fate, newer.id: newer_fate}, (*shared, *extra))

    keep_both_extra = (
        ["Keeping both on a strong match"] if match.hard_rules or match.score >= PROBABLE else []
    )
    if older_paid:
        found = [option("keep_older", "paid", "duplicate")]
        if newer.total and older.total and newer.total > older.total:
            found.append(option("pay_difference", "paid", "difference"))
        found.append(option("keep_both", "paid", "rerun", *keep_both_extra))
        return found
    return [
        option("keep_newer", "superseded", "rerun"),
        option("keep_older", "rerun", "duplicate"),
        option("keep_both", "rerun", "rerun", *keep_both_extra),
        option("discard_all", "rejected", "rejected"),
    ]


_SHARED = {"number": "invoice number", "reference": "shipment", "po": "PO number"}


def _list(words: list[str]) -> str:
    return " and ".join([", ".join(words[:-1]), words[-1]] if len(words) > 1 else words)


def explain(older: DupDoc, newer: DupDoc, match: Match) -> str:
    """What happened, in two or three plain sentences. Built from the evidence, not by a model."""
    name = older.number or "the earlier invoice"
    if "DUP-01" in match.hard_rules:
        return f"This is the same file as {name}, received a second time."

    rows = line_diff(older, newer)
    same = [_SHARED[s.key] for s in match.signals if s.key in _SHARED and s.earned >= 10]
    first = f"This has the same {_list(same)} as {name}." if same else f"This looks like {name}."
    if older.total == newer.total and all(r.status == "same" for r in rows):
        total = money(newer.total, newer.currency)
        return f"{first} The charges and the {total} total are identical."

    parts = [first]
    for status, words in (("added", "New"), ("removed", "Missing"), ("changed", "Changed")):
        found = [r for r in rows if r.status == status]
        if found:
            listed = _list(
                [
                    f"{r.description} ({money(r.newer if r.newer is not None else r.older)})"
                    for r in found
                ]
            )
            parts.append(f"{words} on the newer one: {listed}.")
    if older.total is not None and newer.total is not None and older.total != newer.total:
        gap = newer.total - older.total
        direction = "more" if gap > 0 else "less"
        parts.append(f"It asks for {money(abs(gap), newer.currency)} {direction}.")
    return " ".join(parts)


def describe(option: Option, older: DupDoc, newer: DupDoc) -> list[str]:
    """What will happen if this option is confirmed."""
    said = []
    for doc in (older, newer):
        name = doc.number or doc.id
        said.append(
            {
                "rerun": f"{name} continues and is checked again from PO match.",
                "superseded": f"{name} is marked superseded and will not be paid.",
                "duplicate": f"{name} is closed as a duplicate and will not be paid.",
                "rejected": f"{name} is rejected.",
                "paid": f"{name} stays paid.",
                "difference": (
                    f"{name} is approved for the difference only, "
                    f"{money((newer.total or 0) - (older.total or 0), newer.currency)}."
                ),
            }[option.fate[doc.id]]
        )
    if option.action == "keep_both":
        said.append("These two will not be flagged against each other again.")
    if option.action == "discard_all":
        said.append("One note is drafted to the vendor asking for a single clean invoice.")
    return said
