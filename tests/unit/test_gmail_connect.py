"""The one-time sign-in must come back with a token that lasts."""

import json
from types import SimpleNamespace

from app.gmail import connect, mailbox
from app.settings import Settings


def _sign_in(monkeypatch, tmp_path, refresh_token):
    asked = {}
    credentials = SimpleNamespace(refresh_token=refresh_token, to_json=lambda: json.dumps({}))

    def run_local_server(**options):
        asked.update(options)
        return credentials

    flow = SimpleNamespace(run_local_server=run_local_server)
    settings = Settings(_env_file=None, gmail_dir=tmp_path)
    secret = tmp_path / "client_secret.json"
    secret.write_text('{"installed": {}}', encoding="utf-8")
    monkeypatch.setattr(connect, "get_settings", lambda: settings)
    monkeypatch.setattr(connect.InstalledAppFlow, "from_client_secrets_file", lambda *a: flow)
    box = SimpleNamespace(address=lambda: "bills@example.com")
    monkeypatch.setattr(connect.mailbox, "Mailbox", lambda _credentials: box)
    return connect.main([]), asked


def test_a_lasting_token_is_asked_for_every_time(monkeypatch, tmp_path):
    code, asked = _sign_in(monkeypatch, tmp_path, "made-up")
    assert code == 0
    assert (asked["access_type"], asked["prompt"]) == ("offline", "consent")
    assert mailbox.token_file(tmp_path).exists()


def test_a_sign_in_that_would_expire_in_an_hour_is_not_saved(monkeypatch, tmp_path):
    code, _ = _sign_in(monkeypatch, tmp_path, None)
    assert code == 1
    assert not mailbox.token_file(tmp_path).exists()
