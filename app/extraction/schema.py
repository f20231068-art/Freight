"""What is read from every invoice. Amounts stay strings until normalised: never floats."""

from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class Value:
    text: str | None
    confidence: float = 0.0
    extractor: str = "none"
    page: int | None = None


EMPTY = Value(None)

HEADER_FIELDS = {
    "document_type": (
        "What this document is: invoice, credit_note, statement, quote, reminder, "
        "rate_confirmation, purchase_order, bill_of_lading, proof_of_delivery, packing_list "
        "or other"
    ),
    "vendor_name": "Name of the company that issued the invoice (the seller, not the bill-to)",
    "invoice_number": "The invoice number exactly as printed",
    "invoice_date": "Date of issue exactly as printed",
    "po_number": (
        "Purchase order number the buyer issued, from the invoice itself, not from an attached "
        "receipt. Leave empty if none, blank or zero"
    ),
    "currency": "Three letter currency code, for example USD",
    "subtotal": "Subtotal before tax, digits and decimal point only",
    "tax_total": "Total tax amount, digits and decimal point only",
    "total_amount": "Total amount due, digits and decimal point only",
    "payment_terms": "Payment terms, for example Net 30",
    "bill_to_name": "Company the invoice is billed to",
    "shipment_references": "PRO, BOL, load, shipment or container numbers, separated by commas",
    "revision_note": "Any wording saying this replaces or corrects an earlier invoice",
    "bank_account_number": "Bank account number to pay into, if printed",
}
LINE_FIELDS = {
    "description": "Description of the charge",
    "quantity": "Quantity, if printed",
    "unit": "Unit such as load, mile, hour or day",
    "unit_price": "Price per unit, digits and decimal point only",
    "amount": "Line amount, digits and decimal point only",
}


@dataclass
class Extraction:
    fields: dict[str, Value] = field(default_factory=dict)
    lines: list[dict[str, str | None]] = field(default_factory=list)
    line_confidence: float = 0.0
    text: str = ""
    extractor: str = "none"
    pages: int | None = None

    def get(self, name: str) -> Value:
        return self.fields.get(name, EMPTY)

    def to_json(self) -> dict:
        return asdict(self)

    @classmethod
    def from_json(cls, data: dict) -> "Extraction":
        data = dict(data)
        data["fields"] = {k: Value(**v) for k, v in data["fields"].items()}
        return cls(**data)
