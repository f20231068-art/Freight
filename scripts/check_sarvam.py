"""Send every sample PDF to Sarvam and compare what comes back with what is printed.

    uv run python scripts/check_sarvam.py

Real, paid calls for any file not already cached in var/call_cache. The samples are generated and
fictional. Documents a person added to the app are not sent.
"""

import re
import sys
import tempfile
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from app.demo.invoice_pdf import Sheet, render, scanned
from app.demo.seed import sheets
from app.extraction.normalise import parse_date
from app.extraction.sarvam import SarvamExtractor
from app.settings import get_settings

settings = get_settings().model_copy(update={"external_calls": "live"})
today = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date.today()


def plain(text) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def amount(text) -> Decimal | None:
    try:
        return Decimal(re.sub(r"[^0-9.\-]", "", str(text or "")))
    except InvalidOperation:
        return None


def total(sheet: Sheet) -> Decimal:
    if sheet.total:
        return Decimal(sheet.total)
    return sum((Decimal(x.amount) for x in sheet.lines), Decimal(sheet.tax or 0))


def check(sheet: Sheet, found) -> list[str]:
    wrong = []

    def same(name, expected, got):
        if expected != got:
            wrong.append(f"{name}: printed {expected!r}, read {got!r}")

    get = lambda key: found.get(key).text  # noqa: E731
    same("vendor", plain(sheet.vendor), plain(get("vendor_name")))
    same("number", plain(sheet.number), plain(get("invoice_number")))
    same("date", sheet.issued, parse_date(get("invoice_date") or ""))
    same("po", plain(sheet.po), plain(get("po_number")))
    same("total", total(sheet), amount(get("total_amount")))
    same("kind", plain(sheet.title), plain(get("document_type")))
    same(
        "lines",
        [Decimal(x.amount) for x in sheet.lines],
        [amount(x.get("amount")) for x in found.lines],
    )
    return wrong


history, uploads = sheets(today)
samples = {**history, **uploads}
extractor = SarvamExtractor(settings)
THRESHOLD_FIELDS = (
    "vendor_name",
    "invoice_number",
    "invoice_date",
    "total_amount",
    "po_number",
)
lowest: dict[str, list[float]] = {}
bad = 0

with tempfile.TemporaryDirectory() as folder:
    for name, sheet in samples.items():
        path = Path(folder) / "sample.pdf"
        saved = Path("demo_invoices") / f"{name}.pdf"
        if name in uploads and saved.exists():
            path = saved
        else:
            content = render(sheet)
            path.write_bytes(scanned(content) if "scanned" in name else content)
        try:
            found = extractor.extract(path)
        except Exception as error:
            bad += 1
            print(f"FAILED  {name}: {error}")
            continue
        wrong = check(sheet, found)
        bad += bool(wrong)
        scores = {
            key: found.get(key).confidence
            for key in THRESHOLD_FIELDS
            if found.get(key).text
        }
        for key, score in {**scores, "lines": found.line_confidence}.items():
            lowest.setdefault(key, []).append(score)
        shown = " ".join(f"{k}={v:.2f}" for k, v in scores.items())
        mark = "WRONG " if wrong else "ok    "
        print(f"{mark}  {name:28} {shown} lines={found.line_confidence:.2f}")
        for problem in wrong:
            print(f"          {problem}")

print(f"\n{len(samples) - bad} of {len(samples)} read exactly as printed.")
for key, values in lowest.items():
    print(f"{key:15} confidence {min(values):.2f} to {max(values):.2f}")
