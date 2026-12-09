"""Keys are trimmed when read, and never appear in an error message (D-83)."""

import httpx
import pytest

from app.external import CallCache, ExternalCallFailed, ExternalClient, Redactor
from app.scrub import scrub
from app.settings import Settings

# Made up for the test.
KEY = "sk_test_9f8e7d6c5b4a"


def test_pasted_line_breaks_and_spaces_are_removed():
    settings = Settings(
        _env_file=None,
        sarvam_api_key=f"{KEY}\n",
        openrouter_api_key=f"  {KEY}\r\n",
        site_password="open sesame \n",
        payment_password="\n",
    )
    assert settings.sarvam_api_key.get_secret_value() == KEY
    assert settings.openrouter_api_key.get_secret_value() == KEY
    assert settings.site_password.get_secret_value() == "open sesame"
    assert settings.payment_password.get_secret_value() == "zampcasestudy"  # blank: not set


def test_values_from_the_environment_are_trimmed(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", f"{KEY}\n")
    assert Settings(_env_file=None).sarvam_api_key.get_secret_value() == KEY


def test_a_refused_header_never_shows_the_key(tmp_path):
    Settings(_env_file=None, sarvam_api_key=KEY)
    client = ExternalClient(
        "sarvam",
        mode="live",
        cache=CallCache(tmp_path),
        redactor=Redactor("test"),
        sleep=lambda _: None,
    )

    def send(_timeout):
        raise httpx.LocalProtocolError(f"Illegal header value b'{KEY}\\n'")

    with pytest.raises(ExternalCallFailed) as failed:
        client.call("extract", {}, send)
    assert KEY not in str(failed.value)
    assert "[hidden]" in str(failed.value)
    assert failed.value.__suppress_context__  # a traceback will not print the original


@pytest.mark.parametrize(
    "message",
    [
        "Illegal header value b'unknown-key-123\\n'",
        "401 for Authorization: Bearer unknown-key-123",
        "headers {'api-subscription-key': 'unknown-key-123'}",
    ],
)
def test_headers_are_hidden_even_for_a_key_never_read(message):
    assert "unknown-key-123" not in scrub(message)


@pytest.mark.parametrize(
    "printed",
    [
        "Authorization: LUMPER-48213",
        "Detention authorization = DET-5521, approved by phone",
        "Bearer bond 12 enclosed",
    ],
)
def test_text_read_from_an_invoice_is_never_blanked(printed):
    redactor = Redactor("test")
    assert redactor(printed) == printed
    assert redactor({"blocks": [{"text": printed}]}) == {"blocks": [{"text": printed}]}


def test_ordinary_errors_are_left_alone():
    words = "Sarvam could not read it: job failed after 4 attempts"
    assert scrub(words) == words
