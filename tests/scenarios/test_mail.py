"""Email intake against a stand-in mailbox shaped like Gmail's responses. No network."""

import base64
import time
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.demo.invoice_pdf import render, scanned
from app.demo.sample_reader import SampleReader
from app.demo.seed import seed, sheets
from app.extraction.schema import Extraction, Value
from app.gmail import connect, mailbox
from app.gmail.intake import MailIntake, not_an_invoice
from app.settings import Settings

TODAY = date(2026, 12, 7)


class FakeMailbox:
    def __init__(self):
        self.messages: dict[str, dict] = {}
        self.files: dict[str, bytes] = {}
        self.broken: set[str] = set()
        self.expired = False

    def send(self, key, sender, files, at=None):
        parts = [{"mimeType": "text/plain", "filename": "", "body": {"size": 5, "data": "aGVsbG8"}}]
        for number, (name, content) in enumerate(files):
            ref = f"{key}-{number}"
            self.files[ref] = content
            parts.append({"filename": name, "body": {"attachmentId": ref, "size": len(content)}})
        self.messages[key] = {
            "id": key,
            "threadId": f"t-{key}",
            "internalDate": str(int((at or time.time()) * 1000)),
            "payload": {
                "headers": [
                    {"name": "From", "value": f"Billing <{sender}>"},
                    {"name": "Subject", "value": "Invoice attached"},
                ],
                "parts": [{"mimeType": "multipart/mixed", "filename": "", "parts": parts}],
            },
        }

    def message_ids(self, since):
        if self.expired:
            raise mailbox.SignInNeeded("expired")
        return list(self.messages)

    def message(self, message_id):
        if message_id in self.broken:
            raise ConnectionError("dropped")
        return self.messages[message_id]

    def attachment(self, message_id, body):
        return self.files[body["attachmentId"]]


@pytest.fixture
def world(tmp_path):
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{(tmp_path / 'app.db').as_posix()}",
        storage_dir=tmp_path / "files",
        call_cache_dir=tmp_path / "cache",
        gmail_dir=tmp_path / "gmail",
        external_calls="live",
    )
    seed(settings, TODAY, tmp_path / "samples")
    mailbox.token_file(settings.gmail_dir).parent.mkdir(parents=True)
    mailbox.token_file(settings.gmail_dir).write_text("{}", encoding="utf-8")
    mailbox.write_state(settings.gmail_dir, "ap@example.com", int(time.time()) - 60)
    app = create_app(settings, start_worker=False)
    app.state.worker.pipeline.today = lambda: TODAY
    app.state.worker.pipeline.document_ai = SampleReader(TODAY)
    box = FakeMailbox()
    intake = MailIntake(app.state.engine, settings, app.state.worker, connect=lambda _: box)
    return box, intake, app, TestClient(app)


def clean_pdf():
    return render(sheets(TODAY)[1]["1-clean-LSD-2231"])


def emailed(client):
    return [i for i in client.get("/api/state").json()["invoices"] if i["channel"] == "email"]


def test_an_emailed_pdf_is_processed_like_an_upload(world):
    box, intake, app, client = world
    box.send("m1", "billing@lonestar.example", [("LSD-2231.pdf", clean_pdf())])
    assert intake.check() == 1
    app.state.worker.drain()
    (invoice,) = emailed(client)
    assert invoice["status"] == "approved"
    assert invoice["uploadedBy"] == "billing@lonestar.example"
    assert intake.status()["state"] == "on"


def test_each_message_is_imported_once(world):
    box, intake, _app, client = world
    box.send("m1", "a@example.com", [("one.pdf", clean_pdf())])
    assert intake.check() == 1
    assert intake.check() == 0
    assert len(emailed(client)) == 1


def test_only_the_invoice_is_taken_from_a_mail(world):
    box, intake, app, client = world
    quote = render(sheets(TODAY)[1]["6-quote-not-an-invoice"])
    box.send(
        "m1",
        "anyone@anywhere.example",
        [("quote.pdf", quote), ("rates.xlsx", b"PK.."), ("invoice.pdf", clean_pdf())],
    )
    assert intake.check() == 1
    (invoice,) = emailed(client)
    assert invoice["file"] == "invoice.pdf"
    assert intake.status()["leftOut"] == ["quote.pdf (a quote)", "rates.xlsx (not a PDF)"]


def test_a_mail_with_no_invoice_is_handled_once_and_leaves_nothing(world):
    box, intake, app, client = world
    box.send("m1", "a@example.com", [("rates.xlsx", b"PK..")])
    assert intake.check() == 0
    intake.left_out = []
    assert intake.check() == 0
    assert intake.status()["leftOut"] == []
    assert emailed(client) == []


class Says:
    """Document AI that answers with one type and, perhaps, an amount."""

    def __init__(self, kind, total=None):
        self.fields = {"document_type": Value(kind, 0.9), "total_amount": Value(total, 0.9)}

    def extract(self, _path):
        return Extraction(fields=self.fields)


@pytest.mark.parametrize(
    ("kind", "total", "left_out"),
    [
        ("invoice", "10.00", None),
        ("invoice", None, None),
        ("other", "10.00", None),
        ("other", None, "not an invoice"),
        ("statement", "10.00", "a statement"),
        ("Credit Note", "10.00", "a credit note"),
    ],
)
def test_sarvams_answer_decides_what_is_imported(kind, total, left_out):
    assert not_an_invoice("a.pdf", clean_pdf(), Says(kind, total)) == left_out


def test_a_file_that_cannot_be_judged_is_still_taken():
    reader = SampleReader(TODAY)
    unknown = scanned(clean_pdf())[:-1]
    assert not_an_invoice("scan.pdf", unknown, reader) is None
    assert not_an_invoice("broken.pdf", b"%PDF-1.4 nonsense", Says("other")) is None
    assert not_an_invoice("a.pdf", clean_pdf(), None) is None


def test_only_documents_are_taken_and_old_mail_is_left(world):
    box, intake, _app, client = world
    box.send("logo", "a@example.com", [("signature.png", b"\x89PNG....")])
    box.send("old", "a@example.com", [("old.pdf", clean_pdf())], at=time.time() - 86_400)
    assert intake.check() == 0
    assert emailed(client) == []


def test_two_attachments_make_two_invoices(world):
    box, intake, _app, client = world
    uploads = sheets(TODAY)[1]
    other = render(uploads["4-wrong-rate-GL-0101"])
    box.send("m1", "a@example.com", [("a.pdf", clean_pdf()), ("b.pdf", other)])
    assert intake.check() == 2
    assert len(emailed(client)) == 2


def test_a_failed_message_is_reported_and_tried_again(world):
    box, intake, _app, client = world
    box.send("bad", "a@example.com", [("a.pdf", clean_pdf())])
    box.broken.add("bad")
    assert intake.check() == 0
    assert intake.status()["state"] == "error"
    box.broken.clear()
    assert intake.check() == 1
    assert intake.status()["error"] is None


def test_an_expired_sign_in_is_visible(world):
    box, intake, _app, _client = world
    box.expired = True
    assert intake.check() == 0
    assert "tasks.py gmail" in intake.status()["error"]


def test_replay_mode_never_touches_the_inbox(world):
    box, intake, _app, _client = world
    intake.settings = intake.settings.model_copy(update={"external_calls": "replay"})
    box.send("m1", "a@example.com", [("a.pdf", clean_pdf())])
    assert intake.check() == 0
    assert intake.status()["state"] == "off"


def test_the_attachment_data_is_url_safe_base64():
    raw = bytes(range(256))
    data = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    box = mailbox.Mailbox(credentials=None)
    assert box.attachment("m", {"data": data}) == raw


@pytest.mark.parametrize("kind", ["installed", "web"])
def test_both_kinds_of_client_file_are_accepted(tmp_path, kind):
    secret = tmp_path / "client.json"
    secret.write_text(f'{{"{kind}": {{}}}}', encoding="utf-8")
    assert connect.client_kind(secret) == kind


def test_the_inbox_is_read_hourly_unless_changed(world):
    _box, intake, app, client = world
    assert intake.status()["everyMinutes"] == 60
    assert intake.seconds_until_due() == 0  # once at start-up
    intake.check()
    assert 3590 < intake.seconds_until_due() <= 3600
    assert intake.status()["nextAt"]

    response = client.put(
        "/api/mail/schedule", json={"everyMinutes": 15}, headers={"X-User": "Priya"}
    )
    assert response.json()["mail"]["everyMinutes"] == 15
    # Another instance, as after a restart, reads the same choice.
    assert app.state.mail.every_minutes == 15
    assert 890 < intake.seconds_until_due() <= 900


def test_only_listed_intervals_are_accepted(world):
    _box, intake, _app, client = world
    for body in ({"everyMinutes": 1}, {"everyMinutes": "60"}, {}):
        response = client.put("/api/mail/schedule", json=body, headers={"X-User": "Priya"})
        assert response.status_code == 409
    assert client.put("/api/mail/schedule", json={"everyMinutes": 30}).status_code == 401
    assert intake.every_minutes == 60
