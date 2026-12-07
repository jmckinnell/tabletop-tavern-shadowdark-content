"""Parser for deity and patron pages.

Input is the marker text from extract.extract_god_text:

    @@ENTRY Madeera the Covenant
    @@SUBTITLE LAWFUL GODDESS
    flavor...
    @@SECTION TENETS
    1. All things bear a True Name ...
    @@SECTION IN THE REACHES
    lore...
    @@SECTION SPELL PENANCE
    @@HEAD Spell Tier | Details
    @@ROW 1 | Cleanse all rust...

Used for both `deities` and `patrons`.
"""

import re

from ..textutil import lines_to_paragraphs, title_case

_NUMBERED = re.compile(r"^\d+\.\s")


def _join_numbered(lines):
    """'1. text' items wrap over several lines: start a new paragraph per item."""
    if not any(_NUMBERED.match(l) for l in lines):
        return lines_to_paragraphs(lines)
    items = []
    for l in lines:
        if _NUMBERED.match(l) or not items:
            items.append(l)
        else:
            items[-1] += " " + l
    return items


def parse(text):
    """Returns (entries, warnings)."""
    entries, warnings = [], []
    current = None
    target = None
    section = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("@@ENTRY "):
            current = {"name": line[8:].strip(), "subtitle": "", "_body": [],
                       "_sections": []}
            entries.append(current)
            target, section = current["_body"], None
        elif current is None:
            continue
        elif line.startswith("@@SUBTITLE "):
            current["subtitle"] = line[11:].strip()
        elif line.startswith("@@SECTION "):
            section = {"title": title_case(line[10:].strip()), "lines": [],
                       "header": [], "rows": []}
            current["_sections"].append(section)
            target = section["lines"]
        elif line.startswith("@@HEAD "):
            section["header"] = [c.strip() for c in line[7:].split("|")]
        elif line.startswith("@@ROW "):
            section["rows"].append([c.strip() for c in line[6:].split("|")])
        else:
            target.append(line)

    for e in entries:
        paragraphs = lines_to_paragraphs(e.pop("_body"))
        if e["subtitle"]:
            paragraphs.insert(0, e["subtitle"].capitalize())
        # "LAWFUL GODDESS" -> alignment "lawful" (deities only; patrons have none)
        first = e["subtitle"].split(" ")[0].lower()
        if first in ("lawful", "neutral", "chaotic"):
            e["alignment"] = first
        e["description"] = paragraphs
        tables = []
        for s in e.pop("_sections"):
            tables.append({"title": s["title"], "cells_header": s["header"],
                           "cells": s["rows"], "text": _join_numbered(s["lines"]),
                           "header": [], "rows": []})
        e["tables"] = tables
        if not any(t["cells"] for t in tables):
            warnings.append(f"{e['name']}: no table found")
        if not e["description"]:
            warnings.append(f"{e['name']}: empty description")
        for t in tables:
            if t["cells"] and any(len(r) != len(t["cells_header"]) for r in t["cells"]):
                warnings.append(f"{e['name']}: {t['title']} has rows that don't match the header")
    return entries, warnings
