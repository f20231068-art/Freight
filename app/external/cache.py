"""File-per-call cache keyed by a hash of the request.

The request description passed in must not contain credentials. Files are put in it as their
SHA-256, never as bytes.
"""

import hashlib
import json
import os
import tempfile
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path


def _default(value):
    if isinstance(value, Decimal):
        return str(value)
    raise TypeError(f"not cacheable: {type(value).__name__}")


def request_key(service: str, operation: str, request: dict) -> str:
    canonical = json.dumps(
        {"service": service, "operation": operation, "request": request},
        sort_keys=True,
        separators=(",", ":"),
        default=_default,
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


class CallCache:
    def __init__(self, directory: Path):
        self.directory = Path(directory)

    def path(self, service: str, operation: str, key: str) -> Path:
        return self.directory / service / operation / f"{key}.json"

    def get(self, service: str, operation: str, key: str) -> dict | None:
        path = self.path(service, operation, key)
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def put(self, service: str, operation: str, key: str, request: dict, response) -> Path:
        path = self.path(service, operation, key)
        path.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "service": service,
            "operation": operation,
            "recorded_at": datetime.now(UTC).isoformat(),
            "request": request,
            "response": response,
        }
        text = json.dumps(entry, indent=2, sort_keys=True, default=_default)
        # Write then rename, so a crash never leaves a half-written entry.
        handle, temp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(text)
        os.replace(temp, path)
        return path
