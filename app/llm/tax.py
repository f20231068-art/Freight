"""Which tax case applies? Gemini Decision 1 reads the tax rules and looks at every page.

Request shape as for the signature check (app/llm/signature.py), with several images and three
questions in one request: docs/api-probes/gemini-decision-tax.json, checked 2026-12-08.

Gemini chooses a case and says what it sees. It gives no amounts, and code decides what each case
means (DECISIONS.md D-76). Bank details are blacked out before a page is sent; this model has no
zero-retention provider, so the request only forbids training on the data.
"""

import base64
import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx

from app.external import ExternalClient
from app.llm.jev import URL
from app.llm.signature import PROVIDER, page_images
from app.settings import Settings

CASES = {
    "case_1": "Case 1. Tax charged, expected",
    "case_2": "Case 2. Tax charged, not expected",
    "case_3": "Case 3. No tax, expected",
    "case_4": "Case 4. No tax, not expected",
    "case_5": "Case 5. Tax likely included: no tax amount, but the page says prices include tax",
}
CASE_QUESTION = (
    "Follow the tax rules exactly. Identify each charge on the invoice, the state that applies "
    "(section 3), and whether tax is expected (sections 4 to 6, including any vendor overrides). "
    "Then choose the case from section 7, checked in the order given there."
)
SHOWN_QUESTION = (
    "Does the invoice show a sales tax amount above zero, either as its own line or in words such "
    "as 'includes $80 sales tax'? Section 2 of the tax rules says what counts as sales tax; "
    "customs duties, fuel excise taxes and fees do not."
)
INCLUDED_QUESTION = (
    "Does the page say in words that the prices or the total already include tax, for example "
    "'tax included', 'incl. tax', 'inclusive of tax' or 'all-inclusive price'?"
)


@dataclass(frozen=True)
class TaxVerdict:
    case: int  # 1 to 5
    sure: float  # confidence in the case
    tax_shown: float  # 0 to 1: a sales tax amount is on the page
    says_included: float  # 0 to 1: the page says prices include tax


class TaxCheck:
    def __init__(
        self,
        settings: Settings,
        client: ExternalClient | None = None,
        post: Callable[..., httpx.Response] = httpx.post,
    ):
        self._model = settings.signature_model
        self._key = settings.openrouter_api_key
        self._client = client or ExternalClient.from_settings("openrouter", settings, timeout=60.0)
        self._post = post

    def look(self, path: Path, hide: dict[int, list], rules: str, facts: dict) -> TaxVerdict:
        """A refusal or an odd answer raises: the caller holds the invoice for a person."""
        images = page_images(path, hide)
        read = self._client.redactor(json.dumps(facts, indent=1, default=str))
        state: list = [
            "Tax rules of the company paying this invoice:\n\n" + rules,
            "Values another system read from the invoice (they may be wrong):\n" + read,
            "The invoice pages, in order:",
        ]
        for image in images:
            url = "data:image/png;base64," + base64.b64encode(image).decode()
            state.append({"type": "image_url", "image_url": {"url": url, "detail": "high"}})
        body = {
            "model": self._model,
            "provider": PROVIDER,
            "state": state,
            "questions": {
                "case": {"type": "choice", "instructions": CASE_QUESTION, "criteria": CASES},
                "tax_shown": {"type": "noul", "instructions": SHOWN_QUESTION},
                "says_included": {"type": "noul", "instructions": INCLUDED_QUESTION},
            },
        }
        # The cache keeps hashes of the pages and the rules, not the pages.
        asked = {
            "model": self._model,
            "questions": [CASE_QUESTION, SHOWN_QUESTION, INCLUDED_QUESTION],
            "rules_sha256": hashlib.sha256(rules.encode()).hexdigest(),
            "facts": read,
            "images_sha256": [hashlib.sha256(i).hexdigest() for i in images],
        }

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

        answers = self._client.call("tax", asked, send).response["answers"]
        case = answers["case"]
        choice = case["choice"]
        if choice not in CASES:
            raise ValueError(f"unexpected answer {choice!r}")
        sure = float(case["probabilities"][choice])
        if case.get("confidence") is not None:
            sure = min(sure, float(case["confidence"]))
        return TaxVerdict(
            case=int(choice.removeprefix("case_")),
            sure=sure,
            tax_shown=float(answers["tax_shown"]["noul"]),
            says_included=float(answers["says_included"]["noul"]),
        )
