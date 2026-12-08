"""The Gmail calls this app makes. Read-only: it cannot send, label or delete (DECISIONS.md D-60).

Credentials and the sign-in token live in ~/.freight-ap, outside the project, so they cannot be
committed. Responses are never cached: they are private mail.
"""

import base64
import json
import time
from pathlib import Path

import httpx
from google.auth.exceptions import RefreshError, TransportError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

from app.external.client import RETRY_DELAYS, RetryableError, is_retryable

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
API = "https://gmail.googleapis.com/gmail/v1/users/me"
TIMEOUT = 30.0


class SignInNeeded(Exception):
    pass


def token_file(folder: Path) -> Path:
    return folder / "gmail_token.json"


def state_file(folder: Path) -> Path:
    return folder / "gmail.json"


def read_state(folder: Path) -> dict | None:
    """{address, since} once connected, else None."""
    if not (token_file(folder).exists() and state_file(folder).exists()):
        return None
    return json.loads(state_file(folder).read_text(encoding="utf-8"))


def write_state(folder: Path, address: str, since: int) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    state_file(folder).write_text(
        json.dumps({"address": address, "since": since}), encoding="utf-8"
    )


def start_from_now(folder: Path) -> None:
    """After the database is wiped, do not bring earlier mail back."""
    state = read_state(folder)
    if state:
        write_state(folder, state["address"], int(time.time()))


class Mailbox:
    def __init__(
        self, credentials: Credentials, *, token_path: Path | None = None, sleep=time.sleep
    ):
        self.credentials = credentials
        self.token_path = token_path
        self._sleep = sleep

    @classmethod
    def from_folder(cls, folder: Path) -> "Mailbox":
        path = token_file(folder)
        return cls(Credentials.from_authorized_user_file(str(path), SCOPES), token_path=path)

    def _token(self) -> str:
        if not self.credentials.valid:
            try:
                self.credentials.refresh(Request())
            except RefreshError as error:
                raise SignInNeeded("Google sign-in has expired.") from error
            except TransportError as error:
                raise RetryableError(str(error)) from error
            if self.token_path:
                self.token_path.write_text(self.credentials.to_json(), encoding="utf-8")
        return self.credentials.token

    def _get(self, path: str, **params) -> dict:
        attempts = 0
        while True:
            attempts += 1
            try:
                response = httpx.get(
                    f"{API}/{path}",
                    params=params,
                    headers={"Authorization": f"Bearer {self._token()}"},
                    timeout=TIMEOUT,
                )
                response.raise_for_status()
                return response.json()
            except Exception as error:
                if not is_retryable(error) or attempts > len(RETRY_DELAYS):
                    raise
                self._sleep(RETRY_DELAYS[attempts - 1])

    def address(self) -> str:
        return self._get("profile")["emailAddress"]

    def message_ids(self, since: int) -> list[str]:
        """Inbox messages with attachments received after `since`, oldest first."""
        ids, page = [], None
        for _ in range(5):
            params = {"q": f"in:inbox has:attachment after:{since}", "maxResults": 100}
            if page:
                params["pageToken"] = page
            found = self._get("messages", **params)
            ids += [m["id"] for m in found.get("messages", [])]
            page = found.get("nextPageToken")
            if not page:
                break
        return ids[::-1]

    def message(self, message_id: str) -> dict:
        return self._get(f"messages/{message_id}", format="full")

    def attachment(self, message_id: str, part_body: dict) -> bytes:
        data = part_body.get("data")
        if data is None:
            found = self._get(f"messages/{message_id}/attachments/{part_body['attachmentId']}")
            data = found.get("data", "")
        return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))
