"""Parser for Shadowdark-style class pages.

Input is the marker text produced by extract.extract_class_text:

    @@CLASS Bard
    flavor text...
    Weapons: Crossbow, dagger, mace
    Armor: Leather armor, chainmail
    Hit Points: 1d6 per level
    Languages. You know four ...
    @@SECTION BARD TALENTS
    2d6 Effect
    2 You have ADV ...

A page without an @@CLASS marker continues the previous class.
Weapons/armor/talents are UUID links in Foundry, so they stay as text in the
description; only the hit die is extracted into a real field.
"""

import re

from ..textutil import lines_to_paragraphs, title_case

_HIT_DIE = re.compile(r"^Hit Points:\s*(1d\d+)", re.IGNORECASE)
_LABEL = re.compile(r"^(Weapons|Armor|Hit Points):", re.IGNORECASE)
_ROW_START = re.compile(r"^(\d+(?:-\d+)?|\d+/\d+)\s")
_GRID = re.compile(r"^[-\d\s]+$")


def _split_body(lines):
    """Separate flavor, Weapons/Armor/Hit Points labels and feature text.

    Weapons and Armor wrap over several lines; Hit Points is always one line,
    after which the class features begin.
    """
    flavor, labels, features = [], {}, []
    current = flavor
    for line in lines:
        m = _LABEL.match(line)
        if m:
            key = m.group(1).title()
            labels[key] = [line]
            current = features if key == "Hit Points" else labels[key]
        else:
            current.append(line)
    return flavor, labels, features


def _rows(lines):
    """Group table lines into (header lines, [rows])."""
    header, rows = [], []
    for line in lines:
        m = _ROW_START.match(line)
        if m:
            rows.append([line])
        elif rows:
            rows[-1].append(line)
        else:
            header.append(line)
    return header, [" ".join(r) for r in rows]


def parse(text):
    """Returns (entries, warnings)."""
    entries, warnings = [], []
    current = None
    target = None  # list receiving lines
    section = None

    def start_class(name):
        nonlocal current, target, section
        current = {"name": title_case(name) if name.isupper() else name,
                   "_body": [], "sections": []}
        entries.append(current)
        target = current["_body"]
        section = None

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("@@CLASS "):
            start_class(line[len("@@CLASS "):].strip())
            continue
        if current is None:
            continue
        if line.startswith("@@SECTION "):
            section = {"title": title_case(line[len("@@SECTION "):].strip()),
                       "lines": []}
            current["sections"].append(section)
            target = section["lines"]
            continue
        target.append(line)

    for e in entries:
        flavor, labels, features = _split_body(e.pop("_body"))
        paragraphs = lines_to_paragraphs(flavor)
        for key in ("Weapons", "Armor", "Hit Points"):
            if key in labels:
                paragraphs.append(" ".join(labels[key]))
        paragraphs += lines_to_paragraphs(features)
        e["description"] = paragraphs
        if "Hit Points" in labels:
            m = _HIT_DIE.match(labels["Hit Points"][0])
            if m:
                e["hit_points"] = m.group(1).lower()
        if "hit_points" not in e:
            warnings.append(f"{e['name']}: no hit die found")
        for key in ("Weapons", "Armor"):
            if key not in labels:
                warnings.append(f"{e['name']}: no {key} line found")
        tables = []
        for s in e.pop("sections"):
            header, rows = _rows(s["lines"])
            tables.append({"title": s["title"], "header": header, "rows": rows,
                           "text": lines_to_paragraphs(s["lines"])})
        e["tables"] = tables
        if not any("talent" in t["title"].lower() for t in tables):
            warnings.append(f"{e['name']}: no talents table found")
    return entries, warnings
