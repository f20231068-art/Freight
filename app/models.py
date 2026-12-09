"""The 16 tables of LOGIC doc section 9, plus `jobs`, `users` and `po_lines`
(DECISIONS.md D-24, D-34).

Columns the doc does not list are marked with the decision, rule or edge case needing them.
"""

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    JSON,
    Enum,
    ForeignKey,
    Index,
    LargeBinary,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.enums import (
    AmountBasis,
    Channel,
    GroupStatus,
    InvoiceStatus,
    JobStatus,
    LedgerMovement,
    POStatus,
    UserRole,
    VendorStatus,
)
from app.types import DecimalText, Money, UTCDateTime, utcnow

NAMING = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


def _enum(cls: type[StrEnum]) -> Enum:
    return Enum(
        cls,
        native_enum=False,
        create_constraint=False,
        validate_strings=True,
        length=32,
        values_callable=lambda members: [m.value for m in members],
    )


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    channel: Mapped[Channel] = mapped_column(_enum(Channel))
    sender: Mapped[str | None] = mapped_column(String(320))
    subject: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str | None] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    uploaded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    # Mail provider IDs: skip already-seen mail and reply in-thread.
    source_message_id: Mapped[str | None] = mapped_column(String(200), unique=True)
    thread_id: Mapped[str | None] = mapped_column(String(200))


class File(Base):
    """One row per distinct content. Never updated: originals are immutable."""

    __tablename__ = "files"

    id: Mapped[int] = mapped_column(primary_key=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("messages.id"))  # first receipt
    file_hash: Mapped[str] = mapped_column(String(64), unique=True)
    storage_path: Mapped[str] = mapped_column(Text)
    mime: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int]
    pages: Mapped[int | None]
    has_text_layer: Mapped[bool | None]


class FileContent(Base):
    """The original's bytes, so it survives a host that wipes its disk (D-87)."""

    __tablename__ = "file_contents"

    file_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    content: Mapped[bytes] = mapped_column(LargeBinary)


class Invoice(Base):
    __tablename__ = "invoices"
    # Deliberately not unique: revisions and look-alikes must be stored and scored.
    __table_args__ = (
        Index(None, "vendor_id", "invoice_no_norm", "invoice_suffix"),
        Index(None, "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    file_id: Mapped[int | None] = mapped_column(ForeignKey("files.id"))  # null for E01
    message_id: Mapped[int] = mapped_column(ForeignKey("messages.id"))  # D-07
    filename: Mapped[str | None] = mapped_column(Text)  # name on this receipt
    parent_invoice_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.id"))
    status: Mapped[InvoiceStatus] = mapped_column(
        _enum(InvoiceStatus), default=InvoiceStatus.RECEIVED
    )
    doc_type: Mapped[str | None] = mapped_column(String(32))
    vendor_id: Mapped[int | None] = mapped_column(ForeignKey("vendors.id"))
    invoice_no: Mapped[str | None] = mapped_column(String(100))
    invoice_no_norm: Mapped[str | None] = mapped_column(String(100))
    invoice_suffix: Mapped[str | None] = mapped_column(String(20))
    invoice_date: Mapped[date | None]
    currency: Mapped[str | None] = mapped_column(String(3))
    subtotal: Mapped[Decimal | None] = mapped_column(Money)
    tax: Mapped[Decimal | None] = mapped_column(Money)
    total: Mapped[Decimal | None] = mapped_column(Money)
    net_amount: Mapped[Decimal | None] = mapped_column(Money)
    approved_amount: Mapped[Decimal | None] = mapped_column(Money)  # partial pay, pay difference
    tax_treatment: Mapped[str | None] = mapped_column(String(20))
    po_id: Mapped[int | None] = mapped_column(ForeignKey("purchase_orders.id"))
    po_match_method: Mapped[str | None] = mapped_column(String(10))
    decision: Mapped[str | None] = mapped_column(String(32))
    decision_reason: Mapped[str | None] = mapped_column(Text)
    rule_version_set: Mapped[dict | None] = mapped_column(JSON)
    overrides: Mapped[list | None] = mapped_column(JSON)  # D-15
    vendor_draft: Mapped[dict | None] = mapped_column(JSON)  # LOGIC section 8
    assigned_to: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    view: Mapped[dict | None] = mapped_column(JSON)  # the explained decision, as shown
    approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    approved_by: Mapped[str | None] = mapped_column(String(80))
    paid_at: Mapped[datetime | None] = mapped_column(UTCDateTime)  # D-22
    payment_hold: Mapped[bool] = mapped_column(default=False)  # D-22
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)  # recycle bin (D-93)
    deleted_by: Mapped[str | None] = mapped_column(String(80))
    deleted_reason: Mapped[str | None] = mapped_column(String(60))
    deleted_from: Mapped[str | None] = mapped_column(String(32))  # status before deletion
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class InvoiceField(Base):
    """Field values with provenance. An edit adds a row; the newest row is current."""

    __tablename__ = "invoice_fields"
    __table_args__ = (Index(None, "invoice_id", "field"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id"))
    field: Mapped[str] = mapped_column(String(80))
    value: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float | None]
    source_page: Mapped[int | None]
    bbox: Mapped[list | None] = mapped_column(JSON)  # page fractions [x1, y1, x2, y2]
    extractor: Mapped[str] = mapped_column(String(32))
    edited_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    edited_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class LineItem(Base):
    __tablename__ = "line_items"
    __table_args__ = (Index(None, "invoice_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id"))
    line_no: Mapped[int]
    description: Mapped[str | None] = mapped_column(Text)
    description_norm: Mapped[str | None] = mapped_column(Text)
    charge_type: Mapped[str | None] = mapped_column(String(40))
    qty: Mapped[Decimal | None] = mapped_column(DecimalText)
    unit_price: Mapped[Decimal | None] = mapped_column(DecimalText)
    amount: Mapped[Decimal | None] = mapped_column(Money)
    freight_ref: Mapped[str | None] = mapped_column(String(100))
    unit: Mapped[str | None] = mapped_column(String(20))
    po_id: Mapped[int | None] = mapped_column(ForeignKey("purchase_orders.id"))  # E48
    po_line_id: Mapped[int | None] = mapped_column(ForeignKey("po_lines.id"))  # D-34


class FreightRef(Base):
    __tablename__ = "freight_refs"
    __table_args__ = (Index(None, "ref_norm"), Index(None, "invoice_id"))

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id"))
    ref_type: Mapped[str] = mapped_column(String(20))
    ref_norm: Mapped[str] = mapped_column(String(100))


class Run(Base):
    __tablename__ = "runs"
    __table_args__ = (Index(None, "invoice_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id"))
    trigger: Mapped[str] = mapped_column(String(40))
    from_stage: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(String(32), default="running")
    started_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class RunStep(Base):
    __tablename__ = "run_steps"
    __table_args__ = (UniqueConstraint("run_id", "stage"), Index(None, "input_hash"))

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"))
    stage: Mapped[int]  # 0..13
    status: Mapped[str] = mapped_column(String(32))
    input_hash: Mapped[str | None] = mapped_column(String(64))  # idempotency (D-14)
    input_json: Mapped[dict | None] = mapped_column(JSON)
    output_json: Mapped[dict | None] = mapped_column(JSON)
    rule_ids: Mapped[list | None] = mapped_column(JSON)
    rule_versions: Mapped[dict | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(Text)
    duration_ms: Mapped[int | None]
    cost: Mapped[Decimal | None] = mapped_column(DecimalText)
    cost_currency: Mapped[str | None] = mapped_column(String(3))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class DuplicateMatch(Base):
    __tablename__ = "duplicate_matches"
    __table_args__ = (Index(None, "invoice_id"), Index(None, "matched_invoice_id"))

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id"))
    matched_invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id"))
    group_id: Mapped[int | None] = mapped_column(ForeignKey("duplicate_groups.id"))
    score: Mapped[int]
    hard_rule: Mapped[str | None] = mapped_column(String(10))  # D-01
    signals_json: Mapped[dict] = mapped_column(JSON)
    resolution: Mapped[str | None] = mapped_column(String(40))
    resolved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Vendor(Base):
    __tablename__ = "vendors"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    status: Mapped[VendorStatus] = mapped_column(_enum(VendorStatus), default=VendorStatus.ACTIVE)
    tax_exempt: Mapped[bool] = mapped_column(default=False)
    taxable: Mapped[bool] = mapped_column(default=False)  # D-26
    recurring_billing: Mapped[bool] = mapped_column(default=False)
    allow_po_inference: Mapped[bool] = mapped_column(default=False)
    bank_hash: Mapped[str | None] = mapped_column(String(64))
    bank_last4: Mapped[str | None] = mapped_column(String(4))
    remit_to: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(String(320))
    web_domain: Mapped[str | None] = mapped_column(String(253))  # D-78, learned
    ein: Mapped[str | None] = mapped_column(String(20))
    mc_number: Mapped[str | None] = mapped_column(String(20))  # C1
    usdot_number: Mapped[str | None] = mapped_column(String(20))  # C1
    approved_factors: Mapped[list | None] = mapped_column(JSON)  # C3, E42


class VendorAlias(Base):
    __tablename__ = "vendor_aliases"
    __table_args__ = (UniqueConstraint("vendor_id", "alias"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    vendor_id: Mapped[int] = mapped_column(ForeignKey("vendors.id"))
    alias: Mapped[str] = mapped_column(String(200))
    source: Mapped[str] = mapped_column(String(20))


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"
    __table_args__ = (Index(None, "po_no_norm"), Index(None, "vendor_id"))

    id: Mapped[int] = mapped_column(primary_key=True)
    po_no: Mapped[str] = mapped_column(String(50), unique=True)
    po_no_norm: Mapped[str] = mapped_column(String(50))
    vendor_id: Mapped[int] = mapped_column(ForeignKey("vendors.id"))
    approved_amount: Mapped[Decimal] = mapped_column(Money)
    amount_basis: Mapped[AmountBasis] = mapped_column(_enum(AmountBasis), default=AmountBasis.NET)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    valid_from: Mapped[date | None]
    valid_till: Mapped[date | None]
    status: Mapped[POStatus] = mapped_column(_enum(POStatus), default=POStatus.OPEN)
    tolerance_pct: Mapped[Decimal | None] = mapped_column(DecimalText)
    tolerance_cap: Mapped[Decimal | None] = mapped_column(Money)
    allowed_charge_types: Mapped[list | None] = mapped_column(JSON)
    requires_itemisation: Mapped[bool] = mapped_column(default=False)
    base_rate: Mapped[Decimal | None] = mapped_column(Money)
    terms: Mapped[dict | None] = mapped_column(JSON)  # rates, FSC %, detention, lanes (C4, C5)
    bill_to_entity: Mapped[str | None] = mapped_column(String(200))  # C9
    freight_refs: Mapped[list | None] = mapped_column(JSON)  # loads the PO was raised for
    single_shipment: Mapped[bool] = mapped_column(default=False, server_default=false())  # E52
    rate_tolerance_pct: Mapped[Decimal | None] = mapped_column(DecimalText)  # D-48
    rate_ceiling_only: Mapped[bool] = mapped_column(default=False, server_default=false())


class PurchaseOrderLine(Base):
    """An approved item and its limits (D-34). Consumption comes from approved invoice lines."""

    __tablename__ = "po_lines"
    __table_args__ = (UniqueConstraint("po_id", "line_no"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    po_id: Mapped[int] = mapped_column(ForeignKey("purchase_orders.id"))
    line_no: Mapped[int]
    charge_type: Mapped[str] = mapped_column(String(40))
    description: Mapped[str] = mapped_column(Text)
    unit: Mapped[str | None] = mapped_column(String(20))
    unit_rate: Mapped[Decimal | None] = mapped_column(DecimalText)
    max_qty: Mapped[Decimal | None] = mapped_column(DecimalText)
    max_amount: Mapped[Decimal | None] = mapped_column(Money)


class POLedgerEntry(Base):
    """Append-only. The only source of reserved, billed and available."""

    __tablename__ = "po_ledger"
    __table_args__ = (Index(None, "po_id"), Index(None, "invoice_id"))

    id: Mapped[int] = mapped_column(primary_key=True)
    po_id: Mapped[int] = mapped_column(ForeignKey("purchase_orders.id"))
    invoice_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.id"))
    group_id: Mapped[int | None] = mapped_column(ForeignKey("duplicate_groups.id"))  # D-06
    movement: Mapped[LedgerMovement] = mapped_column(_enum(LedgerMovement))
    amount: Mapped[Decimal] = mapped_column(Money)
    actor: Mapped[str] = mapped_column(String(80))
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Rule(Base):
    __tablename__ = "rules"
    __table_args__ = (UniqueConstraint("rule_id", "version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    rule_id: Mapped[str] = mapped_column(String(60))
    version: Mapped[int]
    params_json: Mapped[dict] = mapped_column(JSON)
    active_from: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    changed_by: Mapped[str] = mapped_column(String(80))
    reason: Mapped[str | None] = mapped_column(Text)


class AuditLog(Base):
    """Append-only record of every human action."""

    __tablename__ = "audit_log"
    __table_args__ = (Index(None, "object_type", "object_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    actor: Mapped[str] = mapped_column(String(80))
    action: Mapped[str] = mapped_column(String(60))
    object_type: Mapped[str] = mapped_column(String(40))
    object_id: Mapped[str] = mapped_column(String(60))
    before_json: Mapped[dict | None] = mapped_column(JSON)
    after_json: Mapped[dict | None] = mapped_column(JSON)
    reason_code: Mapped[str] = mapped_column(String(60))
    note: Mapped[str | None] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class DuplicateGroup(Base):
    __tablename__ = "duplicate_groups"

    id: Mapped[int] = mapped_column(primary_key=True)
    status: Mapped[GroupStatus] = mapped_column(_enum(GroupStatus), default=GroupStatus.OPEN)
    members: Mapped[list] = mapped_column(JSON)
    max_score: Mapped[int]
    held_reservation: Mapped[Decimal | None] = mapped_column(Money)
    suggestion: Mapped[dict | None] = mapped_column(JSON)
    resolution: Mapped[str | None] = mapped_column(String(40))
    kept_invoice_ids: Mapped[list | None] = mapped_column(JSON)
    resolved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    second_approver: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    reason_code: Mapped[str | None] = mapped_column(String(60))
    rule_versions: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (Index(None, "status", "run_after"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(40))
    invoice_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.id"))
    payload: Mapped[dict | None] = mapped_column(JSON)
    status: Mapped[JobStatus] = mapped_column(_enum(JobStatus), default=JobStatus.PENDING)
    attempts: Mapped[int] = mapped_column(default=0)
    run_after: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    locked_by: Mapped[str | None] = mapped_column(String(80))
    locked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    role: Mapped[UserRole] = mapped_column(_enum(UserRole))
    permissions: Mapped[list] = mapped_column(JSON, default=list)
    approval_limit: Mapped[Decimal | None] = mapped_column(Money)  # null = unlimited
