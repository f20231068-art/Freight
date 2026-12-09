"""Sign in to the invoice inbox once: python tasks.py gmail [path to the client secret JSON].

Opens Google's sign-in page in your browser and saves the read-only token in ~/.freight-ap.
Takes a "Desktop app" client, or a "Web application" client that lists WEB_REDIRECT.
"""

import json
import shutil
import sys
import time
from pathlib import Path

from google_auth_oauthlib.flow import InstalledAppFlow

from app.gmail import mailbox
from app.settings import get_settings

# A web client only accepts redirect addresses registered for it, so the port is fixed.
WEB_PORT = 8765
WEB_REDIRECT = f"http://localhost:{WEB_PORT}/"


def client_kind(secret: Path) -> str:
    found = set(json.loads(secret.read_text(encoding="utf-8"))) & {"installed", "web"}
    if not found:
        raise SystemExit("That is not an OAuth client file. Download it from Google Cloud Console.")
    return found.pop()


def find_secret(settings, given: str | None) -> Path | None:
    """A path given now is copied to the app's folder, so it is only needed once."""
    kept = settings.gmail_dir / "client_secret.json"
    if given:
        source = Path(given.strip().strip('"')).expanduser()
        if not source.is_file():
            return None
        client_kind(source)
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
    web = client_kind(secret) == "web"
    if web:
        print(f"Web client: {WEB_REDIRECT} must be one of its Authorised redirect URIs.")
    credentials = flow.run_local_server(
        port=WEB_PORT if web else 0,
        timeout_seconds=300,
        # Without these Google omits the refresh token on a repeat sign-in, and it dies in an hour.
        access_type="offline",
        prompt="consent",
        **({"login_hint": wanted} if wanted else {}),
    )
    if not credentials.refresh_token:
        print("Google sent no refresh token, so the sign-in would last an hour. Nothing was saved.")
        return 1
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
