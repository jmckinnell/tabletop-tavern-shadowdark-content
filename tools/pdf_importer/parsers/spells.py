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

_RANGES = {"self": "self", "close": "close", "near": "near", "far": "far",
           "touch": "close"}

_TIMED = re.compile(r"^(\d+)\s+(round|turn|minute|hour|day)s?", re.IGNORECASE)


def _parse_duration(text, name, warnings):
    t = text.strip().lower().rstrip(".")
    if t.startswith("instant"):
        return {"type": "instant", "value": -1}
    if "focus" in t:
        return {"type": "focus", "value": -1}
    if "permanent" in t:
        return {"type": "permanent", "value": -1}
    m = _TIMED.match(t)
    if m:
        return {"type": m.group(2).lower() + "s", "value": int(m.group(1))}
    warnings.append(f"{name}: duration '{text}' not recognized, stored as instant - fix in JSON")
    return {"type": "instant", "value": -1}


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
        if "tier" not in current:
            warnings.append(f"{current['name']}: no 'Tier N, class' line found")
        entries.append(current)
        current = None

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if is_heading(line):
            flush()
            current = {"name": title_case(line)}
            body = []
            continue
        if current is None:
            continue
        m = _TIER.match(line)
        if m:
            current["tier"] = int(m.group(1))
            current["classes"] = [
                c.strip().lower() for c in m.group(2).split(",") if c.strip()
            ]
            continue
        m = _DURATION.match(line)
        if m:
            current["duration"] = _parse_duration(m.group(1), current["name"], warnings)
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
