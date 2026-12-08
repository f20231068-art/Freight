"""Base for every outside call (Sarvam, OpenRouter, Gmail).

Modes (DECISIONS.md D-20):
  replay  cached responses only; a miss is an error and nothing touches the network
  live    serve a cacheable call from cache, otherwise send and store it
  record  always send and overwrite the cache

Retries (D-19): one attempt, then up to three more after 2 s, 8 s and 30 s.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

from app.external.cache import CallCache, request_key
from app.external.redact import Redactor
from app.scrub import scrub
from app.settings import ExternalMode, Settings

RETRY_DELAYS = (2.0, 8.0, 30.0)


class RetryableError(Exception):
    """Raised by a send function for a failure worth trying again."""


class PermanentError(Exception):
    """Raised by a send function for a failure that retrying cannot fix."""


class ReplayMiss(Exception):
    pass


class ExternalCallFailed(Exception):
    def __init__(self, service: str, operation: str, attempts: int, cause: Exception):
        self.service = service
        self.operation = operation
        self.attempts = attempts
        self.cause = cause
        tries = "1 attempt" if attempts == 1 else f"{attempts} attempts"
        super().__init__(
            scrub(f"{service} {operation} failed after {tries}: {type(cause).__name__}: {cause}")
        )


@dataclass(frozen=True)
class CallResult:
    response: Any
    from_cache: bool
    attempts: int


def is_retryable(error: Exception) -> bool:
    if isinstance(error, PermanentError):
        return False
    if isinstance(error, RetryableError | httpx.TransportError | TimeoutError | ConnectionError):
        return True
    if isinstance(error, httpx.HTTPStatusError):
        status = error.response.status_code
        return status == 429 or status >= 500
    return False


class ExternalClient:
    def __init__(
        self,
        service: str,
        *,
        mode: ExternalMode,
        cache: CallCache,
        redactor: Redactor,
        bypass_cache: bool = False,
        timeout: float = 60.0,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.service = service
        self.mode = mode
        self.cache = cache
        self.redactor = redactor
        self.bypass_cache = bypass_cache
        self.timeout = timeout
        self._sleep = sleep

    @classmethod
    def from_settings(cls, service: str, settings: Settings, **kwargs) -> "ExternalClient":
        return cls(
            service,
            mode=settings.external_calls,
            cache=CallCache(settings.call_cache_dir),
            redactor=Redactor(settings.bank_fingerprint_key.get_secret_value()),
            bypass_cache=settings.external_cache_bypass,
            **kwargs,
        )

    def call(
        self,
        operation: str,
        request: dict,
        send: Callable[[float], Any],
        *,
        cacheable: bool = True,
    ) -> CallResult:
        """Run one logical call.

        `send` receives the timeout in seconds and returns JSON-serialisable data. `cacheable`
        is False for calls whose answer changes over time (such as polling for new mail): live
        mode then always sends, while record and replay still store and serve a fixture.

        The response is redacted before it is stored or returned.
        """
        key = request_key(self.service, operation, request)

        use_cached = self.mode == "replay" or (
            self.mode == "live" and cacheable and not self.bypass_cache
        )
        if use_cached:
            entry = self.cache.get(self.service, operation, key)
            if entry is not None:
                return CallResult(entry["response"], from_cache=True, attempts=0)
            if self.mode == "replay":
                raise ReplayMiss(
                    f"No recorded response for {self.service} {operation} ({key[:12]}). "
                    "Record it with EXTERNAL_CALLS=record."
                )

        response, attempts = self._send_with_retry(operation, send)
        response = self.redactor(response)
        if self.mode == "record" or cacheable:
            self.cache.put(self.service, operation, key, self.redactor(request), response)
        return CallResult(response, from_cache=False, attempts=attempts)

    def _send_with_retry(self, operation: str, send: Callable[[float], Any]) -> tuple[Any, int]:
        attempts = 0
        while True:
            attempts += 1
            try:
                return send(self.timeout), attempts
            except Exception as error:
                if not is_retryable(error) or attempts > len(RETRY_DELAYS):
                    raise ExternalCallFailed(self.service, operation, attempts, error) from None
                self._sleep(RETRY_DELAYS[attempts - 1])
