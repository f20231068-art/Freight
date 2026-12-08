"""Sarvam Document AI Extract (tier 2): an async job that is submitted, polled and fetched.

Shapes follow the sarvamai 0.1.50 SDK and the recorded probe in docs/api-probes/.
"""

import hashlib
import json
import re
import time
from pathlib import Path

from app.external import ExternalClient
from app.external.client import PermanentError, RetryableError
from app.extraction.schema import HEADER_FIELDS, LINE_FIELDS, Extraction, Value
from app.settings import Settings

LANGUAGE = "en-IN"
# Shape checked against a live response on 2026-12-08: docs/api-probes/sarvam-split-parse.json.
SPLIT_REQUEST = {
    "config": {
        "classify_segments": True,
        "categories": [
            {
                "type": "invoice",
                "description": "A bill asking for payment. One segment per invoice number.",
                "identifier_key": "invoice_number",
            },
            {
                "type": "attachment",
                "description": "Supporting pages of an invoice: receipts, backup breakdowns, "
                "terms, cover sheets, emails",
            },
        ],
    },
    "language": LANGUAGE,
}
POLL_SECONDS = 1.0  # jobs take a few seconds; a longer wait is mostly idle time (D-84)
JOB_TIMEOUT_SECONDS = 180.0
TERMINAL = {"completed", "partially_completed", "failed", "rejected"}


def schema_json() -> str:
    def strings(fields: dict) -> dict:
        return {k: {"type": "string", "description": v} for k, v in fields.items()}

    properties = strings(HEADER_FIELDS)
    properties["line_items"] = {
        "type": "array",
        "description": (
            "The charges that make up the amount due, each counted once, in order. Exclude "
            "subtotals, tax, previous balances, zero rows, instalments not yet due, and anything "
            "on attached receipts."
        ),
        "items": {"type": "object", "properties": strings(LINE_FIELDS)},
    }
    return json.dumps({"type": "object", "properties": properties})


_BANK_WORDS = re.compile(
    r"\b(iban|routing|aba|swift|bic|ifsc|sort code|bank|wire|ach|a/c|acct"
    r"|account\s*(?:number|no\b|#))",
    re.IGNORECASE,
)


def _is_private(text: str) -> bool:
    """A block naming bank details and carrying a number, whole or already masked."""
    return "****" in text or bool(_BANK_WORDS.search(text) and re.search(r"\d{4}", text))


def _status_code(error: Exception) -> int | None:
    return getattr(error, "status_code", None)


class SarvamExtractor:
    def __init__(self, settings: Settings, client: ExternalClient | None = None, sdk=None):
        self._key = settings.sarvam_api_key
        self._client = client or ExternalClient.from_settings("sarvam", settings, timeout=60.0)
        self._sdk = sdk

    def _api(self):
        if self._sdk is None:
            if self._key is None:
                raise PermanentError("SARVAM_API_KEY is not set")
            from sarvamai import SarvamAI

            self._sdk = SarvamAI(api_subscription_key=self._key.get_secret_value())
        return self._sdk

    def raw(self, path: Path) -> dict:
        """The job's JSON result. Cached by file hash, so the same bytes are sent once."""
        path = Path(path)
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        request = {"file_sha256": digest, "language": LANGUAGE, "schema": schema_json()}

        # The same file with the same question is one job; a changed question is a new one.
        key = hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()

        def start(api, options):
            return api.doc_ai.extract(
                file=[("invoice.pdf", data, "application/pdf")],
                schema=schema_json(),
                language=LANGUAGE,
                output_format="json",
                mode="basic",
                idempotency_key=f"inv-{key[:40]}",
                request_options=options,
            )

        return self._run("extract", request, start)

    def segments(self, path: Path) -> list[dict]:
        """The documents inside one file: [{"type", "pages", "identifier"}]."""
        data = Path(path).read_bytes()
        request = {"file_sha256": hashlib.sha256(data).hexdigest(), **SPLIT_REQUEST}
        key = hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()

        def start(api, options):
            return api.doc_ai.split(
                request=SPLIT_REQUEST,
                file=[("invoice.pdf", data, "application/pdf")],
                idempotency_key=f"split-{key[:40]}",
                request_options=options,
            )

        result = self._run("split", request, start).get("result") or {}
        return [
            {k: segment.get(k) for k in ("type", "pages", "identifier")}
            for segment in result.get("segments") or []
        ]

    def text(self, path: Path) -> str:
        """The whole page text in reading order, for Jev to judge. Never used for values."""
        pages = []
        for page in self._parsed(path):
            blocks = sorted(page.get("blocks") or [], key=lambda x: x.get("reading_order") or 0)
            words = [x.get("text") or "" for x in blocks]
            body = "\n".join(w for w in words if w and w != "<no_text>")
            pages.append(f"--- page {page.get('page_num')} ---\n{body}")
        return "\n".join(pages)

    def private_areas(self, path: Path) -> dict[int, list]:
        """Page number -> boxes (fractions of the page) holding bank details, to black out."""
        return {
            page.get("page_num"): [
                block["bbox_norm"]
                for block in page.get("blocks") or []
                if block.get("bbox_norm") and _is_private(block.get("text") or "")
            ]
            for page in self._parsed(path)
        }

    def _parsed(self, path: Path) -> list[dict]:
        data = Path(path).read_bytes()
        request = {"file_sha256": hashlib.sha256(data).hexdigest(), "language": LANGUAGE}
        key = hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()

        def start(api, options):
            return api.doc_ai.parse(
                file=[("invoice.pdf", data, "application/pdf")],
                language=LANGUAGE,
                output_format="json",
                idempotency_key=f"parse-{key[:40]}",
                request_options=options,
            )

        documents = self._run("parse", request, start).get("documents") or []
        return [page for document in documents for page in document.get("pages") or []]

    def _run(self, operation: str, request: dict, start) -> dict:
        """Submit one job, wait for it and return its result, cached by what was asked."""

        def send(timeout: float) -> dict:
            try:
                options = {"timeout_in_seconds": int(timeout)}
                api = self._api()
                job = start(api, options)
                deadline = time.monotonic() + JOB_TIMEOUT_SECONDS
                while True:
                    status = api.doc_ai.get_status(job.job_id, request_options=options).status
                    if str(status).lower() in TERMINAL:
                        break
                    if time.monotonic() > deadline:
                        raise RetryableError(f"job {job.job_id} did not finish in time")
                    time.sleep(POLL_SECONDS)
                if str(status).lower() in ("failed", "rejected"):
                    raise PermanentError(f"Sarvam job {status}")
                result = api.doc_ai.get_results(job.job_id, request_options=options)
                return result.model_dump(mode="json")
            except (PermanentError, RetryableError):
                raise
            except Exception as error:
                code = _status_code(error)
                if code == 429 or (code is not None and code >= 500):
                    raise RetryableError(f"Sarvam returned {code}") from error
                if code is not None:
                    raise PermanentError(f"Sarvam returned {code}") from error
                raise

        return self._client.call(operation, request, send).response

    def extract(self, path: Path) -> Extraction:
        return read_result(self.raw(path))


def _confidence(annotation) -> float:
    if isinstance(annotation, dict):
        value = annotation.get("confidence")
        if isinstance(value, int | float):
            return float(value)
    return 0.0


def _clean(value) -> str | None:
    if value is None or isinstance(value, dict):
        return None
    text = str(value).strip()
    return text or None


def read_result(response: dict) -> Extraction:
    result = response.get("result") or {}
    notes = response.get("annotations") or {}
    fields = {}
    for name in HEADER_FIELDS:
        raw = result.get(name)
        if name == "bank_account_number" and isinstance(raw, dict):
            # Already redacted by the external client: keep only what may be stored.
            fields["bank_last4"] = Value(raw.get("last4"), 1.0, "sarvam")
            fields["bank_fingerprint"] = Value(raw.get("fingerprint"), 1.0, "sarvam")
            continue
        text = _clean(raw)
        if text:
            fields[name] = Value(text, _confidence(notes.get(name)), "sarvam")

    lines, scores = [], []
    rows = result.get("line_items") or []
    row_notes = notes.get("line_items") or []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        lines.append({k: _clean(row.get(k)) for k in LINE_FIELDS})
        note = row_notes[index] if index < len(row_notes) and isinstance(row_notes, list) else {}
        found = [_confidence(note.get(k)) for k in LINE_FIELDS if isinstance(note, dict)]
        scores += [s for s in found if s]
    return Extraction(
        fields=fields,
        lines=lines,
        line_confidence=min(scores) if scores else 0.0,
        extractor="sarvam",
    )
