"""Parser for the d100 background table.

Expected shape (full-width single column, grouped under biome headings):

    d100/d12 Desert
    01 Alkeshi. You have helpful contacts in the City-State of Alkesh
    ...
    Swamp
    13 Stilt Orcs. Reclusive orcs raised you to thrive in the swamps

Each row becomes one background: name = text before the first period,
description = the rest. The biome and roll are kept on the entry but the
Foundry Background item has no field for them.
"""

import re

from ..textutil import lines_to_paragraphs

_ROW = re.compile(r"^(\d{2}(?:-\d{2})?)\s+([^.]+)\.\s*(.*)$")
_FIRST_HEADING = re.compile(r"^d100(?:/d\d+)?\s+(.+)$", re.IGNORECASE)
_SKIP = re.compile(r"^(BACKGROUNDS|\d+)$")


def parse(text):
    """Returns (entries, warnings)."""
    entries, warnings = [], []
    biome = ""
    current = None

    for raw in text.splitlines():
        line = raw.strip()
        if not line or _SKIP.match(line):
            continue
        m = _FIRST_HEADING.match(line)
        if m:
            biome = m.group(1).strip()
            continue
        m = _ROW.match(line)
        if m:
            roll, name, rest = m.groups()
            current = {"name": name.strip(), "roll": roll, "biome": biome,
                       "_lines": [rest] if rest else []}
            entries.append(current)
            continue
        # Short line without a roll or sentence: a biome heading ("Swamp").
        if len(line) <= 30 and "." not in line:
            biome = line
            current = None
        elif current is not None:
            current["_lines"].append(line)

    seen = set()
    for e in entries:
        e["description"] = lines_to_paragraphs(e.pop("_lines"))
        if not e["description"]:
            warnings.append(f"{e['name']}: empty description")
        if e["name"] in seen:
            warnings.append(f"{e['name']}: duplicate background name")
        seen.add(e["name"])
    return entries, warnings
