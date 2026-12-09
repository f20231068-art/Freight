"""The inbox sign-in on a host: with or without a site password, and without re-reading old mail."""

import json

from app.gmail import hosted, mailbox
from app.settings import Settings

NOW = 2_000_000


def _secrets(tmp_path, since):
    source = tmp_path / "secrets"
    source.mkdir()
    (source / "gmail_token.json").write_text("{}", encoding="utf-8")
    state = {"address": "bills@example.com", "since": since}
    (source / "gmail.json").write_text(json.dumps(state), encoding="utf-8")
    return source


def _settings(tmp_path, password="open sesame"):
    return Settings(_env_file=None, gmail_dir=tmp_path / "gmail", site_password=password)


def test_old_mail_is_left_and_the_last_day_is_read(tmp_path):
    settings = _settings(tmp_path)
    assert hosted.prepare(settings, _secrets(tmp_path, 100), NOW) == "Email intake is on."
    assert mailbox.read_state(settings.gmail_dir)["since"] == NOW - hosted.LOOK_BACK_SECONDS


def test_a_recent_start_point_is_kept(tmp_path):
    settings = _settings(tmp_path)
    hosted.prepare(settings, _secrets(tmp_path, NOW - 60), NOW)
    assert mailbox.read_state(settings.gmail_dir)["since"] == NOW - 60


def test_the_inbox_is_connected_without_a_site_password(tmp_path):
    settings = _settings(tmp_path, password=None)
    assert hosted.prepare(settings, _secrets(tmp_path, 100), NOW) == "Email intake is on."
    assert mailbox.read_state(settings.gmail_dir) is not None


def test_missing_files_are_not_an_error(tmp_path):
    settings = _settings(tmp_path)
    assert "not added" in hosted.prepare(settings, tmp_path / "nothing", NOW)
    assert mailbox.read_state(settings.gmail_dir) is None
