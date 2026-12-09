"""Is the document signed off? Gemini Decision 1 looks at a picture of each page.

Request shape: https://openrouter.ai/docs/guides/community/multimodal-decisions.md (read
2026-12-08), checked against live responses: docs/api-probes/gemini-decision-signature.json.

It answers whether a pen signature, an ink stamp or a typed sign-off naming someone is there
(D-90). It cannot tell whose it is, or whether that person may sign.
Bank details are blacked out before a page is sent. This model has
no zero-retention provider, so the request only forbids training on the data (DECISIONS.md D-75).
"""

import base64
import hashlib
import io
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx
import pypdfium2
from PIL import ImageDraw

from app.external import ExternalClient
from app.llm.jev import URL
from app.settings import Settings

# Calibrated on 2026-12-08: 23 unsigned real pages scored 0.07 to 0.16, drawn signatures and
# stamps (digital and scanned) 0.54 to 0.90.
MARKED = 0.50
UNMARKED = 0.25
MAX_PAGES = 20
LONG_SIDE = 1600  # pixels
PROVIDER = {"data_collection": "deny"}
QUESTION = (
    "Is this page signed off? Any one of these counts: a person's pen signature or initials; an "
    "inked company seal or approval stamp; or a typed or printed sign-off naming who authorises "
    "the document, such as a person's name or a named authority written at a signatory, "
    "'authorised by', 'approved by', 'for and on behalf of' or closing line. Not these: an empty "
    "signature line or a label such as 'Authorised signatory' with no name, logos, letterheads, "
    "printed emblems, barcodes, highlighted boxes, handwritten notes and instructions, or names "
    "given only as a contact, driver, buyer or addressee."
)


@dataclass(frozen=True)
class Mark:
    verdict: str  # "present", "absent" or "unclear"
    score: float  # the highest page score
    page: int | None = None  # where it was found


def page_images(path: Path, hide: dict[int, list]) -> list[bytes]:
    """Each page as a PNG, with the areas in `hide` (page number -> boxes as fractions) black."""
    pdf = pypdfium2.PdfDocument(path)
    try:
        if len(pdf) > MAX_PAGES:
            raise ValueError(f"more than {MAX_PAGES} pages")
        images = []
        for index in range(len(pdf)):
            page = pdf[index]
            image = page.render(scale=LONG_SIDE / max(page.get_size())).to_pil().convert("RGB")
            draw = ImageDraw.Draw(image)
            for x1, y1, x2, y2 in hide.get(index + 1, []):
                box = (x1 * image.width, y1 * image.height, x2 * image.width, y2 * image.height)
                draw.rectangle(box, fill="black")
            out = io.BytesIO()
            image.save(out, "PNG")
            images.append(out.getvalue())
        return images
    finally:
        pdf.close()


class SignatureCheck:
    def __init__(
        self,
        settings: Settings,
        client: ExternalClient | None = None,
        post: Callable[..., httpx.Response] = httpx.post,
    ):
        self._model = settings.signature_model
        self._key = settings.openrouter_api_key
        self._client = client or ExternalClient.from_settings("openrouter", settings, timeout=30.0)
        self._post = post

    def score(self, image: bytes) -> float:
        """0 to 1 that this page is signed or stamped. A refusal or odd answer raises."""
        url = "data:image/png;base64," + base64.b64encode(image).decode()
        body = {
            "model": self._model,
            "provider": PROVIDER,
            "state": [
                "One page of a document sent for payment.",
                {"type": "image_url", "image_url": {"url": url, "detail": "high"}},
            ],
            "questions": {"marked": {"type": "noul", "instructions": QUESTION}},
        }
        # The cache keeps a hash of the page, not the page.
        asked = {
            "model": self._model,
            "question": QUESTION,
            "image_sha256": hashlib.sha256(image).hexdigest(),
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

        answer = self._client.call("signature", asked, send).response["answers"]["marked"]
        return float(answer["noul"])

    def look(self, path: Path, hide: dict[int, list]) -> Mark:
        """A mark on any one page is enough; "absent" only if every page is clearly without."""
        best = 0.0
        for number, image in enumerate(page_images(path, hide), start=1):
            score = self.score(image)
            if score >= MARKED:
                return Mark("present", score, number)
            best = max(best, score)
        return Mark("absent" if best <= UNMARKED else "unclear", best)
