"""Bring the inbox sign-in into a hosted container at start (DECISIONS.md D-86).

The two files are added on the host as secret files; they are never in the project or the image.
"""

import shutil
import sys
import time
from pathlib import Path

from app.gmail import mailbox
from app.settings import Settings, get_settings

SECRETS = Path("/etc/secrets")
# A database inside the container starts empty each time, so older mail would be read, and paid
# for, again. A kept database knows what it has imported, so it can look further back.
LOOK_BACK_SECONDS = 24 * 60 * 60
KEPT_LOOK_BACK_SECONDS = 7 * LOOK_BACK_SECONDS


def prepare(settings: Settings, source: Path = SECRETS, now: float | None = None) -> str:
    folder = settings.gmail_dir
    files = (mailbox.token_file(folder), mailbox.state_file(folder))
    if not all((source / f.name).is_file() for f in files):
        return "Email intake is off: the Gmail secret files were not added."
    folder.mkdir(parents=True, exist_ok=True)
    for file in files:
        shutil.copyfile(source / file.name, file)
    state = mailbox.read_state(folder)
    kept = not settings.database_url.startswith("sqlite")
    earliest = int(now or time.time()) - (KEPT_LOOK_BACK_SECONDS if kept else LOOK_BACK_SECONDS)
    mailbox.write_state(folder, state["address"], max(int(state["since"]), earliest))
    return "Email intake is on."


def main() -> int:
    try:
        print(prepare(get_settings()))
    except Exception as error:  # the app must still start; only the name, never the contents
        print(f"Email intake is off: the sign-in files could not be used ({type(error).__name__}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
