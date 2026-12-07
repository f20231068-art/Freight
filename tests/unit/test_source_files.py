"""A stray control character once turned a regex word boundary into a backspace."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
ALLOWED = {9, 10, 13}  # tab, line feed, carriage return


def test_no_control_characters_in_source_files():
    bad = [
        str(path.relative_to(ROOT))
        for folder in ("app", "tests", "evals", "migrations", "scripts", "docs")
        for path in (ROOT / folder).rglob("*")
        if path.suffix in {".py", ".md", ".json"}
        and any(byte < 32 and byte not in ALLOWED for byte in path.read_bytes())
    ]
    assert bad == []
