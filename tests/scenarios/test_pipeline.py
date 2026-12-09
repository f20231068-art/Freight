"""End to end: real PDFs through the real pipeline, ledger and API. No network."""

from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import po_pdf
from app.api import views
from app.api.main import create_app
from app.db import read_session, write_session
from app.demo.invoice_pdf import render, scanned
from app.demo.sample_reader import SampleReader
from app.demo.seed import seed, sheets
from app.extraction.schema import Extraction, Value
from app.models import Invoice, PurchaseOrder, User
from app.pipeline import actions
from app.settings import Settings

TODAY = date(2026, 12, 7)


@pytest.fixture
def world(tmp_path):
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{(tmp_path / 'app.db').as_posix()}",
        storage_dir=tmp_path / "storage",
        call_cache_dir=tmp_path / "cache",
    )
    seed(settings, TODAY, tmp_path / "uploads")
    app = create_app(settings, start_worker=False)
    worker = app.state.worker
    worker.pipeline.today = lambda: TODAY
    worker.pipeline.document_ai = SampleReader(TODAY)
    yield World(app, worker, settings)
    app.state.engine.dispose()


class World:
    def __init__(self, app, worker, settings):
        self.app, self.worker, self.settings = app, worker, settings
        self.client = TestClient(app)
        self.engine = app.state.engine

    def state(self, user="Priya"):
        return self.client.get("/api/state", headers={"X-User": user}).json()

    def invoice(self, number):
        return next(i for i in self.state()["invoices"] if i["number"] == number)

    def po(self, number):
        return next(p for p in self.state()["pos"] if p["po"] == number)

    def upload(self, content: bytes, name="x.pdf"):
        response = self.client.post(
            "/api/uploads",
            files=[("files", (name, content, "application/pdf"))],
            headers={"X-User": "Priya"},
        )
        assert response.status_code == 200, response.text
        self.worker.drain()
        wanted = response.json()["ids"][0]
        return next(i for i in self.state()["invoices"] if i["id"] == wanted)

    def post(self, path, user="Priya", expect=200, **body):
        response = self.client.post(path, json=body, headers={"X-User": user})
        assert response.status_code == expect, response.text
        self.worker.drain()
        return response.json()

    def sheet(self, key):
        return sheets(TODAY)[1][key]


def test_seed_reaches_the_expected_decisions(world):
    got = {i["number"] or i["file"]: i["status"] for i in world.state()["invoices"]}
    assert got == {
        "LSD-2198": "approved",
        "INV-1032": "approved",
        "LSD-2207": "approved",
        "INV-1041": "exception",
        "GL-0093": "exception",
        "BR-no-number.pdf": "rejected",
        "INV-1055": "held",
        "Invoice 1055 (2)": "held",
        "LSD-2214.pdf": "ready",
    }
    po = world.po("PO-5602")
    assert (po["paid"], po["unpaid"], po["available"]) == ("1450.00", "1450.00", "5800.00")
    # One reservation, the size of the larger copy.
    assert world.po("PO-5801")["reserved"] == "10320.00"


def test_choosing_the_newer_copy_approves_it_once(world):
    group = world.state()["groups"][0]
    assert group["score"] == 93
    world.post(f"/api/groups/{group['id']}/resolve", action="keep_newer", reason="Revised")
    assert world.invoice("INV-1055")["status"] == "superseded"
    assert world.invoice("Invoice 1055 (2)")["status"] == "approved"
    po = world.po("PO-5801")
    assert (po["unpaid"], po["reserved"], po["available"]) == ("10320.00", "0.00", "180.00")


def test_resend_of_a_paid_invoice_needs_a_second_person(world):
    copy = world.upload(render(world.sheet("2-resend-of-paid-INV-1032")))
    assert copy["status"] == "held"
    group = next(g for g in world.state()["groups"] if g["id"] == copy["group"])
    assert group["members"][0]["locked"]
    url = f"/api/groups/{group['id']}"
    world.post(f"{url}/resolve", action="keep_older", reason="Identical resend")
    assert world.invoice("INV 1032")["status"] == "held"
    world.post(f"{url}/second", expect=409, accept=True)  # same person
    world.post(f"{url}/second", user="Asha", accept=True)
    assert world.invoice("INV 1032")["status"] == "duplicate"
    assert world.po("PO-5460")["paid"] == "9590.00"


def test_the_same_file_twice_is_held(world):
    content = render(world.sheet("1-clean-LSD-2231"))
    assert world.upload(content)["status"] == "approved"
    again = world.upload(content, "again.pdf")
    assert again["status"] == "held"
    group = next(g for g in world.state()["groups"] if g["id"] == again["group"])
    assert group["rules"] == ["DUP-01"]


@pytest.mark.parametrize("document_ai", [None, "broken", "empty"])
def test_a_file_sarvam_cannot_read_fails_visibly(world, document_ai):
    class Broken:
        def extract(self, _path):
            raise TimeoutError("no answer")

    class Empty:
        def extract(self, _path):
            return Extraction()

    world.worker.pipeline.document_ai = {None: None, "broken": Broken(), "empty": Empty()}[
        document_ai
    ]
    # A digital PDF with readable text: there is still no other way to read it.
    got = world.upload(render(world.sheet("1-clean-LSD-2231")))
    assert got["status"] == "failed"
    assert "Sarvam" in got["why"]
    assert got["vendor"] != "Lone Star Drayage"


class FakeSarvam:
    def extract(self, _path):
        def value(text):
            return Value(text, 0.69, "sarvam")  # just under the review limit

        return Extraction(
            fields={
                "vendor_name": value("Cascade Freight"),
                "invoice_number": value("CF-7781"),
                "invoice_date": value("12/05/2026"),
                "total_amount": Value("1875.00", 0.96, "sarvam"),
                "currency": Value("USD", 0.99, "sarvam"),
                "po_number": value("PO-5900"),
            },
            lines=[
                {
                    "description": "Linehaul Seattle to Boise",
                    "quantity": "1",
                    "unit": "load",
                    "unit_price": "1875.00",
                    "amount": "1875.00",
                }
            ],
            line_confidence=0.95,
            extractor="sarvam",
        )


def test_unsure_scan_waits_for_a_person_then_approves(world):
    world.worker.pipeline.document_ai = FakeSarvam()
    got = world.upload(scanned(render(world.sheet("3-scanned-CF-7781"))))
    assert got["status"] == "review"
    assert {r["id"] for r in got["rules"]} == {"LOW_CONF_INVOICE_NO", "LOW_CONF_INVOICE_DATE"}
    world.post(
        f"/api/invoices/{got['id']}/confirm",
        reason="Checked against the page",
        values={"invoice_number": "CF-7781", "invoice_date": "12/05/2026"},
    )
    done = world.invoice("CF-7781")
    assert (done["status"], done["po"]) == ("approved", "PO-5900")


@pytest.mark.parametrize(
    ("key", "status", "rule"),
    [
        ("4-wrong-rate-GL-0101", "exception", "RATE_MISMATCH"),
        ("5-unknown-vendor-SH-14", "exception", "VENDOR_UNKNOWN"),
        ("6-quote-not-an-invoice", "rejected", "DOC_NOT_INVOICE"),
        ("7-does-not-add-up-BR-310", "exception", "MATH_TOTAL"),
    ],
)
def test_practice_files(world, key, status, rule):
    got = world.upload(render(world.sheet(key)))
    assert got["status"] == status, got
    assert rule in {r["id"] for r in got["rules"]}


def test_not_a_pdf_is_rejected_with_a_note(world):
    got = world.upload(b"hello", "notes.pdf")
    assert got["status"] == "rejected"
    assert "not a PDF" in got["vendorNote"]


def test_approve_pay_and_no_reversal_after_payment(world):
    got = world.upload(render(world.sheet("4-wrong-rate-GL-0101")))
    url = f"/api/invoices/{got['id']}"
    world.post(f"{url}/approve", expect=409, reason="")
    world.post(f"{url}/approve", reason="Rate agreed by phone")
    assert world.po("PO-5710")["unpaid"] == "2650.00"
    world.post(f"{url}/paid", user="Asha", password="zampcasestudy")
    assert world.po("PO-5710")["paid"] == "2650.00"
    world.post(f"{url}/reverse", expect=409, reason="Too late")


def test_raising_the_po_clears_an_over_run(world):
    form = world.po("PO-5521")
    body = {
        "vendor": form["vendor"],
        "approved": "12000.00",
        "validFrom": form["validFrom"],
        "validTill": form["validTill"],
        "lines": form["lines"],
        "extras": form["extras"],
        "refs": form["refs"],
        "reason": "Buyer raised the value",
    }
    response = world.client.put("/api/pos/PO-5521", json=body, headers={"X-User": "Priya"})
    assert response.status_code == 200, response.text
    waiting = world.invoice("INV-1041")
    world.post(f"/api/invoices/{waiting['id']}/recheck")
    done = world.invoice("INV-1041")
    assert done["status"] == "approved", done
    assert world.po("PO-5521")["available"] == "2130.00"
    assert world.po("PO-5521")["history"][0]["reason"] == "Buyer raised the value"
    # Money already billed cannot be taken off the PO.
    body["approved"] = "100.00"
    response = world.client.put("/api/pos/PO-5521", json=body, headers={"X-User": "Priya"})
    assert response.status_code == 409


def test_picking_between_two_pos(world):
    waiting = world.invoice("GL-0093")
    assert set(waiting["candidates"]) == {"PO-5710", "PO-5744"}
    world.post(f"/api/invoices/{waiting['id']}/choose-po", po="PO-5744", reason="Booked on it")
    done = world.invoice("GL-0093")
    assert (done["status"], done["po"], done["poMethod"]) == ("approved", "PO-5744", "confirmed")


def test_new_po_and_its_pdf(world):
    response = world.client.post(
        "/api/pos",
        json={
            "po": "PO-6000",
            "vendor": "Summit Haulers",
            "approved": "4000",
            "lines": [{"description": "Linehaul Reno to Fresno", "unit": "load", "rate": "1320"}],
        },
        headers={"X-User": "Priya"},
    )
    assert response.status_code == 200, response.text
    got = world.upload(render(world.sheet("5-unknown-vendor-SH-14")))
    # Known vendor now; the PO is inferred, so a person confirms it the first time.
    assert [r["id"] for r in got["rules"]] == ["PO_CONFIRM_INFERRED"]
    world.post(f"/api/invoices/{got['id']}/approve", reason="Booked on this load")
    pdf = world.client.get("/api/pos/PO-6000/pdf")
    assert pdf.content.startswith(b"%PDF-")
    with read_session(world.engine) as session:
        row = session.scalars(select(PurchaseOrder).where(PurchaseOrder.po_no == "PO-6000")).one()
        rules = po_pdf.rules_of(views.po_view(session, row, TODAY))
    assert any("Summit Haulers" in r for r in rules)


def test_money_is_never_billed_twice_on_a_recheck(world):
    with write_session(world.engine) as session:
        invoice = session.scalars(select(Invoice).where(Invoice.invoice_no == "LSD-2207")).one()
        world.worker.enqueue(session, invoice.id, trigger="recheck")
    world.worker.drain()
    po = world.po("PO-5602")
    assert Decimal(po["billed"]) == Decimal("2900.00")


def test_the_original_page_can_be_seen(world):
    one = world.invoice("INV-1041")["id"]
    assert world.client.get(f"/api/invoices/{one}/file").content.startswith(b"%PDF-")
    assert world.client.get(f"/api/invoices/{one}/pages/1").content[1:4] == b"PNG"


def test_changes_need_a_user(world):
    assert world.client.post("/api/pos", json={}).status_code == 401
    with write_session(world.engine) as session:
        me = session.scalars(select(User).where(User.name == "Priya")).one()
        with pytest.raises(actions.Refused):
            actions.save_po(session, {"po": "PO-1", "approved": "-5"}, me)


@pytest.mark.parametrize(
    ("form", "words"),
    [
        ({"po": "PO5602"}, "would read the same"),  # PO-5602 exists
        ({"po": "PO-7001", "tolerancePct": "150"}, "more than 100"),
        ({"po": "PO-7002", "rateThreshold": "101"}, "more than 100"),
    ],
)
def test_po_form_refuses_look_alikes_and_impossible_percentages(world, form, words):
    with write_session(world.engine) as session:
        me = session.scalars(select(User).where(User.name == "Priya")).one()
        with pytest.raises(actions.Refused, match=words):
            actions.save_po(session, {"vendor": "Lone Star Drayage", "approved": "100", **form}, me)


def test_only_the_lead_marks_as_paid_and_only_with_the_password(world):
    one = world.invoice("LSD-2207")["id"]
    url = f"/api/invoices/{one}/paid"
    right = {"password": "zampcasestudy"}
    for who, body in (("Priya", right), ("Sam", right), ("Asha", {}), ("Asha", {"password": "no"})):
        response = world.client.post(url, json=body, headers={"X-User": who})
        assert response.status_code == 403, (who, body)
    assert world.invoice("LSD-2207")["paidAt"] is None
    response = world.client.post(url, json=right, headers={"X-User": "Asha"})
    assert response.status_code == 200
    assert world.invoice("LSD-2207")["paidAt"]


def test_the_log_tells_what_happened_at_each_step(world):
    one = world.invoice("INV-1041")["id"]
    log = world.client.get(f"/api/invoices/{one}/logs").json()
    assert [s["name"] for s in log["steps"]][:2] == ["Intake", "File checks"]
    steps = {s["name"]: s for s in log["steps"]}
    assert ["How it arrived", "Uploaded"] in steps["Intake"]["facts"]
    read = steps["Reading"]["tables"][0]["rows"]
    assert any(row[0] == "Invoice number" and row[1] == "INV-1041" for row in read)
    assert steps["Tolerance and balance"]["rules"]  # the over-run is on the step that found it
    assert steps["Approval"]["rules"]
    assert any(e["what"] == "Uploaded" for e in log["events"])
    assert "bank" not in str(log["steps"][4]).lower()
