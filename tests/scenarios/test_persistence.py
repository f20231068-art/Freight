"""Data survives a restart with a wiped disk, and writers take turns (D-87)."""

import shutil
import threading
import time

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from test_pipeline import world  # noqa: F401

from app import ledger
from app.api.main import create_app
from app.db import read_session, write_session
from app.demo.seed import main as seed_main
from app.enums import LedgerMovement
from app.models import FileContent, Invoice, POLedgerEntry, PurchaseOrder


def test_a_restart_with_an_empty_disk_keeps_invoices_and_originals(world):  # noqa: F811
    before = world.state()["invoices"]
    first = world.invoice("LSD-2198")["id"]
    original = world.client.get(f"/api/invoices/{first}/file").content
    assert original.startswith(b"%PDF-")

    shutil.rmtree(world.settings.storage_dir)
    again = create_app(world.settings, start_worker=False)
    client = TestClient(again)
    after = client.get("/api/state", headers={"X-User": "Priya"}).json()["invoices"]
    assert [i["id"] for i in after] == [i["id"] for i in before]
    assert client.get(f"/api/invoices/{first}/file").content == original
    assert client.get(f"/api/invoices/{first}/pages/1").status_code == 200

    # An invoice never processed can still be read after the restart.
    waiting = next(i for i in after if i["status"] == "ready")["id"]
    shutil.rmtree(world.settings.storage_dir)
    again.state.worker.pipeline.document_ai = world.worker.pipeline.document_ai
    again.state.worker.pipeline.today = world.worker.pipeline.today
    sent = client.post(
        "/api/invoices/process", json={"ids": [waiting]}, headers={"X-User": "Priya"}
    )
    assert sent.status_code == 200, sent.text
    again.state.worker.drain()
    with read_session(again.state.engine) as session:
        assert session.get(Invoice, int(waiting)).status == "approved"
        assert session.scalar(select(func.count()).select_from(FileContent)) >= len(before) - 1
    again.state.engine.dispose()


def test_two_approvals_at_once_bill_the_po_once(world):  # noqa: F811
    held = world.invoice("INV-1041")["id"]
    start = threading.Barrier(2, timeout=10)
    answers = []

    def approve():
        client = TestClient(world.app)
        start.wait()
        response = client.post(
            f"/api/invoices/{held}/approve",
            json={"reason": "Checked", "note": ""},
            headers={"X-User": "Asha"},
        )
        answers.append(response.status_code)

    threads = [threading.Thread(target=approve) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert sorted(answers) == [200, 409]
    with read_session(world.engine) as session:
        billed = session.scalars(
            select(POLedgerEntry).where(
                POLedgerEntry.invoice_id == int(held),
                POLedgerEntry.movement == LedgerMovement.BILL,
            )
        ).all()
    assert len(billed) == 1


def test_a_second_writer_waits_and_sees_what_the_first_did(world):  # noqa: F811
    """Each takes money only if enough is left. Without the lock both would see it all."""
    with read_session(world.engine) as session:
        po = session.scalars(select(PurchaseOrder).where(PurchaseOrder.po_no == "PO-5900")).one()
        left = ledger.balances(session, po)["left"]
    start = threading.Barrier(2, timeout=10)
    took = []

    def take():
        start.wait()
        with write_session(world.engine) as session:
            row = session.get(PurchaseOrder, po.id)
            if ledger.balances(session, row)["left"] >= left:
                time.sleep(0.3)
                session.add(
                    POLedgerEntry(
                        po_id=po.id, movement=LedgerMovement.RESERVE, amount=left, actor="test"
                    )
                )
                took.append(1)

    threads = [threading.Thread(target=take) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert took == [1]


def test_reset_never_wipes_a_hosted_database(monkeypatch, capsys):
    monkeypatch.setenv("DATABASE_URL", "postgresql://someone:secretpass@example.invalid/db")
    from app.settings import get_settings

    get_settings.cache_clear()
    try:
        assert seed_main(["--reset"]) == 1
        assert "secretpass" not in capsys.readouterr().out
    finally:
        get_settings.cache_clear()
