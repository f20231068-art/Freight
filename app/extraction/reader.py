"""S1 file checks and S4 reading. Document AI reads every PDF (DECISIONS.md D-73)."""

from dataclasses import dataclass
from pathlib import Path

import pdfplumber

from app.extraction.schema import Extraction
from app.scrub import scrub

MAX_BYTES = 20 * 1024 * 1024
MAX_PAGES = 20
TEXT_LAYER_MIN = 20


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


def read(path: Path, info: FileInfo, document_ai) -> tuple[Extraction, str]:
    """(values, how they were read). No value is ever taken from the PDF's own text."""
    if document_ai is None:
        raise ReadingFailed("Sarvam is not set up: add SARVAM_API_KEY, then try again")
    try:
        found = document_ai.extract(path)
    except Exception as error:
        raise ReadingFailed(scrub(f"Sarvam could not read it: {error}")) from None
    # An empty answer is a failed reading, not a document with everything missing.
    if not any(found.get(k).text for k in ("vendor_name", "invoice_number", "total_amount")):
        raise ReadingFailed("Sarvam found no invoice values on this document")
    found.pages = info.pages
    return found, "Read by Sarvam document AI"
