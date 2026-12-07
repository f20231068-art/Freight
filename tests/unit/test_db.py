import threading
import time
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError, StatementError

from app.db import read_session, write_session
from app.enums import LedgerMovement, UserRole
from app.models import AuditLog, POLedgerEntry, PurchaseOrder, User, Vendor


def add_po(engine, approved="10000.00") -> int:
    with write_session(engine) as session:
        vendor = Vendor(name="Acme Trucking")
        session.add(vendor)
        session.flush()
        po = PurchaseOrder(
            po_no="PO-5521",
            po_no_norm="5521",
            vendor_id=vendor.id,
            approved_amount=Decimal(approved),
        )
        session.add(po)
        session.flush()
        return po.id


def reserve(po_id, amount) -> POLedgerEntry:
    return POLedgerEntry(
        po_id=po_id, movement=LedgerMovement.RESERVE, amount=Decimal(amount), actor="test"
    )


def test_money_round_trips_exactly_and_sums_in_sql(engine):
    po_id = add_po(engine)
    with write_session(engine) as session:
        session.add_all([reserve(po_id, "0.10"), reserve(po_id, "0.20")])
    with read_session(engine) as session:
        total = session.scalar(select(func.sum(POLedgerEntry.amount)))
        stored = session.execute(text("SELECT amount FROM po_ledger ORDER BY id")).scalars().all()
    assert total == Decimal("0.30")
    assert stored == [10, 20]


@pytest.mark.parametrize("bad", [10.5, Decimal("1.005"), Decimal("NaN")])
def test_money_rejects_floats_extra_places_and_non_numbers(engine, bad):
    po_id = add_po(engine)
    with pytest.raises(StatementError), write_session(engine) as session:
        session.add(
            POLedgerEntry(po_id=po_id, movement=LedgerMovement.RESERVE, amount=bad, actor="t")
        )


def test_times_are_stored_as_utc_and_naive_times_are_rejected(engine):
    po_id = add_po(engine)
    ist = timezone(timedelta(hours=5, minutes=30))
    entry = reserve(po_id, "1.00")
    entry.at = datetime(2026, 12, 7, 14, 30, tzinfo=ist)
    with write_session(engine) as session:
        session.add(entry)
    with read_session(engine) as session:
        assert session.get(POLedgerEntry, entry.id).at == datetime(2026, 12, 7, 9, 0, tzinfo=UTC)

    naive = reserve(po_id, "1.00")
    naive.at = datetime(2026, 12, 7, 9, 0)
    with pytest.raises(StatementError), write_session(engine) as session:
        session.add(naive)


def test_error_rolls_the_whole_transaction_back(engine):
    po_id = add_po(engine)
    with pytest.raises(RuntimeError), write_session(engine) as session:
        session.add(reserve(po_id, "5.00"))
        session.flush()
        raise RuntimeError("boom")
    with read_session(engine) as session:
        assert session.scalar(select(func.count(POLedgerEntry.id))) == 0


def test_foreign_keys_are_enforced(engine):
    with pytest.raises(IntegrityError), write_session(engine) as session:
        session.add(reserve(999, "1.00"))


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE po_ledger SET amount = 0",
        "DELETE FROM po_ledger",
        "UPDATE audit_log SET actor = 'x'",
        "DELETE FROM audit_log",
    ],
)
def test_ledger_and_audit_log_are_append_only(engine, statement):
    po_id = add_po(engine)
    with write_session(engine) as session:
        session.add(reserve(po_id, "1.00"))
        session.add(
            AuditLog(
                actor="a", action="x", object_type="po", object_id="1", reason_code="test"
            )
        )
    with pytest.raises(IntegrityError, match="append-only"), write_session(engine) as session:
        session.execute(text(statement))


def test_unknown_enum_value_is_rejected(engine):
    with pytest.raises((StatementError, LookupError)), write_session(engine) as session:
        session.add(User(name="x", role="superuser"))
    with write_session(engine) as session:
        session.add(User(name="y", role=UserRole.ANALYST))


def test_write_sessions_serialise_check_then_insert(engine):
    """Eight workers each try to take 6,000 from a 10,000 balance. Exactly one may."""
    po_id = add_po(engine)
    workers = 8
    start = threading.Barrier(workers)
    won, errors = [], []

    def attempt():
        try:
            start.wait()
            with write_session(engine) as session:
                used = session.scalar(select(func.sum(POLedgerEntry.amount))) or Decimal("0")
                # Hold the gap between check and insert open, so unlocked workers would overlap.
                time.sleep(0.05)
                if used + Decimal("6000.00") <= Decimal("10000.00"):
                    session.add(reserve(po_id, "6000.00"))
                    won.append(1)
        except Exception as error:  # surfaced below; a thread would otherwise swallow it
            errors.append(error)

    threads = [threading.Thread(target=attempt) for _ in range(workers)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    assert len(won) == 1
    with read_session(engine) as session:
        assert session.scalar(select(func.sum(POLedgerEntry.amount))) == Decimal("6000.00")
