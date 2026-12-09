"""Keep keys, passwords and request headers out of anything shown, stored or logged.

A library error can quote the header it refused, key and all. Every error message goes
through `scrub` before it leaves the code that caught it (DECISIONS.md D-83). It is for error
messages only: an invoice may well print "Authorization: ..." and must be read as written.
"""

import re

HIDDEN = "[hidden]"

# Filled in by Settings with every secret it reads.
_known: set[str] = set()

_HEADERS = (
    re.compile(r"(?i)(header (?:value|name)\s+)b?(['\"]).*?(?:(?<!\\)\2|$)", re.DOTALL),
    re.compile(r"(?i)(\bbearer\s+)[^\s'\",}]+"),
    re.compile(r"(?i)(\bpostgres(?:ql)?(?:\+\w+)?://)[^\s'\"]+"),
    re.compile(
        r"(?i)((?:authorization|api[-_]subscription[-_]key|x-api-key)['\"]?\s*[:=]\s*)"
        r"b?(['\"]?)(?!bearer\b)[^'\",}\r\n]+\2"
    ),
)


def remember(secret: str) -> None:
    # Very short values would blank out ordinary words.
    if len(secret) >= 6:
        _known.add(secret)


def scrub(text: str) -> str:
    for secret in sorted(_known, key=len, reverse=True):
        text = text.replace(secret, HIDDEN)
    for pattern in _HEADERS:
        text = pattern.sub(lambda m: m[1] + HIDDEN, text)
    return text
