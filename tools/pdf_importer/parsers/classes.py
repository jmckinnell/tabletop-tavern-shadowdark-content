"""Parser for Shadowdark-style class pages.

Input is the marker text produced by extract.extract_class_text:

    @@CLASS Bard
    flavor text...
    @@B Weapons: Crossbow, dagger,
    mace, shortbow
    @@B Armor: Leather armor,
    chainmail, shields
    @@B Hit Points: 1d6 per level
    @@B Languages. You know four ...
    @@B Fascinate (Focus). Make a DC 12 ...
    @@SECTION BARD TALENTS
    2d6 Effect (2 duplicate = reroll)
    2 You have ADV on downtime

"@@B" marks a line that starts in a bold font: a label or a feature heading.
A page without an @@CLASS marker continues the previous class. Optional
`titles` text (extract.extract_title_text) is attached by class name.

Each class entry carries structured fields (hit die, weapon/armor names,
languages, features, talent table, spells known, titles) so the importer can
build real Talent / Class Ability / RollTable documents and link them.
"""

import re

from ..textutil import lines_to_paragraphs, title_case

_HIT_DIE = re.compile(r"^Hit Points:\s*1?(d\d+)", re.IGNORECASE)
_LABEL = re.compile(r"^(Weapons|Armor|Hit Points):\s*(.*)$", re.IGNORECASE)
_FEATURE = re.compile(r"^(?P<name>[^.]{2,60}?)\.\s*(?P<rest>.*)$")
_ROW_START = re.compile(r"^(\d+(?:-\d+)?|\d+/\d+)\s")
_LONE_ROLL = re.compile(r"^\d+(?:-\d+)?$")
_ROLL_ROW = re.compile(r"^(\d+)(?:-(\d+))?\s+(.*)$")
_NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
_ABILITIES = {"strength": "str", "dexterity": "dex", "constitution": "con",
              "intelligence": "int", "wisdom": "wis", "charisma": "cha"}
_ACTIVE = re.compile(r"\bDC \d+\b|per day|each day|once a day|once per|\d/day",
                     re.IGNORECASE)
_DC = re.compile(r"DC (\d+) (STR|DEX|CON|INT|WIS|CHA)", re.IGNORECASE)


def _rows(lines):
    """Group table lines into (header lines, [rows]).

    Some rows print their roll vertically centered, as a line of its own
    between the wrapped lines of the text ("...rounded" / "12" / "down..."). A
    lone roll therefore takes over the preceding row's wrapped lines.
    """
    header, rows = [], []
    for line in lines:
        if _ROW_START.match(line):
            rows.append([line])
        elif _LONE_ROLL.match(line):
            moved = rows[-1][1:] if rows else []
            if rows:
                del rows[-1][1:]
            rows.append([line] + moved)
        elif rows:
            rows[-1].append(line)
        else:
            header.append(line)
    return header, [" ".join(r) for r in rows]


def _feature_paragraphs(lines):
    """Sentence-joined paragraphs; each bullet ("• x") is its own paragraph."""
    paragraphs, plain = [], []

    def flush():
        paragraphs.extend(lines_to_paragraphs(plain))
        plain.clear()

    for line in lines:
        if line.startswith("•"):
            flush()
            paragraphs.append(line)
        elif paragraphs and paragraphs[-1].startswith("•") and not plain \
                and not paragraphs[-1].endswith((".", "!", "?")):
            paragraphs[-1] += " " + line  # wrapped bullet
        else:
            plain.append(line)
    flush()
    return paragraphs


def _split_names(text):
    """'Leather armor, chainmail, shields' -> ['leather armor', ...]."""
    return [p.strip().lower() for p in re.split(r",|\band\b", text) if p.strip()]


def _parse_languages(text):
    """'You know four additional common languages and one rare language.'
    -> counts; named languages ('You know Sylvan.') -> fixed names."""
    out = {"common": 0, "rare": 0, "fixed": []}
    for n, kind in re.findall(r"\b(one|two|three|four|five)\s+(?:additional\s+)?(common|rare)",
                              text, re.IGNORECASE):
        out[kind.lower()] += _NUMBERS[n.lower()]
    if not out["common"] and not out["rare"]:
        m = re.search(r"You know (.+?)\.?$", text.strip())
        if m:
            out["fixed"] = [n.strip() for n in re.split(r",|\band\b", m.group(1)) if n.strip()]
    return out


def _dice_table(title, header, rows):
    """'d10 Effect (you may reroll duplicates)' + '1 Mad Certainty. ...' ->
    {title, formula, note, rows: [(low, high, text)]}."""
    dm = re.match(r"^(\d*)d(\d+)", header, re.IGNORECASE)
    formula = f"{dm.group(1) or 1}d{dm.group(2)}"
    note = re.sub(r"^\d*d\d+\s*(Effect|Details)\s*\(?|\)$", "", header, flags=re.IGNORECASE).strip()
    parsed = []
    for row in rows:
        m = _ROLL_ROW.match(row)
        if m:
            low = int(m.group(1))
            parsed.append((low, int(m.group(2) or low), m.group(3)))
    return {"title": title, "formula": formula,
            "note": note[:1].upper() + note[1:], "rows": parsed}


def _is_active(feature):
    return bool(_ACTIVE.search(" ".join(feature["text"])))


def parse(text, titles_text=""):
    """Returns (entries, warnings)."""
    entries, warnings = [], []
    current = None
    target = None
    section = None

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("@@CLASS "):
            name = line[len("@@CLASS "):].strip()
            current = {"name": title_case(name) if name.isupper() else name,
                       "_blocks": [], "_sections": []}
            entries.append(current)
            target, section = None, None
        elif current is None:
            continue
        elif line.startswith("@@SECTION "):
            section = {"title": title_case(line[len("@@SECTION "):].strip()), "lines": []}
            current["_sections"].append(section)
            target = section["lines"]
        elif section is None and line.startswith("@@B "):
            target = [line[4:].strip()]
            current["_blocks"].append(target)
        elif section is None:
            if not current["_blocks"]:  # flavor text before the first bold line
                current["_blocks"].append(["@@FLAVOR"])
                target = current["_blocks"][-1]
            target.append(line)
        else:
            target.append(line)

    for e in entries:
        flavor, features = [], []
        e["weapons"], e["armor"] = [], []
        for block in e.pop("_blocks"):
            head = block[0]
            if head == "@@FLAVOR":
                flavor = block[1:]
                continue
            m = _LABEL.match(head)
            if m:
                key, first = m.group(1).lower(), m.group(2)
                value = " ".join([first] + block[1:]).strip()
                if key == "hit points":
                    hm = _HIT_DIE.match(head)
                    if hm:
                        e["hit_points"] = hm.group(1).lower()
                else:
                    e[key] = value
                continue
            fm = _FEATURE.match(head)
            if not fm:
                # e.g. a bold table header ("DC Effect") inside a feature
                if features:
                    features[-1]["text"] += _feature_paragraphs([head] + block[1:])
                else:
                    warnings.append(f"{e['name']}: unreadable feature line '{head}'")
                continue
            features.append({"name": fm.group("name").strip(),
                             "text": _feature_paragraphs(
                                 ([fm.group("rest")] if fm.group("rest") else []) + block[1:])})
        e["description"] = lines_to_paragraphs(flavor)

        # Languages become class fields, not a talent.
        e["languages"] = {"common": 0, "rare": 0, "fixed": []}
        rest = []
        for f in features:
            if f["name"].lower() == "languages":
                e["languages"] = _parse_languages(" ".join(f["text"]))
            else:
                rest.append(f)
        e["features"] = rest
        for f in e["features"]:
            f["active"] = _is_active(f) and f["name"].lower() != "spellcasting"

        tables, talent_table, spells_known = [], None, None
        extra_tables = []
        for s in e.pop("_sections"):
            title = s["title"].lower()
            if any(l.startswith("@@ROW ") for l in s["lines"]):
                header = [l[len("@@HEAD "):] for l in s["lines"] if l.startswith("@@HEAD ")]
                rows = [l[len("@@ROW "):].replace(" | ", " ", 1)
                        for l in s["lines"] if l.startswith("@@ROW ")]
                s["lines"] = [l for l in s["lines"] if not l.startswith("@@")]
            else:
                header, rows = _rows(s["lines"])
            table = {"title": s["title"], "header": header, "rows": rows,
                     "text": lines_to_paragraphs(s["lines"])}
            if title == f"{e['name'].lower()} talents":
                talent_table = table
            elif header and re.match(r"^Weapon\s+Cost", header[0]):
                continue  # a weapon table (Pseudopod): imported with --type weapons
            elif title.endswith("spells known"):
                spells_known = table
            elif header and re.match(r"^\d*d\d+\s+Effect|^\d*d\d+\s+Details", header[0], re.IGNORECASE):
                # A second dice table of talents (Wyrdling's Corruption): kept
                # as its own roll table rather than description text.
                extra_tables.append(_dice_table(s["title"], header[0], rows))
            else:
                tables.append(table)
        e["tables"] = tables
        e["extra_tables"] = extra_tables
        if talent_table:
            note = re.sub(r"^\d*d\d+\s*Effect\s*\(?|\)$", "", " ".join(talent_table["header"])).strip()
            e["talent_table"] = {"formula": "2d6", "note": note, "rows": []}
            for row in talent_table["rows"]:
                m = _ROLL_ROW.match(row)
                if m:
                    low = int(m.group(1))
                    e["talent_table"]["rows"].append((low, int(m.group(2) or low), m.group(3)))
        else:
            warnings.append(f"{e['name']}: no talents table found")

        # Spellcasting: a Spells Known table plus the "Spellcasting." feature.
        if spells_known:
            sc = next((f for f in e["features"] if f["name"].lower() == "spellcasting"), None)
            body = " ".join(sc["text"]) if sc else ""
            am = re.search(r"use your (\w+) modifier", body, re.IGNORECASE)
            lm = re.search(r"cast (\w+) spells", body, re.IGNORECASE)
            known = {}
            for row in spells_known["rows"]:
                cells = row.split()
                known[int(cells[0])] = [None if c == "-" else int(c) for c in cells[1:]]
            e["spellcasting"] = {
                "ability": _ABILITIES.get(am.group(1).lower(), "") if am else "",
                "list": lm.group(1).lower() if lm else "",
                "known": known,
            }
            if not am:
                warnings.append(f"{e['name']}: spellcasting ability not found")
        if "hit_points" not in e:
            warnings.append(f"{e['name']}: no hit die found")
        if not e["weapons"]:
            warnings.append(f"{e['name']}: no Weapons line found")
        if not e["armor"]:
            warnings.append(f"{e['name']}: no Armor line found")

    _attach_titles(entries, titles_text, warnings)
    return entries, warnings


def _attach_titles(entries, titles_text, warnings):
    by_class, current = {}, None
    for raw in titles_text.splitlines():
        line = raw.strip()
        if line.startswith("@@TITLES "):
            current = by_class.setdefault(line[9:].strip().lower(), [])
        elif line.startswith("@@TROW ") and current is not None:
            level, lawful, chaotic, neutral = [c.strip() for c in line[7:].split("|")]
            lo, hi = level.split("-")
            current.append({"from": int(lo), "to": int(hi), "lawful": lawful,
                            "chaotic": chaotic, "neutral": neutral})
    if not by_class:
        return
    for e in entries:
        titles = by_class.get(e["name"].lower())
        if titles:
            e["titles"] = titles
        else:
            warnings.append(f"{e['name']}: no titles found")
