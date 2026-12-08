"""Snapshots the rules read, and what they return. No database or network here."""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Literal, Protocol

ZERO = Decimal("0")


@dataclass(frozen=True)
class POLine:
    line_no: int
    charge_type: str
    description: str
    unit: str | None = None
    unit_rate: Decimal | None = None
    max_qty: Decimal | None = None
    max_amount: Decimal | None = None
    consumed_qty: Decimal | None = None
    consumed_amount: Decimal | None = None


@dataclass(frozen=True)
class PO:
    po_no: str
    vendor_id: str
    approved_amount: Decimal
    status: str = "open"
    currency: str = "USD"
    billed: Decimal = ZERO
    reserved: Decimal = ZERO  # held by other undecided invoices
    amount_basis: str = "net"
    valid_from: date | None = None
    valid_till: date | None = None
    tolerance_pct: Decimal | None = None
    tolerance_cap: Decimal | None = None
    allowed_charge_types: tuple[str, ...] = ()
    lines: tuple[POLine, ...] = ()
    base_rate: Decimal | None = None
    requires_itemisation: bool = False
    freight_refs: tuple[str, ...] = ()
    single_shipment: bool = False
    rate_tolerance_pct: Decimal | None = None  # set on the PO; default 1%
    rate_ceiling_only: bool = False  # true: billing below the PO rate is fine

    @property
    def available(self) -> Decimal:
        return self.approved_amount - self.billed - self.reserved


@dataclass(frozen=True)
class InvoiceLine:
    description: str
    amount: Decimal | None
    charge_type: str | None = None
    qty: Decimal | None = None
    unit: str | None = None
    unit_price: Decimal | None = None


@dataclass(frozen=True)
class Invoice:
    vendor_id: str
    net_amount: Decimal
    total: Decimal
    currency: str = "USD"
    po_number: str | None = None
    po_number_confidence: float = 1.0  # how sure the reading is; 1.0 when a person typed it
    po_chosen: bool = False  # a person chose this PO: it is not second-guessed
    reference_fields: tuple[str, ...] = ()
    invoice_date: date | None = None
    service_date: date | None = None
    freight_refs: tuple[str, ...] = ()
    lines: tuple[InvoiceLine, ...] = ()


@dataclass(frozen=True)
class Vendor:
    id: str
    allow_po_inference: bool = False


@dataclass(frozen=True)
class RuleResult:
    rule_id: str
    outcome: Literal["exception", "note"]
    reason_params: dict = field(default_factory=dict)
    evidence: dict = field(default_factory=dict)
    version: int = 1


@dataclass(frozen=True)
class JudgeAnswer:
    answer: int | Literal["none", "unsure"]  # a PO line_no, "none" or "unsure"
    confidence: float = 0.0


class LineJudge(Protocol):
    """Answers one closed question: which of these PO lines is this invoice line?

    Advisory only. The rules decide what an answer means.
    """

    def ask(
        self, line_index: int, line: InvoiceLine, po: PO, candidates: tuple[POLine, ...]
    ) -> JudgeAnswer: ...


@dataclass(frozen=True)
class LineCheck:
    """What happened to one invoice line, shown to the analyst as evidence."""

    line_index: int
    charge_type: str
    status: Literal["matched", "type_allowed", "uncovered", "unverified"]
    po_line_no: int | None = None
    method: str | None = None  # "text" or "judge"
    guess: int | None = None  # the PO line the judge leaned to, when not sure enough
    sure: float = 0.0

    @property
    def covered(self) -> bool:
        return self.status in ("matched", "type_allowed")


@dataclass(frozen=True)
class Criterion:
    """One reason for or against allotting an invoice to a PO."""

    key: str  # items, rates, reference, dates, balance
    earned: Decimal
    possible: int
    detail: str


@dataclass(frozen=True)
class Allocation:
    po_no: str
    score: int  # 0-100, of what could be measured
    earned: Decimal
    criteria: tuple[Criterion, ...]
    blocker: str | None = None  # why it cannot be allotted automatically
    main_missing: int | None = None  # main charges this PO does not carry; None if not comparable


@dataclass(frozen=True)
class POResult:
    po_no: str | None
    match_method: str | None
    results: tuple[RuleResult, ...] = ()
    candidates: tuple[str, ...] = ()  # best first
    suggested_po: str | None = None
    line_checks: tuple[LineCheck, ...] = ()
    excluded: dict = field(default_factory=dict)  # po_no -> why it was not a candidate
    allocation: tuple[Allocation, ...] = ()  # every PO scored, best first

    @property
    def rules(self) -> set[str]:
        return {r.rule_id for r in self.results if r.outcome == "exception"}

    @property
    def notes(self) -> set[str]:
        return {r.rule_id for r in self.results if r.outcome == "note"}

    @property
    def outcome(self) -> str:
        if self.rules:
            return "exception"
        return "pass_with_note" if self.notes else "pass"
