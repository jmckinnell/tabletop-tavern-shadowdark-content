"""Generic prose parser for heading + paragraphs content: classes,
ancestries, backgrounds, deities, patrons, and magic items.

Splits the text on all-caps headings; everything until the next heading
becomes the entry's description. For classes, a few cheap fields (hit
die) are also extracted; everything else (talent tables, titles,
weapon/armor training) stays in the description text for manual linking
inside Foundry, since those are UUID references the PDF cannot provide.
"""

import re

from ..textutil import is_heading, lines_to_paragraphs, title_case

_HIT_DIE = re.compile(r"\b(1d\d+)\b.{0,40}\b(?:per\s+level|hit\s+points?)", re.IGNORECASE)
_HIT_DIE_ALT = re.compile(r"hit\s+points?\D{0,20}(1d\d+)", re.IGNORECASE)


def parse(text):
    """Returns (entries, warnings)."""
    entries = []
    warnings = []
    current = None
    body: list[str] = []

    def flush():
        nonlocal current
        if not current:
            return
        current["description"] = lines_to_paragraphs(body)
        if not current["description"]:
            warnings.append(f"{current['name']}: empty description (stray heading?)")
        joined = " ".join(body)
        m = _HIT_DIE.search(joined) or _HIT_DIE_ALT.search(joined)
        if m:
            current["hit_points"] = m.group(1)
        entries.append(current)
        current = None

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            if current:
                body.append("")  # paragraph break
            continue
        if is_heading(line):
            flush()
            current = {"name": title_case(line)}
            body = []
            continue
        if current is not None:
            body.append(line)
    flush()
    return entries, warnings
