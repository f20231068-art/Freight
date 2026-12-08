import json
import socket

import httpx
import pytest

from app.external import (
    CallCache,
    ExternalCallFailed,
    ExternalClient,
    PermanentError,
    Redactor,
    ReplayMiss,
    RetryableError,
    request_key,
)
from app.extraction import sarvam
from app.settings import Settings

REQUEST = {"file_sha256": "abc", "language": "en-IN"}


def make_client(tmp_path, mode, **kwargs):
    kwargs.setdefault("sleep", lambda _seconds: None)
    return ExternalClient(
        "sarvam", mode=mode, cache=CallCache(tmp_path), redactor=Redactor("test-key"), **kwargs
    )


class Sender:
    """Returns or raises each outcome in turn and counts the calls."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0

    def __call__(self, timeout):
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def must_not_send(timeout):
    raise AssertionError("the network must not be used")


def test_key_ignores_field_order_and_separates_services():
    assert request_key("a", "op", {"x": 1, "y": 2}) == request_key("a", "op", {"y": 2, "x": 1})
    assert request_key("a", "op", {"x": 1}) != request_key("b", "op", {"x": 1})


def test_record_then_replay_without_network(tmp_path, monkeypatch):
    make_client(tmp_path, "record").call("extract", REQUEST, Sender({"total": "9870.00"}))

    def no_network(*args, **kwargs):
        raise AssertionError("socket opened during replay")

    monkeypatch.setattr(socket, "socket", no_network)
    result = make_client(tmp_path, "replay").call("extract", REQUEST, must_not_send)
    assert result.from_cache
    assert result.response == {"total": "9870.00"}


def test_replay_miss_is_a_visible_error(tmp_path):
    with pytest.raises(ReplayMiss, match="EXTERNAL_CALLS=record"):
        make_client(tmp_path, "replay").call("extract", REQUEST, must_not_send)


def test_live_never_sends_the_same_request_twice(tmp_path):
    client = make_client(tmp_path, "live")
    sender = Sender({"n": 1})
    assert not client.call("extract", REQUEST, sender).from_cache
    assert client.call("extract", REQUEST, sender).from_cache
    assert sender.calls == 1


@pytest.mark.parametrize("mode,bypass", [("record", False), ("live", True)])
def test_record_and_bypass_send_again(tmp_path, mode, bypass):
    client = make_client(tmp_path, mode, bypass_cache=bypass)
    sender = Sender({"n": 1}, {"n": 2})
    client.call("extract", REQUEST, sender)
    assert client.call("extract", REQUEST, sender).response == {"n": 2}


def test_non_cacheable_calls_always_send_in_live_mode(tmp_path):
    client = make_client(tmp_path, "live")
    sender = Sender({"n": 1}, {"n": 2})
    client.call("list_new_mail", {}, sender, cacheable=False)
    assert client.call("list_new_mail", {}, sender, cacheable=False).response == {"n": 2}
    assert list(tmp_path.rglob("*.json")) == []


def test_retries_with_2_8_30_second_backoff(tmp_path):
    slept = []
    client = make_client(tmp_path, "live", sleep=slept.append)
    sender = Sender(RetryableError("a"), TimeoutError("b"), httpx.ReadTimeout("c"), {"ok": 1})
    result = client.call("extract", REQUEST, sender)
    assert result.attempts == 4
    assert slept == [2.0, 8.0, 30.0]


def test_gives_up_after_three_retries_and_says_why(tmp_path):
    sender = Sender(*[RetryableError("no response in 60 s")] * 4)
    with pytest.raises(ExternalCallFailed, match="after 4 attempts.*no response in 60 s"):
        make_client(tmp_path, "live").call("extract", REQUEST, sender)
    assert sender.calls == 4
    assert list(tmp_path.rglob("*.json")) == []


def http_error(status):
    request = httpx.Request("POST", "https://example.invalid")
    return httpx.HTTPStatusError(
        "bad", request=request, response=httpx.Response(status, request=request)
    )


@pytest.mark.parametrize(
    "error,expected_calls",
    [
        (http_error(400), 1),
        (http_error(401), 1),
        (http_error(429), 4),
        (http_error(503), 4),
        (PermanentError("bad schema"), 1),
        (ValueError("our bug"), 1),
    ],
)
def test_only_transient_failures_are_retried(tmp_path, error, expected_calls):
    sender = Sender(*[error] * 4)
    with pytest.raises(ExternalCallFailed):
        make_client(tmp_path, "live").call("extract", REQUEST, sender)
    assert sender.calls == expected_calls


def test_bank_details_never_reach_the_cache_or_the_caller(tmp_path):
    response = {
        "result": {
            "bank_account_number": "000123456789",
            "bank_details": {"routing_number": "021000021", "bank_name": "First Test Bank"},
            "customer_account_no": "55512345",
        },
        "text": "Remit: Account No: 0001 2345 6789  ABA# 021000021  Total 9870.00",
    }
    client = make_client(tmp_path, "record")
    result = client.call("extract", REQUEST, Sender(response))

    stored = next(tmp_path.rglob("*.json")).read_text(encoding="utf-8")
    for secret in ("000123456789", "0001 2345 6789", "021000021"):
        assert secret not in stored
        assert secret not in json.dumps(result.response)

    fields = result.response["result"]
    assert fields["bank_account_number"]["last4"] == "6789"
    assert fields["bank_details"]["bank_name"] == "First Test Bank"
    assert fields["customer_account_no"] == "55512345"
    assert "Account No: ****6789" in result.response["text"]
    assert "Total 9870.00" in result.response["text"]


def test_fingerprint_matches_across_formatting_and_depends_on_the_key():
    redactor = Redactor("k1")
    assert redactor.fingerprint("0001 2345-6789") == redactor.fingerprint("000123456789")
    assert redactor.fingerprint("000123456789") != Redactor("k2").fingerprint("000123456789")


@pytest.mark.parametrize(
    "line",
    [
        "Customer account 55512345",
        "Invoice No: 1041  PRO 778812",
        "Please account for 3 pallets",
    ],
)
def test_ordinary_references_are_not_redacted(line):
    assert Redactor("k")(line) == line


def test_iban_in_text_is_masked():
    assert Redactor("k")("IBAN: GB82 WEST 1234 5698 7654 32") == "IBAN: ****5432"


def test_a_changed_question_about_the_same_file_is_a_new_sarvam_job(tmp_path, monkeypatch):
    """Sarvam refuses a reused idempotency key with a different request (409)."""
    keys = []

    class Job:
        job_id = status = "completed"

        def model_dump(self, mode):
            return {"result": {}}

    class DocAI:
        def extract(self, **kwargs):
            keys.append(kwargs["idempotency_key"])
            return Job()

        def get_status(self, *_args, **_kwargs):
            return Job()

        get_results = get_status

    class SDK:
        doc_ai = DocAI()

    settings = Settings(_env_file=None, external_calls="record", call_cache_dir=tmp_path / "c")
    file = tmp_path / "a.pdf"
    file.write_bytes(b"%PDF-1.4")
    for question in ("one", "one", "two"):
        monkeypatch.setattr(sarvam, "schema_json", lambda question=question: question)
        sarvam.SarvamExtractor(settings, sdk=SDK()).raw(file)
    assert keys[0] == keys[1] != keys[2]
