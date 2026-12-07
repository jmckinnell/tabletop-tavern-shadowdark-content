"""Text extraction from PDFs.

RPG books are almost always laid out in two columns. pdfplumber extracts
text in reading order only within a crop box, so each page is sliced into
vertical columns and the columns are concatenated left-to-right.
"""

import re


def parse_page_spec(spec: str, max_pages: int) -> list[int]:
    """'12-15,20' -> [12, 13, 14, 15, 20] (1-based, clamped to document)."""
    pages: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        m = re.fullmatch(r"(\d+)\s*-\s*(\d+)", part)
        if m:
            pages.extend(range(int(m.group(1)), int(m.group(2)) + 1))
        elif part.isdigit():
            pages.append(int(part))
        else:
            raise ValueError(f"Bad page spec: {part!r}")
    return [p for p in pages if 1 <= p <= max_pages]


def extract_text(pdf_path: str, pages: str | None = None, columns: int = 2) -> str:
    try:
        import pdfplumber
    except ImportError as exc:
        raise SystemExit(
            "pdfplumber is not installed. Run: py -m pip install -r tools/requirements.txt"
        ) from exc

    chunks: list[str] = []
    with pdfplumber.open(pdf_path) as pdf:
        page_numbers = (
            parse_page_spec(pages, len(pdf.pages))
            if pages
            else list(range(1, len(pdf.pages) + 1))
        )
        for number in page_numbers:
            page = pdf.pages[number - 1]
            if columns <= 1:
                chunks.append(page.extract_text() or "")
                continue
            col_width = page.width / columns
            for i in range(columns):
                box = (i * col_width, 0, (i + 1) * col_width, page.height)
                crop = page.crop(box)
                chunks.append(crop.extract_text() or "")
    return "\n".join(chunks)
