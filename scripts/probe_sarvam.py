"""One real Sarvam Extract call on a fictional invoice, saved to docs/api-probes/.

EXTERNAL_CALLS=live uv run python -m scripts.probe_sarvam
"""

import json
import tempfile
from datetime import date
from pathlib import Path

from app.demo.invoice_pdf import Line, Sheet, render, scanned
from app.extraction.sarvam import SarvamExtractor, read_result
from app.settings import ROOT, get_settings

sheet = Sheet(
    "Cascade Freight", "CF-0001", date(2026, 12, 1),
    (Line("Linehaul Seattle to Boise", "1875.00", "1", "load", "1875.00"),),
    po="PO-0001", shipment="PRO 100001",
)  # fmt: skip
path = Path(tempfile.mkdtemp()) / "probe.pdf"
path.write_bytes(scanned(render(sheet)))
response = SarvamExtractor(get_settings()).raw(path)
out = ROOT / "docs" / "api-probes" / "sarvam-extract.json"
out.write_text(json.dumps(response, indent=2) + "\n", encoding="utf-8")
print(json.dumps(response, indent=1)[:3500])
print(read_result(response))
