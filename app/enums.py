from enum import StrEnum


class InvoiceStatus(StrEnum):
    """LOGIC doc section 3, plus STAGE_ERROR (DECISIONS.md D-22)."""

    RECEIVED = "received"
    QUEUED = "queued"
    EXTRACTING = "extracting"
    EXTRACTION_FAILED = "extraction_failed"
    DATA_REVIEW = "data_review"
    VALIDATING = "validating"
    EXCEPTION = "exception"
    DUPLICATE_REVIEW = "duplicate_review"
    APPROVAL_GATE = "approval_gate"
    APPROVED = "approved"
    REJECTED = "rejected"
    DUPLICATE = "duplicate"
    SUPERSEDED = "superseded"
    ON_HOLD = "on_hold"
    STAGE_ERROR = "stage_error"
    DELETED = "deleted"  # in the recycle bin (D-93)


class Channel(StrEnum):
    EMAIL = "email"
    UPLOAD = "upload"


class LedgerMovement(StrEnum):
    RESERVE = "reserve"
    RELEASE = "release"
    BILL = "bill"
    REVERSE = "reverse"


class AmountBasis(StrEnum):
    NET = "net"
    GROSS = "gross"


class POStatus(StrEnum):
    OPEN = "open"
    PARTIALLY_BILLED = "partially_billed"
    FULLY_BILLED = "fully_billed"
    CLOSED = "closed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


class VendorStatus(StrEnum):
    ACTIVE = "active"
    BLOCKED = "blocked"
    INACTIVE = "inactive"


class GroupStatus(StrEnum):
    OPEN = "open"
    RESOLVED = "resolved"
    REVERSED = "reversed"


class JobStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class UserRole(StrEnum):
    ANALYST = "analyst"
    LEAD = "lead"
    ADMIN = "admin"
