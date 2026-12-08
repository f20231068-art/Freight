"""Jev, TypeSafe's decision model, through OpenRouter's Decisions API.

Request and response shapes follow https://openrouter.ai/docs/guides/features/decisions-schema.md
(read 2026-12-07; the API is marked alpha). Checked against one live response the same day:
docs/api-probes/openrouter-jev.json.

Jev only ever answers a closed question. Rules decide what the answer means. Line matching
sends line descriptions only. The checks in app/llm/checks.py also send the page text and the
purchase order, with bank numbers removed, to providers that neither keep nor train on it.
"""

from collections.abc import Callable

import httpx

from app.external import ExternalClient
from app.rules.types import PO, InvoiceLine, JudgeAnswer, POLine
from app.settings import Settings

URL = "https://openrouter.ai/api/alpha/decisions"
TIMEOUT_SECONDS = 10.0  # LOGIC doc section 2
UNSURE = JudgeAnswer("unsure")
# Only providers that keep nothing and train on nothing.
PROVIDER = {"data_collection": "deny", "zdr": True}


def line_question(model: str, description: str, candidates: tuple[POLine, ...]) -> dict:
    criteria = {f"line_{c.line_no}": c.description for c in candidates}
    criteria["none"] = "None of the purchase order lines is the same charge"
    return {
        "model": model,
        "provider": PROVIDER,
        "state": {"invoice_line": description},
        "questions": {
            "match": {
                "type": "choice",
                "instructions": (
                    "A freight invoice line is shown in invoice_line. Which purchase order line "
                    "is the same service or charge? Different origin or destination cities mean "
                    "a different charge."
                ),
                "criteria": criteria,
            }
        },
    }


def read_choice(response: dict, candidates: tuple[POLine, ...]) -> JudgeAnswer:
    """A refusal, a missing answer or anything unexpected is 'unsure', never 'none'."""
    try:
        answer = response["answers"]["match"]
        if answer["type"] != "choice":
            return UNSURE
        choice = answer["choice"]
        confidence = float(answer["probabilities"][choice])
        if answer.get("confidence") is not None:
            confidence = min(confidence, float(answer["confidence"]))
    except (KeyError, TypeError, ValueError):
        return UNSURE
    if choice == "none":
        return JudgeAnswer("none", confidence)
    by_key = {f"line_{c.line_no}": c.line_no for c in candidates}
    return JudgeAnswer(by_key[choice], confidence) if choice in by_key else UNSURE


class JevJudge:
    def __init__(
        self,
        settings: Settings,
        client: ExternalClient | None = None,
        post: Callable[..., httpx.Response] = httpx.post,
    ):
        self._model = settings.jev_model
        self._key = settings.openrouter_api_key
        self._client = client or ExternalClient.from_settings(
            "openrouter", settings, timeout=TIMEOUT_SECONDS
        )
        self._post = post

    def decide(self, body: dict) -> dict:
        body = self._client.redactor(body)

        def send(timeout: float) -> dict:
            if self._key is None:
                raise RuntimeError("OPENROUTER_API_KEY is not set")
            response = self._post(
                URL,
                json=body,
                headers={"Authorization": f"Bearer {self._key.get_secret_value()}"},
                timeout=timeout,
            )
            response.raise_for_status()
            return response.json()

        return self._client.call("decisions", body, send).response

    def ask(
        self, line_index: int, line: InvoiceLine, po: PO, candidates: tuple[POLine, ...]
    ) -> JudgeAnswer:
        response = self.decide(line_question(self._model, line.description, candidates))
        return read_choice(response, candidates)

    def choose(self, state: dict, instructions: str, criteria: dict[str, str]) -> tuple[str, float]:
        """One closed question about `state`: (the chosen key, confidence), or ("unsure", 0)."""
        response = self.decide(
            {
                "model": self._model,
                "provider": PROVIDER,
                "state": state,
                "questions": {
                    "answer": {
                        "type": "choice",
                        "instructions": instructions,
                        "criteria": criteria,
                    }
                },
            }
        )
        try:
            answer = response["answers"]["answer"]
            choice = answer["choice"]
            confidence = float(answer["probabilities"][choice])
            if answer.get("confidence") is not None:
                confidence = min(confidence, float(answer["confidence"]))
        except (KeyError, TypeError, ValueError):
            return "unsure", 0.0
        return (choice, confidence) if choice in criteria else ("unsure", 0.0)
