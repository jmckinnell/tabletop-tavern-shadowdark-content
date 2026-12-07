"""Small shared text helpers used by the parsers."""

import html
import re

# A heading in Shadowdark books: an all-caps line like "GOBLIN" or
# "CURE WOUNDS". Allows digits and simple punctuation, no lowercase.
HEADING_RE = re.compile(r"^[A-Z][A-Z0-9'’\-, ]{1,60}$")

# Lines that look like page furniture rather than content headings.
_JUNK_RE = re.compile(r"^(PAGE\s+\d+|\d+)$")


def is_heading(line: str) -> bool:
    line = line.strip()
    return bool(HEADING_RE.match(line)) and not _JUNK_RE.match(line)


def title_case(name: str) -> str:
    small = {"of", "the", "and", "a", "an", "in", "on", "to"}
    words = name.strip().lower().split()
    out = []
    for i, w in enumerate(words):
        out.append(w if (w in small and i > 0) else w.capitalize())
    return " ".join(out)


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "entry"


def paragraphs_to_html(paragraphs: list[str]) -> str:
    return "".join(
        f"<p>{html.escape(p.strip())}</p>" for p in paragraphs if p and p.strip()
    )


def lines_to_paragraphs(lines: list[str]) -> list[str]:
    """Join consecutive non-empty lines into paragraphs.

    PDF extraction yields one line per visual line; a sentence that does not
    end with terminal punctuation is assumed to continue on the next line.
    """
    paragraphs: list[str] = []
    current: list[str] = []
    for line in lines:
        line = line.strip()
        if not line:
            if current:
                paragraphs.append(" ".join(current))
                current = []
            continue
        current.append(line)
        if line.endswith((".", "!", "?", ":")):
            paragraphs.append(" ".join(current))
            current = []
    if current:
        paragraphs.append(" ".join(current))
    return paragraphs
