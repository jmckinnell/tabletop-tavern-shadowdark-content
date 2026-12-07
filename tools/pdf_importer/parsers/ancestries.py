"""Parser for Shadowdark-style ancestry pages.

Input is the marker text produced by extract.extract_ancestry_text:

    @@ANCESTRY Dwarf
    flavor, languages, talent...
    @@SECTION POPULATION
    prose...
    @@SECTION NAMES
    d10 Part 1 Part 2
    1 Den- -dor
    @@SECTION DWARF TRINKET
    d100 Details
    1-2 Granite dwarf figurine

The trinket page (no title) continues the previous ancestry. Talents are
UUID links in Foundry, so they stay as description text.
"""

from ..textutil import lines_to_paragraphs, title_case
from .classes import _rows


def parse(text):
    """Returns (entries, warnings)."""
    entries, warnings = [], []
    current = None
    target = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("@@ANCESTRY "):
            current = {"name": line[len("@@ANCESTRY "):].strip(),
                       "_body": [], "_sections": []}
            entries.append(current)
            target = current["_body"]
        elif current is None:
            continue
        elif line.startswith("@@SECTION "):
            title = title_case(line[len("@@SECTION "):].strip())
            # The book heads Halfling's population section "HALFLINGS".
            if title.lower() == current["name"].lower() + "s":
                title = "Population"
            section = {"title": title, "lines": []}
            current["_sections"].append(section)
            target = section["lines"]
        elif line.startswith("@@NOTE "):
            current["_sections"][-1].setdefault("note", []).append(line[len("@@NOTE "):])
        else:
            target.append(line)

    for e in entries:
        e["description"] = lines_to_paragraphs(e.pop("_body"))
        tables = []
        for s in e.pop("_sections"):
            header, rows = _rows(s["lines"])
            tables.append({"title": s["title"], "header": header, "rows": rows,
                           "text": lines_to_paragraphs(s["lines"]),
                           "note": lines_to_paragraphs(s.get("note", []))})
        e["tables"] = tables
        titles = [t["title"].lower() for t in tables]
        for needed in ("population", "origins", "names"):
            if needed not in titles:
                warnings.append(f"{e['name']}: no {needed.upper()} section found")
        if not any(t.endswith("trinket") for t in titles):
            warnings.append(f"{e['name']}: no trinket table found")
        for t in tables:
            if t["title"].lower().endswith("trinket") and len(t["rows"]) != 50:
                warnings.append(f"{e['name']}: trinket table has {len(t['rows'])} rows, expected 50")
        if not e["description"]:
            warnings.append(f"{e['name']}: empty description")
    return entries, warnings
