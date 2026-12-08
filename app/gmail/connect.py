"""Sign in to the invoice inbox once: python tasks.py gmail [path to the client secret JSON].

Opens Google's sign-in page in your browser and saves the read-only token in ~/.freight-ap.
"""

import json
import shutil
import sys
import time
from pathlib import Path

from google_auth_oauthlib.flow import InstalledAppFlow

from app.gmail import mailbox
from app.settings import get_settings


def find_secret(settings, given: str | None) -> Path | None:
    """A path given now is copied to the app's folder, so it is only needed once."""
    kept = settings.gmail_dir / "client_secret.json"
    if given:
        source = Path(given.strip().strip('"')).expanduser()
        if not source.is_file():
            return None
        if "installed" not in json.loads(source.read_text(encoding="utf-8")):
            raise SystemExit("That is not a Desktop app client. Create one of type 'Desktop app'.")
        settings.gmail_dir.mkdir(parents=True, exist_ok=True)
        if source.resolve() != kept.resolve():
            shutil.copyfile(source, kept)
        return kept
    configured = settings.gmail_client_secret_path
    return next((p for p in (configured, kept) if p and p.is_file()), None)


def main(argv: list[str]) -> int:
    settings = get_settings()
    secret = find_secret(settings, argv[0] if argv else None)
    if secret is None:
        print("No client secret file found. Run: python tasks.py gmail <path to the JSON file>")
        return 1

    flow = InstalledAppFlow.from_client_secrets_file(str(secret), mailbox.SCOPES)
    wanted = (settings.gmail_mailbox or "").strip().lower()
    credentials = flow.run_local_server(
        port=0, timeout_seconds=300, **({"login_hint": wanted} if wanted else {})
    )
    address = mailbox.Mailbox(credentials).address()
    if wanted and address.lower() != wanted:
        print(f"You signed in as {address}, but GMAIL_MAILBOX is {wanted}. Nothing was saved.")
        return 1

    settings.gmail_dir.mkdir(parents=True, exist_ok=True)
    mailbox.token_file(settings.gmail_dir).write_text(credentials.to_json(), encoding="utf-8")
    mailbox.write_state(settings.gmail_dir, address, int(time.time()))
    print(f"Connected to {address} (read-only). PDFs emailed to it from now on will be picked up.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
