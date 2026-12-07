"""Jev client against the documented response shape (not yet verified live)."""

import httpx
import pytest

from app.external import ExternalClient
from app.llm.jev import URL, JevJudge
from app.rules.types import PO, InvoiceLine, JudgeAnswer, POLine
from app.settings import Settings

CANDIDATES = (
    POLine(1, "base_rate", "Linehaul Chicago to Dallas"),
    POLine(2, "base_rate", "Linehaul Chicago to Atlanta"),
)
LINE = InvoiceLine("Line haul CHI-DAL", None)


def judge_returning(tmp_path, payload, seen=None):
    def post(url, *, json, headers, timeout):
        if seen is not None:
            seen.update(url=url, json=json, headers=headers, timeout=timeout)
        return httpx.Response(200, json=payload, request=httpx.Request("POST", url))

    settings = Settings(
        _env_file=None,
        external_calls="live",
        call_cache_dir=tmp_path,
        openrouter_api_key="sk-test-secret",
    )
    client = ExternalClient.from_settings(
        "openrouter", settings, timeout=10.0, sleep=lambda _s: None
    )
    return JevJudge(settings, client, post)


def ask(judge):
    return judge.ask(0, LINE, PO("PO-1", "V1", approved_amount=0), CANDIDATES)


def choice(key, probability, **extra):
    answer = {"type": "choice", "choice": key, "probabilities": {key: probability}, **extra}
    return {"answers": {"match": answer}}


def test_sends_only_descriptions_and_reads_the_choice(tmp_path):
    seen = {}
    assert ask(judge_returning(tmp_path, choice("line_1", 0.97), seen)) == JudgeAnswer(1, 0.97)
    assert seen["url"] == URL
    assert seen["timeout"] == 10.0
    assert seen["json"]["model"] == "typesafe/jev-1.14"
    assert seen["json"]["state"] == {"invoice_line": "Line haul CHI-DAL"}
    assert set(seen["json"]["questions"]["match"]["criteria"]) == {"line_1", "line_2", "none"}
    stored = next(tmp_path.rglob("*.json")).read_text(encoding="utf-8")
    assert "sk-test-secret" not in stored


def test_uses_the_lower_of_probability_and_confidence(tmp_path):
    answer = ask(judge_returning(tmp_path, choice("none", 0.95, confidence=0.6)))
    assert answer == JudgeAnswer("none", 0.6)


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"answers": {}},
        {"answers": {"match": {"type": "refusal"}}},
        {"answers": {"match": {"type": "choice", "choice": "line_1"}}},
        choice("line_9", 0.99),
    ],
)
def test_anything_unexpected_is_unsure(tmp_path, payload):
    assert ask(judge_returning(tmp_path, payload)).answer == "unsure"
