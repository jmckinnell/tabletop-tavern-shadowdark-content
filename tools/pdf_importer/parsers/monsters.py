"""Parser for Shadowdark monster stat blocks.

Expected shape (as extracted from the PDF, one monster after another):

    GOBLIN
    Craven, big-eared humanoids that lurk in dark caves.
    AC 11, HP 9, ATK 1 club +2 (1d4), MV near,
    S +0, D +1, C +1, I -1, W +0, Ch -2, AL C, LV 2
    Keen Senses. Can't be surprised.

The stat line may wrap over several physical lines; it is accumulated
until the trailing "LV <n>" token is seen.
"""

import re

from ..textutil import is_heading, lines_to_paragraphs, title_case

_STAT_START = re.compile(r"^AC\s+\d", re.IGNORECASE)
_STAT_END = re.compile(r"\bLV\s+[\d/]+\*?", re.IGNORECASE)

_ABILITIES = re.compile(
    r"S\s*([+-]?\d+)\s*,\s*D\s*([+-]?\d+)\s*,\s*C\s*([+-]?\d+)\s*,"
    r"\s*I\s*([+-]?\d+)\s*,\s*W\s*([+-]?\d+)\s*,\s*Ch\s*([+-]?\d+)",
    re.IGNORECASE,
)

_ALIGNMENTS = {"L": "lawful", "N": "neutral", "C": "chaotic"}

_MOVES = {
    "none": "none",
    "close": "close",
    "near": "near",
    "double near": "doubleNear",
    "far": "far",
}

# e.g. "1 club +2 (1d4)", "2 claw +4 (1d6 + poison)", "1 longbow (far) +3 (1d8)"
_ATTACK = re.compile(
    r"^(?P<num>\d+)\s+(?P<name>[A-Za-z'’ \-]+?)"
    r"(?:\s*\((?P<range>[^)]*)\))?"
    r"\s*(?P<bonus>[+-]\d+)?"
    r"(?:\s*\((?P<damage>[^)]*)\))?\s*$"
)

_DICE = re.compile(r"^(\d*)d(\d+)(?:\s*\+\s*(\d+))?\s*(.*)$")

# "Feature Name. Text..." where the name is short Title Case
_FEATURE_START = re.compile(r"^(?P<name>[A-Z][A-Za-z'’\- ]{0,40}?)\.\s+(?P<text>.+)$")


def _parse_move(text, entry, warnings):
    text = text.strip().rstrip(".")
    m = re.match(r"^(none|close|double near|near|far)\s*(?:\((?P<note>[^)]*)\))?$",
                 text, re.IGNORECASE)
    if m:
        entry["move"] = _MOVES[m.group(1).lower()]
        if m.group("note"):
            entry["move_note"] = m.group("note")
    else:
        entry["move"] = "near"
        entry["move_note"] = text
        warnings.append(f"{entry['name']}: unusual MV '{text}' kept as moveNote")


def _parse_attacks(text, entry, warnings):
    attacks = []
    for part in re.split(r"\s+(?:and|or)\s+", text.strip()):
        part = part.strip().rstrip(",")
        if not part:
            continue
        m = _ATTACK.match(part)
        if not m:
            warnings.append(f"{entry['name']}: could not parse attack '{part}'")
            continue
        atk = {
            "name": title_case(m.group("name")),
            "num": int(m.group("num")),
            "bonus": int(m.group("bonus") or 0),
            "ranges": ["close"],
        }
        rng = (m.group("range") or "").lower()
        if rng:
            ranges = [r for r in ("close", "near", "far") if r in rng]
            atk["ranges"] = ranges or ["close"]
        dmg = (m.group("damage") or "").strip()
        if dmg:
            dm = _DICE.match(dmg)
            if dm:
                atk["num_dice"] = int(dm.group(1) or 1)
                atk["die"] = f"d{dm.group(2)}"
                atk["damage_bonus"] = int(dm.group(3) or 0)
                if dm.group(4):
                    atk["special"] = dm.group(4).strip(" +")
            else:
                atk["special"] = dmg
                warnings.append(
                    f"{entry['name']}: non-dice damage '{dmg}' stored as special"
                )
        attacks.append(atk)
    entry["attacks"] = attacks


def _parse_stat_line(stat_text, entry, warnings):
    stat_text = re.sub(r"\s+", " ", stat_text).strip()

    def grab(pattern):
        m = re.search(pattern, stat_text, re.IGNORECASE)
        return m.group(1) if m else None

    ac = grab(r"AC\s+(\d+)")
    hp = grab(r"HP\s+(\d+)")
    if ac is not None:
        entry["ac"] = int(ac)
    if hp is not None:
        entry["hp"] = int(hp)

    atk = re.search(r"ATK\s+(.*?),\s*MV\s", stat_text, re.IGNORECASE)
    if atk:
        _parse_attacks(atk.group(1), entry, warnings)
    else:
        warnings.append(f"{entry['name']}: no ATK clause found")

    mv = re.search(r"MV\s+(.*?),\s*S\s*[+-]?\d", stat_text, re.IGNORECASE)
    if mv:
        _parse_move(mv.group(1), entry, warnings)

    ab = _ABILITIES.search(stat_text)
    if ab:
        for key, value in zip(("str", "dex", "con", "int", "wis", "cha"), ab.groups()):
            entry[key] = int(value)
    else:
        warnings.append(f"{entry['name']}: ability scores not found")

    al = grab(r"AL\s+([LNC])\b")
    if al:
        entry["alignment"] = _ALIGNMENTS[al.upper()]

    lv = grab(r"LV\s+([\d/]+)")
    if lv:
        try:
            entry["level"] = int(lv)
        except ValueError:
            entry["level"] = 0
            warnings.append(f"{entry['name']}: fractional level '{lv}' stored as 0")


def _parse_features(lines, entry):
    features = []
    current = None
    for line in lines:
        m = _FEATURE_START.match(line)
        # Require Title Case words so mid-sentence lines don't start features.
        if m and all(w[:1].isupper() for w in m.group("name").split()):
            if current:
                features.append(current)
            current = {"name": m.group("name"), "text": m.group("text")}
        elif current:
            current["text"] += " " + line
    if current:
        features.append(current)
    entry["features"] = features


def parse(text):
    """Returns (entries, warnings)."""
    entries = []
    warnings = []
    current = None
    stat_text = ""
    in_stat = stat_done = False
    feature_lines = []
    flavor_lines = []

    def flush():
        nonlocal current
        if not current:
            return
        if not stat_done:
            warnings.append(
                f"{current['name']}: no complete stat line found - skipped "
                "(heading without a stat block?)"
            )
            current = None
            return
        _parse_stat_line(stat_text, current, warnings)
        current["description"] = lines_to_paragraphs(flavor_lines)
        _parse_features(feature_lines, current)
        entries.append(current)
        current = None

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if is_heading(line) and not _STAT_START.match(line):
            flush()
            current = {"name": title_case(line)}
            stat_text, in_stat, stat_done = "", False, False
            feature_lines, flavor_lines = [], []
            continue
        if current is None:
            continue
        if not stat_done and (in_stat or _STAT_START.match(line)):
            in_stat = True
            stat_text += " " + line
            if _STAT_END.search(line):
                in_stat, stat_done = False, True
            continue
        if stat_done:
            feature_lines.append(line)
        else:
            flavor_lines.append(line)
    flush()
    return entries, warnings
