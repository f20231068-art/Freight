"""S1 file checks and S4 reading: cheapest reliable tool first (LOGIC section 2)."""

from dataclasses import dataclass
from pathlib import Path

import pdfplumber

from app.external import Redactor
from app.extraction.schema import Extraction
from app.extraction.text_layer import read_text

MAX_BYTES = 20 * 1024 * 1024
MAX_PAGES = 20
TEXT_LAYER_MIN = 20
# D-12: escalate when a required field is below its own threshold.
THRESHOLDS = {
    "vendor_name": 0.85,
    "invoice_number": 0.90,
    "invoice_date": 0.85,
    "total_amount": 0.90,
    "currency": 0.85,
}


class FileProblem(Exception):
    def __init__(self, rule: str, words: str):
        super().__init__(words)
        self.rule = rule
        self.words = words


class ReadingFailed(Exception):
    pass


@dataclass(frozen=True)
class FileInfo:
    pages: int
    text: str

    @property
    def has_text_layer(self) -> bool:
        return len(self.text.strip()) > TEXT_LAYER_MIN


def inspect(path: Path) -> FileInfo:
    data = Path(path).read_bytes()
    if not data:
        raise FileProblem("INTAKE_EMPTY_FILE", "The file is empty")
    if not data.startswith(b"%PDF-"):
        raise FileProblem("INTAKE_UNSUPPORTED_FILE", "The file is not a PDF")
    if len(data) > MAX_BYTES:
        raise FileProblem("FILE_TOO_LARGE", "The file is larger than 20 MB")
    try:
        with pdfplumber.open(path) as pdf:
            pages = len(pdf.pages)
            if pages > MAX_PAGES:
                raise FileProblem("FILE_TOO_LARGE", f"The file has {pages} pages")
            text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    except FileProblem:
        raise
    except Exception as error:
        if "password" in f"{type(error).__name__} {error!r}".lower() or b"/Encrypt" in data:
            raise FileProblem("FILE_ENCRYPTED", "The PDF is password-protected") from error
        raise FileProblem("FILE_CORRUPT", "The PDF could not be opened") from error
    return FileInfo(pages, text)


def weak_fields(extraction: Extraction) -> list[str]:
    return [k for k, limit in THRESHOLDS.items() if extraction.get(k).confidence < limit]


def read(path: Path, info: FileInfo, redactor: Redactor, tier2) -> tuple[Extraction, str]:
    """(values, how they were read). `tier2` is a SarvamExtractor or None."""
    first = read_text(info.text, redactor) if info.has_text_layer else Extraction()
    first.pages = info.pages
    weak = weak_fields(first) + ([] if first.lines else ["line items"])
    if info.has_text_layer and not weak:
        return first, "Read from the text layer"

    why = "Scanned page" if not info.has_text_layer else "Text layer was not enough"
    if tier2 is not None:
        try:
            second = tier2.extract(path)
        except Exception as error:
            if not info.has_text_layer:
                raise ReadingFailed(str(error)) from error
            return first, f"Read from the text layer. Document AI was unavailable: {error}"
        for name, value in second.fields.items():
            if value.confidence > first.get(name).confidence:
                first.fields[name] = value
        if second.lines and second.line_confidence >= first.line_confidence:
            first.lines, first.line_confidence = second.lines, second.line_confidence
        first.extractor = "sarvam" if not info.has_text_layer else "text_layer+sarvam"
        return first, f"{why}, read by Sarvam document AI"
    if not info.has_text_layer:
        raise ReadingFailed("This is a scan and no document AI is configured")
    return first, "Read from the text layer"
