"""Turn new mail into invoices: one per document attachment, processed like an upload.

A message is recorded in the same transaction as its invoices, under Gmail's message ID, so it
is imported exactly once. Only sender, subject, time and attachments are kept; not the body.
"""

import logging
import threading
from datetime import UTC, datetime
from email.utils import parseaddr
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import select

from app.db import read_session, write_session
from app.enums import Channel
from app.gmail import mailbox
from app.models import Message
from app.pipeline import actions
from app.settings import Settings

log = logging.getLogger(__name__)

EVERY = 30.0  # seconds
# Images are left out: they are mostly signature logos. Office files are taken so that the
# pipeline can reject them with a reason.
DOCUMENTS = (".pdf", ".doc", ".docx", ".xls", ".xlsx")
MAX_SIZE = 20 * 1024 * 1024
MAX_FILES = 20
ACTOR = SimpleNamespace(name="Gmail", id=None)


def attachments(part: dict) -> list[dict]:
    """Every named document anywhere in the message's tree of parts."""
    found = [part] if str(part.get("filename", "")).lower().endswith(DOCUMENTS) else []
    for child in part.get("parts", []):
        found += attachments(child)
    return found


class MailIntake:
    def __init__(self, engine, settings: Settings, worker, *, connect=mailbox.Mailbox.from_folder):
        self.engine = engine
        self.settings = settings
        self.worker = worker
        self._connect = connect
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._skip: set[str] = set()  # nothing to import in these
        self.checked_at: datetime | None = None
        self.error: str | None = None

    @property
    def folder(self) -> Path:
        return self.settings.gmail_dir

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
        }

    def check(self) -> int:
        """Import anything new. Returns the number of invoices added."""
        connected = mailbox.read_state(self.folder)
        if self.settings.external_calls == "replay" or connected is None:
            return 0
        with self._lock:
            try:
                added, problems = self._import(self._connect(self.folder), connected["since"])
            except mailbox.SignInNeeded:
                self.error = "Google sign-in has expired. Run: python tasks.py gmail"
                return 0
            except Exception as error:
                # No message text: it can carry addresses or request details.
                log.warning("mail check failed: %s", type(error).__name__)
                self.error = f"Could not read the inbox ({type(error).__name__}). Trying again."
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

        files, problems = [], []
        for part in parts:
            if part.get("body", {}).get("size", 0) > MAX_SIZE:
                problems.append(f"{part['filename']} is larger than 20 MB and was not imported.")
                continue
            files.append((part["filename"], box.attachment(message_id, part["body"])))
        if not files:
            self._skip.add(message_id)
            return 0, problems

        headers = {h["name"].lower(): h["value"] for h in payload.get("headers", [])}
        with write_session(self.engine) as session:
            row = Message(
                channel=Channel.EMAIL,
                sender=parseaddr(headers.get("from", ""))[1][:320] or None,
                subject=headers.get("subject", "")[:500],
                received_at=datetime.fromtimestamp(received, UTC),
                source_message_id=message_id,
                thread_id=message.get("threadId"),
            )
            session.add(row)
            session.flush()
            for name, content in files:
                invoice_id = actions.upload(
                    session, self.settings.storage_dir, name, content, ACTOR, message=row
                )
                self.worker.enqueue(session, invoice_id, trigger="email")
        return len(files), problems

    def start(self) -> None:
        def run():
            while not self._stop.is_set():
                self.check()
                self._stop.wait(EVERY)

        self._thread = threading.Thread(target=run, name="mail", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
