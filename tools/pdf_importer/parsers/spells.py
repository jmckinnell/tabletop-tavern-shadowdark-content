"""Parser for Shadowdark spells.

Expected shape:

    CURE WOUNDS
    Tier 1, priest
    Duration: Instant
    Range: Close
    Your touch restores ebbing life. Roll a number of d6s...
"""

import re

from ..textutil import is_heading, lines_to_paragraphs, title_case

_TIER = re.compile(r"^Tier\s+(\d+)\s*,\s*(.+)$", re.IGNORECASE)
_DURATION = re.compile(r"^Duration:\s*(.+)$", re.IGNORECASE)
_RANGE = re.compile(r"^Range:\s*(.+)$", re.IGNORECASE)

# Values the Shadowdark system uses for spell range ("touch" is its own value).
_RANGES = {"self": "self", "close": "close", "near": "near", "far": "far",
           "touch": "touch", "unlimited": "unlimited",
           "on the same plane": "samePlane"}

_TIMED = re.compile(r"^(\d+)\s+(round|turn|minute|hour|day)s?", re.IGNORECASE)
# Dice ("1d8 days") and long spans ("1 week") have no numeric slot in the
# system's duration, so they are kept as a unit with value -1 / converted.
_DICE_TIMED = re.compile(r"^\d+d\d+\s+(round|turn|minute|hour|day)s?", re.IGNORECASE)
_LONG = re.compile(r"^(\d+)\s+(week|year)s?", re.IGNORECASE)
_LONG_DAYS = {"week": 7, "year": 365}

# "TIER 3" on its own line starts a bullet index of spell names, not a spell.
_INDEX = re.compile(r"^TIER\s+\d+$")
_PAGE_NUM = re.compile(r"^\d+$")
# "wizard (C)" -> class "wizard"; the alignment qualifier is dropped.
_ALIGN = re.compile(r"\s*\([lnc]\)\s*$", re.IGNORECASE)


def _parse_duration(text, name, warnings):
    t = text.strip().lower().rstrip(".")
    if t.startswith("instant"):
        return {"type": "instant", "value": -1}
    if "focus" in t:
        return {"type": "focus", "value": -1}
    if "permanent" in t:
        return {"type": "permanent", "value": -1}
    m = _DICE_TIMED.match(t)
    if m:
        return {"type": m.group(1).lower() + "s", "value": -1}
    m = _LONG.match(t)
    if m:
        return {"type": "days", "value": int(m.group(1)) * _LONG_DAYS[m.group(2).lower()]}
    m = _TIMED.match(t)
    if m:
        return {"type": m.group(2).lower() + "s", "value": int(m.group(1))}
    warnings.append(f"{name}: duration '{text}' not recognized, stored as instant - fix in JSON")
    return {"type": "instant", "value": -1}


# Summoned-creature stat blocks end in "AL N, LV 8", which looks like a heading.
_STAT_TAIL = re.compile(r"^AL\s+[LNC],\s+LV\b")


def _is_name_line(line):
    return is_heading(line) and not _INDEX.match(line) and not _STAT_TAIL.match(line)


def _starts_spell(lines, i):
    """True if lines[i] begins a spell name: one or more all-caps lines
    (names wrap, e.g. PROTECTION / FROM EVIL) followed by a 'Tier N' line.
    Rejects stat-block lines like 'AL N, LV 8' that merely look like headings."""
    j = i
    while j < len(lines) and _is_name_line(lines[j]):
        j += 1
    return j > i and j < len(lines) and bool(_TIER.match(lines[j]))


_CHOOSE = re.compile(r"can choose", re.IGNORECASE)
_TERMINAL = (".", "!", "?", ":", ")")


def _strip_section_intro(body):
    """Drop a class-section intro from the end of a spell's body.

    Each section ends with its own heading and blurb ("Priest" / "Law" /
    "Priests who worship a lawful deity can choose from the below spells...")
    before the TIER index, and it would otherwise be glued onto the last
    spell of the previous section.
    """
    k = next((i for i in range(len(body) - 1, max(len(body) - 10, -1), -1)
              if _CHOOSE.search(body[i])), None)
    if k is None:
        return body
    start = k
    while start > 0 and not body[start - 1].endswith(_TERMINAL) and k - start < 4:
        start -= 1
    while start > 0 and len(body[start - 1]) <= 12 and not body[start - 1].endswith(_TERMINAL):
        start -= 1
    return body[:start]


def parse(text):
    """Returns (entries, warnings)."""
    entries = []
    warnings = []
    by_key = {}
    current = None
    body: list[str] = []

    def flush():
        nonlocal current
        if not current:
            return
        current["description"] = lines_to_paragraphs(body)
        if current.pop("_dice_note", None):
            current["description"].insert(0, current.pop("_dice_text"))
        if "tier" not in current:
            warnings.append(f"{current['name']}: no 'Tier N, class' line found")
        # The same spell is often printed once per class/alignment: merge them.
        key = (current["name"], current.get("tier"))
        prior = by_key.get(key)
        if prior:
            for c in current.get("classes", []):
                if c not in prior["classes"]:
                    prior["classes"].append(c)
        else:
            by_key[key] = current
            entries.append(current)
        current = None

    lines = [raw.strip() for raw in text.splitlines()]
    lines = [l for l in lines if l and not _PAGE_NUM.match(l)]
    in_index = False
    i = 0
    while i < len(lines):
        line = lines[i]
        if _INDEX.match(line):
            if current is not None:
                body[:] = _strip_section_intro(body)
            flush()
            in_index = True
            i += 1
            continue
        if _starts_spell(lines, i):
            flush()
            in_index = False
            names = []
            while not _TIER.match(lines[i]):
                names.append(lines[i])
                i += 1
            current = {"name": title_case(" ".join(names))}
            body = []
            continue
        i += 1
        if current is None or in_index:
            continue
        m = _TIER.match(line)
        if m:
            current["tier"] = int(m.group(1))
            classes = []
            for c in m.group(2).split(","):
                c = _ALIGN.sub("", c.strip().lower())
                if c and c not in classes:
                    classes.append(c)
            current["classes"] = classes
            continue
        m = _DURATION.match(line)
        if m:
            current["duration"] = _parse_duration(m.group(1), current["name"], warnings)
            if _DICE_TIMED.match(m.group(1).strip()):
                current["_dice_note"] = True
                current["_dice_text"] = f"Duration: {m.group(1).strip().rstrip('.')}."
            continue
        m = _RANGE.match(line)
        if m:
            value = m.group(1).strip().lower().rstrip(".")
            current["range"] = _RANGES.get(value, value)
            if value not in _RANGES:
                warnings.append(f"{current['name']}: unusual range '{value}'")
            continue
        body.append(line)
    flush()
    return entries, warnings
