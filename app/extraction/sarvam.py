"""Sarvam Document AI Extract (tier 2): an async job that is submitted, polled and fetched.

Shapes follow the sarvamai 0.1.50 SDK and the recorded probe in docs/api-probes/.
"""

import hashlib
import json
import time
from pathlib import Path

from app.external import ExternalClient
from app.external.client import PermanentError, RetryableError
from app.extraction.schema import HEADER_FIELDS, LINE_FIELDS, Extraction, Value
from app.settings import Settings

LANGUAGE = "en-IN"
POLL_SECONDS = 3.0
JOB_TIMEOUT_SECONDS = 180.0
TERMINAL = {"completed", "partially_completed", "failed", "rejected"}


def schema_json() -> str:
    def strings(fields: dict) -> dict:
        return {k: {"type": "string", "description": v} for k, v in fields.items()}

    properties = strings(HEADER_FIELDS)
    properties["line_items"] = {
        "type": "array",
        "description": "Every charge line in the table, in order. Exclude subtotal and tax rows.",
        "items": {"type": "object", "properties": strings(LINE_FIELDS)},
    }
    return json.dumps({"type": "object", "properties": properties})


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

        def send(timeout: float) -> dict:
            try:
                options = {"timeout_in_seconds": int(timeout)}
                api = self._api()
                job = api.doc_ai.extract(
                    file=[("invoice.pdf", data, "application/pdf")],
                    schema=schema_json(),
                    language=LANGUAGE,
                    output_format="json",
                    mode="basic",
                    idempotency_key=f"inv-{key[:40]}",
                    request_options=options,
                )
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

        return self._client.call("extract", request, send).response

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
