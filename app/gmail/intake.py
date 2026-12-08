"""Turn new mail into invoices: one per invoice attachment, processed like an upload.

Any sender is accepted. Attachments that are clearly something else are left out, noted in the
audit log and shown on the Inbox. A message is recorded under Gmail's message ID in the same
transaction as its invoices, so it is handled exactly once. The body is never read.
"""

import json
import logging
import tempfile
import threading
import time
from datetime import UTC, datetime, timedelta
from email.utils import parseaddr
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import select

from app.db import read_session, write_session
from app.enums import Channel
from app.extraction import reader
from app.gmail import mailbox
from app.llm import checks
from app.models import Message
from app.pipeline import actions
from app.settings import Settings

log = logging.getLogger(__name__)

# How often the inbox is read, in minutes. Chosen on the Settings screen.
CHOICES = (5, 15, 30, 60, 120, 240, 720, 1440)
DEFAULT_EVERY = 60
IDLE = 30.0  # seconds between looks for a new sign-in while not connected
# Worth naming when left out. Images are not: they are mostly signature logos.
DOCUMENTS = (".pdf", ".doc", ".docx", ".xls", ".xlsx", ".zip")
NOT_BILLS = {
    "quote": "a quote",
    "quotation": "a quote",
    "estimate": "a quote",
    "statement": "a statement",
    "credit_note": "a credit note",
    "credit_memo": "a credit note",
    "reminder": "a payment reminder",
    "rate_confirmation": "a rate confirmation",
    "purchase_order": "a purchase order",
    "bill_of_lading": "a bill of lading",
    "proof_of_delivery": "a proof of delivery",
    "delivery_receipt": "a delivery receipt",
    "packing_list": "a packing list",
}
MAX_SIZE = 20 * 1024 * 1024
MAX_FILES = 20
ACTOR = SimpleNamespace(name="Gmail", id=None)


def attachments(part: dict) -> list[dict]:
    """Every named document anywhere in the message's tree of parts."""
    found = [part] if str(part.get("filename", "")).lower().endswith(DOCUMENTS) else []
    for child in part.get("parts", []):
        found += attachments(child)
    return found


def not_an_invoice(name: str, content: bytes, document_ai, judge=None) -> str | None:
    """What the attachment is instead, or None to import it.

    Sarvam says what the document is; the same reading is reused when it is processed. Only a
    clear answer leaves a file out. If it cannot be read, it is imported so the failure shows.
    """
    if not name.lower().endswith(".pdf"):
        return "not a PDF"
    if document_ai is None:
        return None
    try:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "attachment.pdf"
            path.write_bytes(content)
            reader.inspect(path)  # locked, damaged or too long: nothing to send
            found = document_ai.extract(path)
            kind = (found.get("document_type").text or "").strip().lower().replace(" ", "_")
            if kind in NOT_BILLS:
                other = NOT_BILLS[kind]
            # Anything else with an amount due may well be a bill.
            elif kind not in ("", "invoice") and not found.get("total_amount").text:
                other = "not an invoice"
            else:
                return None
            if hasattr(judge, "choose") and hasattr(document_ai, "text"):
                choice, sure = checks.kind_of(judge, document_ai.text(path))
                if choice == "bill" or sure < checks.SURE:
                    return None  # it may be a bill: import it and let the checks hold it
    except Exception:
        return None
    return other


class MailIntake:
    def __init__(self, engine, settings: Settings, worker, *, connect=mailbox.Mailbox.from_folder):
        self.engine = engine
        self.settings = settings
        self.worker = worker
        self._connect = connect
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._changed = threading.Event()  # wakes the timer early
        self._tried: float | None = None  # monotonic time of the latest attempt
        self.tried_at: datetime | None = None
        self._thread: threading.Thread | None = None
        self._skip: set[str] = set()  # nothing to import in these
        self.checked_at: datetime | None = None
        self.error: str | None = None
        self.left_out: list[str] = []  # the latest few, since the server started

    @property
    def folder(self) -> Path:
        return self.settings.gmail_dir

    # Kept beside the sign-in, so that reloading the demo data does not reset it.
    @property
    def every_minutes(self) -> int:
        try:
            saved = json.loads((self.folder / "schedule.json").read_text(encoding="utf-8"))
            chosen = saved["everyMinutes"]
        except (OSError, ValueError, KeyError, TypeError):
            return DEFAULT_EVERY
        return chosen if chosen in CHOICES else DEFAULT_EVERY

    def set_every(self, minutes: int) -> None:
        if minutes not in CHOICES:
            raise ValueError("Choose one of the listed intervals.")
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / "schedule.json").write_text(
            json.dumps({"everyMinutes": minutes}), encoding="utf-8"
        )
        self._changed.set()

    def seconds_until_due(self) -> float:
        if self._tried is None:
            return 0.0
        every = self.every_minutes * 60
        return min(every, max(0.0, self._tried + every - time.monotonic()))

    def status(self) -> dict:
        connected = mailbox.read_state(self.folder)
        if self.settings.external_calls == "replay":
            state = "off"
        elif connected is None:
            state = "not_connected"
        else:
            state = "error" if self.error else "on"
        return {
            "state": state,
            "address": connected["address"] if connected else None,
            "checkedAt": self.checked_at.isoformat() if self.checked_at else None,
            "error": self.error,
            "leftOut": self.left_out,
            "everyMinutes": self.every_minutes,
            "choices": list(CHOICES),
            "nextAt": (self.tried_at + timedelta(minutes=self.every_minutes)).isoformat()
            if self.tried_at
            else None,
        }

    def check(self) -> int:
        """Import anything new. Returns the number of invoices added."""
        connected = mailbox.read_state(self.folder)
        if self.settings.external_calls == "replay" or connected is None:
            return 0
        with self._lock:
            # Any attempt, including "Check now", restarts the wait for the next one.
            self._tried, self.tried_at = time.monotonic(), datetime.now(UTC)
            try:
                added, problems = self._import(self._connect(self.folder), connected["since"])
            except mailbox.SignInNeeded:
                self.error = "Google sign-in has expired. Run: python tasks.py gmail"
                return 0
            except Exception as error:
                # No message text: it can carry addresses or request details.
                log.warning("mail check failed: %s", type(error).__name__)
                self.error = f"Could not read the inbox ({type(error).__name__}). Press Check now."
                return 0
            self.error = problems[0] if problems else None
            self.checked_at = datetime.now(UTC)
        if added:
            self.worker.wake()
        return added

    def _import(self, box, since: int) -> tuple[int, list[str]]:
        with read_session(self.engine) as session:
            seen = set(
                session.scalars(
                    select(Message.source_message_id).where(Message.channel == Channel.EMAIL)
                )
            )
        added, problems = 0, []
        for message_id in box.message_ids(since):
            if message_id in seen or message_id in self._skip:
                continue
            # One bad message must not hold back the others.
            try:
                count, skipped = self._import_one(box, message_id, since)
                added += count
                problems += skipped
            except mailbox.SignInNeeded:
                raise
            except Exception as error:
                log.warning("one message failed: %s", type(error).__name__)
                problems.append(f"One email could not be read ({type(error).__name__}).")
        return added, problems

    def _import_one(self, box, message_id: str, since: int) -> tuple[int, list[str]]:
        message = box.message(message_id)
        received = int(message["internalDate"]) / 1000
        payload = message.get("payload", {})
        parts = attachments(payload)[:MAX_FILES]
        if received < since or not parts:
            self._skip.add(message_id)
            return 0, []

        files, left_out, problems = [], [], []
        for part in parts:
            name = part["filename"]
            if part.get("body", {}).get("size", 0) > MAX_SIZE:
                problems.append(f"{name} is larger than 20 MB and was not imported.")
                continue
            content = box.attachment(message_id, part["body"])
            pipeline = self.worker.pipeline
            other = not_an_invoice(name, content, pipeline.document_ai, pipeline.judge)
            if other:
                left_out.append((name, other))
            else:
                files.append((name, content))

        headers = {h["name"].lower(): h["value"] for h in payload.get("headers", [])}
        with write_session(self.engine) as session:
            # Mail with no invoice in it: remember only that it was seen.
            row = Message(channel=Channel.EMAIL, source_message_id=message_id)
            if files:
                row.sender = parseaddr(headers.get("from", ""))[1][:320] or None
                row.subject = headers.get("subject", "")[:500]
                row.thread_id = message.get("threadId")
            row.received_at = datetime.fromtimestamp(received, UTC)
            session.add(row)
            session.flush()
            for name, other in left_out:
                actions.audit(
                    session, ACTOR, "leave_out", "message", row.id, other, file=name[:150]
                )
            for name, content in files:
                invoice_id = actions.upload(
                    session, self.settings.storage_dir, name, content, ACTOR, message=row
                )
                self.worker.enqueue(session, invoice_id, trigger="email")
        self.left_out = ([f"{n} ({o})" for n, o in left_out] + self.left_out)[:5]
        return len(files), problems

    def start(self) -> None:
        def run():
            # Once at start-up to catch up, then on the chosen interval.
            while not self._stop.is_set():
                self._changed.clear()
                connected = self.settings.external_calls != "replay" and mailbox.read_state(
                    self.folder
                )
                if connected and self.seconds_until_due() <= 0:
                    self.check()
                self._changed.wait(self.seconds_until_due() or IDLE if connected else IDLE)

        self._thread = threading.Thread(target=run, name="mail", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._changed.set()
        if self._thread:
            self._thread.join(timeout=5)
