"""Parsers for gear tables: weapons, armor, and basic equipment.

PDF table extraction is the least reliable part of any importer; these
parsers work on one-row-per-line text, e.g.:

    weapons:  Longsword 9 gp M C 1d8 V
              Longbow 8 gp R F 1d8 2H
    armor:    Leather armor 10 gp 11 + DEX mod
              Shield 10 gp +2 1 hand
    gear:     Torch 5 sp 1
              Rope, 60' 1 gp 1

Lines that don't match are reported so you can clean the text (use
--dump-text, edit, then re-run with --from-text).
"""

import re

from ..textutil import title_case

_COST = r"(?P<cost>\d+)\s*(?P<coin>gp|sp|cp)"

_WEAPON = re.compile(
    rf"^(?P<name>[A-Za-z'’,\- ]+?)\s+{_COST}\s+"
    r"(?P<type>M/R|R/M|M|R)\s+"
    r"(?P<range>[CNF](?:/[CNF])?)\s+"
    r"(?P<damage>\d*d\d+(?:/\d*d\d+)?)"
    r"\s*(?P<props>.*)$",
    re.IGNORECASE,
)

_ARMOR = re.compile(
    rf"^(?P<name>[A-Za-z'’,\- ]+?)\s+{_COST}\s+"
    r"(?P<ac>\+?\d+)\s*(?P<props>.*)$",
    re.IGNORECASE,
)

_BASIC = re.compile(
    rf"^(?P<name>[A-Za-z0-9'’,\-\" ]+?)\s+{_COST}(?:\s+(?P<slots>\d+))?\s*$",
    re.IGNORECASE,
)

_RANGE_NAMES = {"C": "close", "N": "near", "F": "far"}

# Weapon/armor property letters in the core rules tables.
_WEAPON_PROPS = {
    "2H": "two-handed",
    "F": "finesse",
    "L": "loading",
    "Th": "thrown",
    "V": "versatile",
}


def _apply_cost(entry, m):
    entry[m.group("coin").lower()] = int(m.group("cost"))


def parse_weapons(text):
    entries, warnings = [], []
    for line in _rows(text):
        m = _WEAPON.match(line)
        if not m:
            warnings.append(f"unmatched weapon row: '{line}'")
            continue
        entry = {"name": title_case(m.group("name"))}
        _apply_cost(entry, m)

        wtype = m.group("type").upper()
        entry["weapon_type"] = "melee" if wtype.startswith("M") else "ranged"

        ranges = [_RANGE_NAMES[r] for r in m.group("range").upper().split("/")]
        entry["range"] = ranges[-1] if entry["weapon_type"] == "ranged" else ranges[0]

        dice = m.group("damage").split("/")
        dm = re.match(r"(\d*)d(\d+)", dice[0])
        entry["num_dice"] = int(dm.group(1) or 1)
        entry["one_handed"] = f"d{dm.group(2)}"
        if len(dice) > 1:
            dm2 = re.match(r"(\d*)d(\d+)", dice[1])
            entry["two_handed"] = f"d{dm2.group(2)}"

        props = [p for p in re.split(r"[,\s]+", m.group("props").strip()) if p]
        named = [_WEAPON_PROPS.get(p, p) for p in props]
        if "two-handed" in named and len(dice) == 1:
            entry["two_handed"] = entry.pop("one_handed")
        entry["properties"] = []  # property letters kept as description note
        if named:
            entry["description"] = ["Properties: " + ", ".join(named)]
        entries.append(entry)
    return entries, warnings


def parse_armor(text):
    entries, warnings = [], []
    for line in _rows(text):
        m = _ARMOR.match(line)
        if not m:
            warnings.append(f"unmatched armor row: '{line}'")
            continue
        entry = {"name": title_case(m.group("name"))}
        _apply_cost(entry, m)
        ac = m.group("ac")
        if ac.startswith("+"):
            entry["ac_modifier"] = int(ac)
        else:
            entry["ac_base"] = int(ac)
        props = m.group("props").strip()
        if re.search(r"dex", props, re.IGNORECASE):
            entry["ac_attribute"] = "dex"
            props = re.sub(r"\+?\s*dex(\s+mod\.?)?", "", props, flags=re.IGNORECASE).strip(" ,+")
        if props:
            entry["description"] = ["Properties: " + props]
        entries.append(entry)
    return entries, warnings


def parse_basic(text):
    entries, warnings = [], []
    for line in _rows(text):
        m = _BASIC.match(line)
        if not m:
            warnings.append(f"unmatched gear row: '{line}'")
            continue
        entry = {"name": title_case(m.group("name"))}
        _apply_cost(entry, m)
        if m.group("slots"):
            entry["slots"] = int(m.group("slots"))
        entries.append(entry)
    return entries, warnings


def _rows(text):
    for raw in text.splitlines():
        line = re.sub(r"\s+", " ", raw).strip()
        # skip blanks and table headers
        if not line or re.match(r"^(item|weapon|armor|cost|gear)\b.*(cost|slots)", line, re.IGNORECASE):
            continue
        yield line
