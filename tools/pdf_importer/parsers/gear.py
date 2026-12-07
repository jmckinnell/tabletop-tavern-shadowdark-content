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

from ..ids import module_id, stable_id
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


def _parse_weapons_lines(text):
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


def _parse_armor_lines(text):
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


def _parse_basic_lines(text):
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


# ---------------------------------------------------------------------------
# Marker-text path (PDF pages read by extract.extract_item_table_text)

_MCOST = r"(?:(?P<cost>\d+)\s*(?P<coin>gp|sp|cp)|-)"
_MWEAPON = re.compile(
    rf"^{_MCOST}\s+(?P<type>M/R|R/M|M|R)\s+(?:2x\s+)?"
    r"(?P<range>[CNF](?:/[CNF])?)\s+"
    r"(?P<damage>\d*d\d+(?:/\d*d\d+)?|\d+|-)"
    r"\s*(?P<props>.*)$",
    re.IGNORECASE,
)
_MARMOR = re.compile(
    rf"^{_MCOST}\s+(?P<slots>\d+)\s+(?P<ac>\+\d+|\d+)"
    r"(?P<dex>\s*\+\s*DEX mod)?\s*(?P<props>.*)$",
    re.IGNORECASE,
)
_MGEAR = re.compile(
    rf"^(?:{_MCOST}|Varies)\s*(?P<qty>\d+(?:-\d+)?)?\s*(?P<note>.*)$",
    re.IGNORECASE,
)
_SLOTS = re.compile(r"^(\d+)\s+slots?$", re.IGNORECASE)
_LEGEND = re.compile(r"\((?P<code>[A-Za-z0-9]{1,2})\)$")


def _split_marked(text):
    """Return (rows, items): rows are (name, rest); items are (name, text)."""
    rows, items = [], []
    current = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("@@HEAD"):
            continue
        if line.startswith("@@ROW "):
            name, _, rest = line[6:].partition(" | ")
            rows.append((name.strip(), rest.strip()))
        elif line.startswith("@@ITEM "):
            current = [line[7:].strip()]
            items.append(current)
        elif current is not None:
            current.append(line)
    parsed = []
    for lines in items:
        joined = ""
        for l in lines:
            joined += l if joined.endswith("-") else (" " if joined else "") + l
        name, sep, body = joined.partition(". ")
        if not sep:
            name, body = joined.rstrip("."), ""
        parsed.append((name.strip(), body.strip()))
    return rows, parsed


def _cap(name):
    return name[:1].upper() + name[1:]


def _set_cost(entry, m):
    if m.group("cost"):
        entry[m.group("coin").lower()] = int(m.group("cost"))


def _legend(items):
    """'Finesse (F)' -> {'F': ('Finesse', 'You may use...')}."""
    out = {}
    for name, body in items:
        m = _LEGEND.search(name)
        if m:
            out[m.group("code").upper()] = (name[:m.start()].strip(), body)
    return out


# Book property letters -> the system's Properties-pack document of the same
# rule, per item type. Letters with no system document (Charge, Devastating,
# Mounted, Obsidian, ...) stay as description text.
_SYSTEM_PROPS = {
    "weapon": {"B": "Breakable", "F": "Finesse", "L": "Loading", "R": "Returning",
               "S": "Sundering", "Th": "Thrown", "2H": "Two-Handed",
               "V": "Versatile", "Sn": "Blowgun"},
    "armor": {"C": "Occupies One Hand", "H": "No Swim", "L": "Disadvantage/Stealth",
              "R": "Disadvantage/Swim", "S": "Sundering"},
}


def _properties(codes, legend, item_type, warnings, who):
    """Property records: the book's name/rule text plus the system document
    name it corresponds to (None if there is no equivalent)."""
    mapping = {k.upper(): v for k, v in _SYSTEM_PROPS[item_type].items()}
    props = []
    for code in codes:
        hit = legend.get(code.upper())
        if not hit:
            warnings.append(f"{who}: unknown property '{code}'")
            props.append({"code": code, "name": code, "text": "", "system": None})
            continue
        props.append({"code": code, "name": hit[0], "text": hit[1],
                      "system": mapping.get(code.upper())})
    return props


def apply_properties(entry, index, item_type):
    """Link properties to the system's documents when an index is available;
    anything left unlinked is written into the description instead."""
    props = entry.pop("props", [])
    linked, text = [], []
    for p in props:
        uuid = index.property_uuid(item_type, p["system"]) if index and p["system"] else None
        if not uuid and not p["system"] and p["text"]:
            # No system equivalent: link the module's own property (built by
            # `--type properties`; the ID is derived from type + name).
            uuid = (f"Compendium.{module_id()}.properties.Item."
                    + stable_id(f"property:{item_type}:{p['name']}"))
        if uuid:
            linked.append(uuid)
        else:
            text.append(p)
    entry["properties"] = linked
    if text:
        entry["description"] = (
            ["Properties: " + ", ".join(p["name"] for p in text)]
            + [f"{p['name']} ({p['code']}). {p['text']}" for p in text if p["text"]]
            + entry.get("description", []))


def _extra_notes(entries, items, used):
    """Items named like an entry (e.g. 'Shuriken. Can use as caltrops.')."""
    by_name = {e["name"].lower(): e for e in entries}
    for name, body in items:
        e = by_name.get(name.lower())
        if e and body:
            e.setdefault("description", []).append(body)


def parse_weapons(text):
    if "@@ROW " not in text:
        return _parse_weapons_lines(text)
    rows, items = _split_marked(text)
    legend = _legend(items)
    entries, warnings = [], []
    for name, rest in rows:
        m = _MWEAPON.match(rest)
        if not m:
            warnings.append(f"unmatched weapon row: '{name} {rest}'")
            continue
        entry = {"name": _cap(name)}
        _set_cost(entry, m)
        entry["weapon_type"] = "melee" if m.group("type").upper().startswith("M") else "ranged"
        ranges = [_RANGE_NAMES[r] for r in m.group("range").upper().split("/")]
        entry["range"] = ranges[-1] if entry["weapon_type"] == "ranged" else ranges[0]

        damage = m.group("damage")
        if damage == "-":
            pass
        elif "d" in damage.lower():
            dice = damage.split("/")
            dm = re.match(r"(\d*)d(\d+)", dice[0])
            entry["one_handed"] = f"d{dm.group(2)}"
            if len(dice) > 1:
                entry["two_handed"] = "d" + re.match(r"\d*d(\d+)", dice[1]).group(1)
        else:  # flat damage, e.g. blowgun "1" (the system stores it as the die field)
            entry["one_handed"] = damage

        codes = []
        for tok in [t.strip() for t in m.group("props").split(",") if t.strip()]:
            sm = _SLOTS.match(tok)
            if sm:
                entry["slots"] = int(sm.group(1))
            elif tok not in ("-", "See below"):
                codes.append(tok)
        if "2H" in codes and "two_handed" not in entry and "one_handed" in entry:
            entry["two_handed"] = entry.pop("one_handed")
        entry["props"] = _properties(codes, legend, "weapon", warnings, entry["name"])
        if entry["name"].lower() == "pseudopod":
            entry.setdefault("slots", 0)  # a body part (like Strikes), not carried gear
        if entry["name"].lower() == "shuriken":
            entry["props"].append({"code": "", "name": "Shuriken", "text": "",
                                   "system": "Shuriken"})
        entry["description"] = []
        if re.search(r"\s2x\s", " " + rest + " "):
            # The book prints "M 2x C" (Pike); keep the unexplained 2x visible.
            entry["description"].insert(0, "Range: 2x close")
            warnings.append(f"{entry['name']}: range printed as '2x C'; check description")
        entries.append(entry)
    _extra_notes(entries, items, None)
    return entries, warnings


def parse_armor(text):
    if "@@ROW " not in text:
        return _parse_armor_lines(text)
    rows, items = _split_marked(text)
    legend = _legend(items)
    entries, warnings = [], []
    for name, rest in rows:
        m = _MARMOR.match(rest)
        if not m:
            warnings.append(f"unmatched armor row: '{name} {rest}'")
            continue
        entry = {"name": _cap(name), "slots": int(m.group("slots"))}
        _set_cost(entry, m)
        ac = m.group("ac")
        if ac.startswith("+"):
            entry["ac_modifier"] = int(ac)
        else:
            entry["ac_base"] = int(ac)
        if m.group("dex"):
            entry["ac_attribute"] = "dex"
        codes = [c.strip() for c in m.group("props").split(",") if c.strip()]
        entry["props"] = _properties(codes, legend, "armor", warnings, entry["name"])
        if "ac_modifier" in entry:  # shields carry the system's Shield property
            entry["props"].append({"code": "", "name": "Shield", "text": "",
                                   "system": "Shield"})
        entry["description"] = []
        entries.append(entry)
    return entries, warnings


def parse_basic(text):
    if "@@ROW " not in text:
        return _parse_basic_lines(text)
    rows, items = _split_marked(text)

    def key(name):
        return re.sub(r"[^a-z ]", "", name.lower().replace(",", "")).strip()

    described = {key(n): b for n, b in items if b}
    entries, warnings = [], []
    for name, rest in rows:
        m = _MGEAR.match(rest)
        if not m:
            warnings.append(f"unmatched gear row: '{name} {rest}'")
            continue
        entry = {"name": _cap(name)}
        _set_cost(entry, m)
        if not m.group("coin"):
            warnings.append(f"{entry['name']}: no fixed cost ({rest.split()[0] if rest else '?'}); set it by hand")
        qty, note = m.group("qty"), m.group("note")
        free = re.search(r"first (one|\d+) free", note)
        free_n = (1 if free.group(1) == "one" else int(free.group(1))) if free else 0
        if free_n:
            entry["free_carry"] = free_n
        if qty:
            if "-" in qty:
                entry["per_slot"] = int(qty.split("-")[1])
            elif free_n == int(qty) and free_n > 1:
                entry["per_slot"] = int(qty)  # Coin: 100 per slot, first 100 free
            else:
                entry["slots"] = int(qty)
        desc = [note] if note and not free else []
        k = key(entry["name"])
        # Table names are "Oil, flask" / "Holy water, flask"; the prose
        # headings drop or reorder the qualifier, so take the longest prefix.
        best = max((d for d in described if k == d or k.startswith(d + " ")),
                   key=len, default=None)
        if best:
            desc.insert(0, described[best])
        else:
            warnings.append(f"{entry['name']}: no description paragraph found")
        entry["description"] = desc
        entries.append(entry)
    return entries, warnings


def parse_properties(text):
    """Properties the book defines that the system's Properties pack lacks
    (Charge, Devastating, Mounted, Obsidian, armor Mount, ...). Each segment
    of the table text after an @@HEAD line belongs to that table's item type."""
    entries, warnings = [], []
    segments, kind = [], None
    for line in text.splitlines():
        if line.startswith("@@HEAD "):
            head = line[7:]
            kind = "weapon" if head.startswith("Weapon") else "armor" if "AC" in head else None
            segments.append((kind, []))
        elif segments:
            segments[-1][1].append(line)
    for kind, lines in segments:
        if not kind:
            continue
        _, items = _split_marked("\n".join(lines))
        mapped = {k.upper() for k in _SYSTEM_PROPS[kind]}
        for name, body in items:
            m = _LEGEND.search(name)
            if not m or m.group("code").upper() in mapped:
                continue
            entries.append({"name": name[:m.start()].strip(), "item_type": kind,
                            "description": [body]})
    if not entries:
        warnings.append("no properties found - pass the weapon and armor pages")
    return entries, warnings
