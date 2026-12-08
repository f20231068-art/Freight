"""Is the document signed or stamped? Gemini Decision 1 looks at a picture of each page.

Request shape: https://openrouter.ai/docs/guides/community/multimodal-decisions.md (read
2026-12-08), checked against live responses: docs/api-probes/gemini-decision-signature.json.

It answers whether a pen signature or an ink stamp is there. It cannot tell whose it is, or
whether that person may sign. Bank details are blacked out before a page is sent. This model has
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
    "Is there a handwritten signature, or an ink or rubber stamp, on this page? A signature is a "
    "person's pen signature or initials signing the document. A stamp is an inked company seal or "
    "approval stamp. Not these: printed or typed names, logos, letterheads, county or company "
    "emblems printed as part of the design, empty signature lines, barcodes, highlighted boxes, "
    "or handwritten notes and instructions."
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
