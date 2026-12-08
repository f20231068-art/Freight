"""The closed questions Jev is asked about a whole document. The pipeline decides what to do.

Jev can hold an invoice or stop a rejection. Nothing here can approve one.
"""

MAX_TEXT = 12_000  # characters of page text sent
SURE = 0.7

KINDS = {
    "bill": "It asks the reader to pay a specific new charge now, whatever its title says",
    "quote": "A price or estimate offered in advance: nothing is owed yet",
    "statement": "A summary of an account that lists earlier invoices and their balance",
    "credit_note": "It reduces or refunds money already billed",
    "reminder": "It chases payment of something billed before",
    "other": "Anything else, such as a delivery document, order, receipt or letter",
}


def kind_of(judge, text: str) -> tuple[str, float]:
    return judge.choose(
        {"document": text[:MAX_TEXT]},
        "What is this document? Judge by what it asks the reader to do, not by its title.",
        KINDS,
    )


def is_printed(judge, text: str, thing: str) -> tuple[str, float]:
    return judge.choose(
        {"document": text[:MAX_TEXT]},
        f"Is there {thing} printed on this document? A statement or bill reference that "
        "identifies this one bill counts as an invoice number; an account or customer number "
        "does not.",
        {"printed": f"Yes, the document shows {thing}", "absent": "No, it does not"},
    )


def second_opinion(judge, text: str, values: dict, orders: list[dict]) -> tuple[str, float]:
    return judge.choose(
        {"document": text[:MAX_TEXT], "values_read": values, "purchase_orders": orders},
        "An invoice passed the arithmetic and purchase order checks and is about to be approved "
        "for payment of values_read.total. Compare the document with the values read. Approve "
        "only if the document asks for exactly that amount, once, for services the purchase "
        "order covers. A paid earlier balance, a stated late fee policy, subtotals and payment "
        "instructions are normal and no reason to hold it.",
        {
            "accept": "The document supports paying exactly the amount read",
            "review": "A person must look: a different or extra amount is due, there is more than "
            "one invoice, a note changes or splits the amount, charges are missing or repeated, "
            "it shows as already paid, or a charge is outside the purchase order",
            "reject": "The document does not ask for payment at all",
        },
    )


def same_company(
    judge, name: str | None, text: str, vendors: list[str]
) -> tuple[str | None, float]:
    """Which of these known vendors issued this, and how sure Jev is; None when none did.

    The pipeline decides what the answer is worth (D-78)."""
    criteria = {f"v{i}": v for i, v in enumerate(vendors)}
    criteria["none"] = "None of these companies issued the document"
    choice, sure = judge.choose(
        {"name_read": name or "(no company name could be read)", "document": text[:MAX_TEXT]},
        "Which of these companies issued this document? The issuer is the seller asking to be "
        "paid, not the company billed. The name read may be a logo, a short form or a trading "
        "name; when it is missing, use the letterhead, remit-to address, email or web domain, and "
        "MC or USDOT number. Answer none unless it is clearly the same company.",
        criteria,
    )
    return (criteria[choice] if choice in criteria and choice != "none" else None), sure
