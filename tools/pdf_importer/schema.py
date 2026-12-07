"""Builders that turn parsed entries into Foundry documents for the
`shadowdark` system.

Everything the parsers produce flows through this module, so if a field
name differs from the version of the Shadowdark system you have installed,
this is the one file to fix. Fields not present here fall back to the
system's template defaults when Foundry loads the document, so the
documents are intentionally minimal.

Each top-level document carries `_id` and `_key` (`!items!<id>` /
`!actors!<id>`) because the Foundry CLI needs them to compile LevelDB
packs. Embedded items only need `_id`.
"""

import html
import re

from .ids import foundry_id, module_id, module_source, stable_id
from .textutil import paragraphs_to_html


# ---------------------------------------------------------------------------
# generic wrappers


def _tag_source(system):
    """Tag a document as belonging to the module's single source."""
    return {**system, "source": {"title": module_source()}}


def _base_item(name, item_type, system, img):
    system = _tag_source(system)
    _id = foundry_id()
    return {
        "_id": _id,
        "_key": f"!items!{_id}",
        "name": name,
        "type": item_type,
        "img": img,
        "system": system,
        "effects": [],
        "folder": None,
        "sort": 0,
        "ownership": {"default": 0},
        "flags": {},
    }


def _embedded_item(name, item_type, system, img):
    system = _tag_source(system)
    return {
        "_id": foundry_id(),
        "name": name,
        "type": item_type,
        "img": img,
        "system": system,
        "effects": [],
        "sort": 0,
        "ownership": {"default": 0},
        "flags": {},
    }


def _base_actor(name, actor_type, system, items, img):
    system = _tag_source(system)
    _id = foundry_id()
    return {
        "_id": _id,
        "_key": f"!actors!{_id}",
        "name": name,
        "type": actor_type,
        "img": img,
        "system": system,
        "items": items,
        "effects": [],
        "prototypeToken": {"name": name},
        "folder": None,
        "sort": 0,
        "ownership": {"default": 0},
        "flags": {},
    }


def _cost(entry):
    return {
        "gp": entry.get("gp", 0),
        "sp": entry.get("sp", 0),
        "cp": entry.get("cp", 0),
    }


def _slots(entry):
    return {
        "slots_used": entry.get("slots", 1),
        "per_slot": entry.get("per_slot", 1),
        "free_carry": entry.get("free_carry", 0),
    }


# ---------------------------------------------------------------------------
# item builders


_FOLDER_COLORS = {"class": "#22252b", "tier": "#262626"}


def _spell_folder_ids(entry):
    """(class folder id, tier folder id) for a spell, or None without a class.

    Mirrors the system's spell compendium: a folder per class, holding a
    folder per tier. A spell several classes share goes in the first class's
    folder (a document can only live in one).
    """
    if not entry.get("classes"):
        return None
    klass = entry["classes"][0]
    return (stable_id(f"folder:spells:{klass}"),
            stable_id(f"folder:spells:{klass}:{entry.get('tier', 1)}"))


def _folder_doc(folder_id, name, parent, color, doc_type="Item"):
    return {
        "_id": folder_id,
        "_key": f"!folders!{folder_id}",
        "color": color,
        "description": "",
        "flags": {},
        "folder": parent,
        "name": name,
        "sorting": "a",
        "type": doc_type,
    }


def _folder_id(scope, name):
    return stable_id(f"folder:{scope}:{name.lower()}")


def _with_folder(doc, scope, name):
    doc["folder"] = _folder_id(scope, name)
    return doc


def _simple_folder(scope, name, doc_type="Item"):
    return _folder_doc(_folder_id(scope, name), name, None,
                       _FOLDER_COLORS["class"], doc_type)


def folder_docs_for(kind, entry):
    """Folder documents the entry's compendium document lives in.

    Groupings follow the system's own compendiums where it has one (gear by
    Weapons/Armor/Basic Gear, properties by item type, Deities vs Patrons);
    backgrounds are grouped by the book's biome headings.
    """
    if kind == "spells":
        return spell_folder_docs(entry)
    scope, name = {
        "weapons": ("gear", "Weapons"),
        "armor": ("gear", "Armor"),
        "gear": ("gear", "Basic Gear"),
        "properties": ("properties", entry.get("item_type", "").title()),
        "deities": ("deities", "Deities"),
        "patrons": ("deities", "Patrons"),
        "backgrounds": ("backgrounds", entry.get("biome", "")),
        "classes": ("classes", _class_group(entry)),
        "ancestries": ("ancestries", "Ancestries"),
        "magic-items": ("magic-items", "Magic Items"),
        "monsters": ("monsters", "Monsters"),
    }.get(kind, (None, None))
    doc_type = "Actor" if kind == "monsters" else "Item"
    return [_simple_folder(scope, name, doc_type)] if name else []


def _class_group(entry):
    """Spellcasters (have a spells-known table) vs everyone else."""
    return "Spellcasters" if entry.get("spellcasting") else "Martial"


def boon_table_folder_docs():
    return [_simple_folder("rollable-tables", "Patron Boons", "RollTable")]


def spell_folder_docs(entry):
    """The class and tier folder documents a spell needs."""
    ids = _spell_folder_ids(entry)
    if not ids:
        return []
    klass, tier = ids
    return [
        _folder_doc(klass, entry["classes"][0].title(), None, _FOLDER_COLORS["class"]),
        _folder_doc(tier, f"Tier {entry.get('tier', 1)}", klass, _FOLDER_COLORS["tier"]),
    ]


def spell_doc(entry):
    system = {
        "description": paragraphs_to_html(entry.get("description", [])),
        "tier": entry.get("tier", 1),
        # The system links a spell's classes by compendium UUID; plain names
        # are only a fallback when the class couldn't be resolved.
        "class": entry.get("class_uuids") or entry.get("classes", []),
        "duration": entry.get("duration", {"type": "instant", "value": -1}),
        "range": entry.get("range", ""),
    }
    doc = _base_item(entry["name"], "Spell", system, "icons/svg/daze.svg")
    ids = _spell_folder_ids(entry)
    if ids:
        doc["folder"] = ids[1]
    return doc


def property_doc(entry):
    """A weapon/armor Property for the module's own properties pack.

    The ID is derived from the item type and name so the links written into
    weapons and armor (see parsers.gear.apply_properties) stay valid.
    """
    system = {
        "description": paragraphs_to_html(entry.get("description", [])),
        "itemType": entry["item_type"],
        "properties": [],
    }
    doc = _base_item(entry["name"], "Property", system,
                     "icons/sundries/documents/document-torn-diagram-tan.webp")
    _with_folder(doc, "properties", entry["item_type"].title())
    doc["_id"] = property_id(entry["item_type"], entry["name"])
    doc["_key"] = f"!items!{doc['_id']}"
    return doc


def property_id(item_type, name):
    return stable_id(f"property:{item_type}:{name}")


def weapon_doc(entry):
    system = {
        "description": paragraphs_to_html(entry.get("description", [])),
        "type": entry.get("weapon_type", "melee"),
        "range": entry.get("range", "close"),
        "damage": {
            "oneHanded": entry.get("one_handed", ""),
            "twoHanded": entry.get("two_handed", ""),
        },
        "baseWeapon": "",
        "properties": entry.get("properties", []),
        "cost": _cost(entry),
        "slots": _slots(entry),
        "quantity": 1,
    }
    return _with_folder(_base_item(entry["name"], "Weapon", system, "icons/svg/sword.svg"),
                        "gear", "Weapons")


def armor_doc(entry):
    system = {
        "description": paragraphs_to_html(entry.get("description", [])),
        "ac": {
            "base": entry.get("ac_base", 0),
            "modifier": entry.get("ac_modifier", 0),
            "attribute": entry.get("ac_attribute", ""),
        },
        "baseArmor": "",
        "properties": entry.get("properties", []),
        "cost": _cost(entry),
        "slots": _slots(entry),
    }
    return _with_folder(_base_item(entry["name"], "Armor", system, "icons/svg/shield.svg"),
                        "gear", "Armor")


def basic_doc(entry):
    system = {
        "description": paragraphs_to_html(entry.get("description", [])),
        "cost": _cost(entry),
        "slots": _slots(entry),
        "quantity": entry.get("quantity", 1),
        "treasure": False,
    }
    return _with_folder(_base_item(entry["name"], "Basic", system, "icons/svg/item-bag.svg"),
                        "gear", "Basic Gear")


def magic_item_doc(entry):
    """Magic items are stored as Basic items with the full Benefit/Curse
    text in the description; re-type to Weapon/Armor/Potion/Scroll/Wand in
    the JSON afterwards where appropriate."""
    system = {
        "description": paragraphs_to_html(entry.get("description", [])),
        "cost": _cost(entry),
        "slots": _slots(entry),
        "quantity": 1,
        "treasure": True,
    }
    return _with_folder(_base_item(entry["name"], "Basic", system, "icons/svg/stoned.svg"),
                        "magic-items", "Magic Items")


def _grid_html(table):
    """Render a table that was already split into cells (deity/patron pages)."""
    def row(cells, tag):
        return "<tr>" + "".join(f"<{tag}>{html.escape(c)}</{tag}>" for c in cells) + "</tr>"
    rows = row(table["cells_header"], "th") + "".join(row(r, "td") for r in table["cells"])
    return f"<h3>{html.escape(table['title'])}</h3><table>{rows}</table>"


def _table_html(table):
    """Render a parsed table (talents, spells known, boons, ...) as HTML."""
    if table.get("cells"):
        return _grid_html(table)
    title = f"<h3>{html.escape(table['title'])}</h3>"
    if not table["rows"]:
        return title + paragraphs_to_html(table.get("text", []))
    head = "".join(f"<p>{html.escape(h)}</p>" for h in table["header"])
    body = []
    for row in table["rows"]:
        first, _, rest = row.partition(" ")
        # Numeric grids ("3 2 1 -") become one cell per value.
        cells = rest.split() if re.fullmatch(r"[-\d\s]+", rest) else [rest]
        body.append("<tr>" + "".join(
            f"<td>{html.escape(c)}</td>" for c in [first] + cells) + "</tr>")
    note = paragraphs_to_html(table.get("note", []))
    return f"{title}{head}<table>{''.join(body)}</table>{note}"


def _uuid(pack, doc_id, kind="Item"):
    return f"Compendium.{module_id()}.{pack}.{kind}.{doc_id}"


def talent_id(class_name, kind, name):
    return stable_id(f"talent:{class_name.lower()}:{kind}:{name.lower()}")


def ability_id(class_name, name):
    return stable_id(f"class-ability:{class_name.lower()}:{name.lower()}")


def class_talent_table_id(class_name):
    return stable_id(f"rolltable:class-talents:{class_name.lower()}")


def _row_talent_name(text):
    """Short name for a talent-table row: its first clause, capped in length."""
    clause = re.split(r";|\.\s", text, maxsplit=1)[0].strip().rstrip(".,")
    if len(clause) > 60:
        clause = clause[:60].rsplit(" ", 1)[0] + "..."
    return clause[:1].upper() + clause[1:]


def _row_talents(entry):
    """[(low, high, name, text)] for the class's talent table, names unique."""
    seen, out = set(), []
    for low, high, text in entry.get("talent_table", {}).get("rows", []):
        name = _row_talent_name(text)
        if name.lower() in seen:
            name = f"{name} ({low}-{high})" if low != high else f"{name} ({low})"
        seen.add(name.lower())
        out.append((low, high, name, text))
    return out


def _spells_known(known):
    """{level: [n per tier]} -> the system's {"1": {"1": n|None, ... "5"}}."""
    return {str(level): {str(tier): (known.get(level, [])[tier - 1]
                                     if tier <= len(known.get(level, [])) else None)
                         for tier in range(1, 6)}
            for level in range(1, 11)}


def class_doc(entry):
    name = entry["name"]
    description = paragraphs_to_html(entry.get("description", [])) + "".join(
        _table_html(t) for t in entry.get("tables", []))
    sc = entry.get("spellcasting")
    talents = [_uuid("talents", talent_id(name, "class", f["name"]))
               for f in entry.get("features", [])]
    abilities = [_uuid("class-abilities", ability_id(name, f["name"]))
                 for f in entry.get("features", []) if f.get("active")]
    system = {
        "alignment": "",
        "allArmor": entry.get("all_armor", False),
        "allMeleeWeapons": False,
        "allRangedWeapons": False,
        "allWeapons": entry.get("all_weapons", False),
        "armor": entry.get("armor_uuids", []),
        "classAbilities": abilities,
        "classAbilityChoiceCount": 0,
        "classAbilityChoices": [],
        "classTalentTable": (_uuid("rollable-tables", class_talent_table_id(name), "RollTable")
                             if entry.get("talent_table") else ""),
        "description": description,
        "hitPoints": entry.get("hit_points", "d4"),
        "languages": {"common": entry.get("languages", {}).get("common", 0),
                      "fixed": entry.get("language_uuids", []),
                      "rare": entry.get("languages", {}).get("rare", 0),
                      "select": 0, "selectOptions": []},
        "patron": {"required": False, "startingBoons": 0},
        "properties": [],
        "spellcasting": {
            "ability": sc["ability"] if sc else "",
            "baseDifficulty": 10,
            "class": (sc.get("class_uuid", "") if sc else "__not_spellcaster__"),
            "spellsknown": _spells_known(sc["known"] if sc else {}),
        },
        "talentChoiceCount": 0,
        "talentChoices": [],
        "talents": talents,
        "titles": entry.get("titles", []),
        "weapons": entry.get("weapon_uuids", []),
    }
    doc = _base_item(name, "Class", system, "icons/svg/combat.svg")
    return _with_folder(doc, "classes", _class_group(entry))


def _talent_doc(class_name, kind, name, text, talent_class, top, entry_name):
    """A Talent in talents/<top>/<class> ('Class' features, 'Level' rolls)."""
    paragraphs = text if isinstance(text, list) else [text]
    doc = _base_item(name, "Talent", {
        "description": paragraphs_to_html(paragraphs),
        "level": 1 if talent_class == "class" else 0,
        "properties": [],
        "talentClass": talent_class,
    }, "icons/svg/aura.svg")
    doc["_id"] = talent_id(class_name, kind, name)
    doc["_key"] = f"!items!{doc['_id']}"
    doc["folder"] = _folder_id(f"talents:{top.lower()}", entry_name)
    return doc


def _effect(item_id, name, key, value, img="icons/svg/aura.svg"):
    """A transferred Active Effect that adds `value` to an actor data path,
    in the shape the system's own talents use."""
    effect_id = stable_id(f"effect:{item_id}:{key}")
    return {
        "_id": effect_id,
        "_key": f"!items.effects!{item_id}.{effect_id}",
        "name": name,
        "img": img,
        "description": "",
        "disabled": False,
        "duration": {"expired": False, "expiry": None, "units": "seconds", "value": None},
        "flags": {},
        "folder": None,
        "origin": None,
        "showIcon": 1,
        "start": None,
        "statuses": [],
        "system": {"changes": [{"key": key, "phase": "initial", "priority": None,
                                "type": "add", "value": value}]},
        "tint": "#ffffff",
        "transfer": True,
        "type": "base",
    }


# Simple stat bonuses stated in a talent's text that can be automated.
_AUTO_EFFECTS = [
    (re.compile(r"\+(\d+) to your armor class", re.IGNORECASE),
     "Armor Class Bonus", "system.attributes.ac.value"),
]


def _add_effects(talent, text):
    for pattern, label, key in _AUTO_EFFECTS:
        m = pattern.search(text)
        if m:
            talent["effects"].append(_effect(talent["_id"], label, key, int(m.group(1))))


def class_extras(entry):
    """Documents a class page produces besides the Class itself:
    {"talents": [...], "class-abilities": [...], "rollable-tables": [...]}."""
    name = entry["name"]
    out = {"talents": [], "class-abilities": [], "rollable-tables": []}

    # Extra talent tables (Wyrdling's Corruption) are linked from the features
    # that tell you to roll on them ("Roll one talent on the Corruption Table").
    table_links = {}
    for extra in entry.get("extra_tables", []):
        table_links[extra["title"]] = (
            _uuid("rollable-tables", extra_table_id(name, extra["title"]), "RollTable"),
            _extra_table_name(extra["title"]))

    def link_tables(paragraphs):
        for title, (uuid, label) in table_links.items():
            paragraphs = [re.sub(rf"(?i)\b{re.escape(title)} table\b",
                                 f"@UUID[{uuid}]{{{label}}} table", p) for p in paragraphs]
        return paragraphs

    # Class features -> Talents (talentClass "class"); active ones also Abilities.
    for f in entry.get("features", []):
        f = {**f, "text": link_tables(f["text"])}
        weapon = entry.get("weapon_links", {}).get(f["name"].lower())
        if weapon:  # "See its details below." -> link to the weapon itself
            f["text"] = [re.sub(r"See its details below\.?",
                                f"See @UUID[{weapon}]{{{f['name']}}}.", p)
                         for p in f["text"]]
        out["talents"].append(_talent_doc(name, "class", f["name"], f["text"],
                                          "class", "Class", name))
        if f.get("active"):
            body = " ".join(f["text"])
            dc = re.search(r"DC (\d+) (STR|DEX|CON|INT|WIS|CHA)", body, re.IGNORECASE)
            doc = _base_item(f["name"], "Class Ability", {
                "ability": dc.group(2).lower() if dc else "",
                "dc": int(dc.group(1)) if dc else 0,
                "description": paragraphs_to_html(f["text"]),
                "group": "",
                "limitedUses": bool(re.search(
                    r"per day|each day|once a day|once per|\d/day", body, re.IGNORECASE)),
                "loseOnFailure": False,
                "lost": False,
                "properties": [],
                "uses": {"available": 0, "max": 0},
            }, "icons/svg/aura.svg")
            doc["_id"] = ability_id(name, f["name"])
            doc["_key"] = f"!items!{doc['_id']}"
            out["class-abilities"].append(_with_folder(doc, "class-abilities", name))

    # Talent table -> the RollTable. A row that maps onto the system's own
    # generic talents (which carry Active Effects) links those, offering
    # "Choose 1" when there are several; other rows get a Talent of their own.
    rows = _row_talents(entry)
    if rows:
        table_id = class_talent_table_id(name)
        row_options = entry.get("row_options") or [None] * len(rows)
        results = []

        def result(rid, rtype, rname, low, high, uuid=None, text=""):
            return {"_id": rid, "_key": f"!tables.results!{table_id}.{rid}", "type": rtype,
                    "name": rname, "description": text,
                    **({"documentUuid": uuid} if uuid else {}),
                    "img": "icons/svg/d20-black.svg", "range": [low, high],
                    "weight": 1, "drawn": False, "flags": {}}

        for i, (low, high, tname, text) in enumerate(rows):
            opts = row_options[i]
            if opts is None:
                paragraphs = [text]
                for title, (uuid, label) in table_links.items():
                    if re.search(rf"(?i)\b{re.escape(title)} talents?\b", text):
                        paragraphs.append(f"Roll on @UUID[{uuid}]{{{label}}}.")
                talent = _talent_doc(name, "row", tname, paragraphs, "level", "Level", name)
                out["talents"].append(talent)
                results.append(result(stable_id(f"{table_id}:{i}"), "document", tname,
                                      low, high, _uuid("talents", talent["_id"])))
                continue
            if len(opts) > 1:
                results.append(result(stable_id(f"{table_id}:{i}:choose"), "text", "",
                                      low, high, text="Choose 1"))
            for j, opt in enumerate(opts):
                rid = stable_id(f"{table_id}:{i}:{j}")
                if "system" in opt:
                    results.append(result(rid, "document", opt["name"], low, high, opt["system"]))
                else:
                    oname = _row_talent_name(opt["own"])
                    talent = _talent_doc(name, "row", oname, opt["own"], "level", "Level", name)
                    out["talents"].append(talent)
                    results.append(result(rid, "document", oname, low, high,
                                          _uuid("talents", talent["_id"])))
        out["rollable-tables"].append({
            "_id": table_id,
            "_key": f"!tables!{table_id}",
            "name": f"Class Talents: {name}",
            "img": "icons/svg/d20-black.svg",
            "description": entry["talent_table"]["note"],
            "formula": entry["talent_table"]["formula"],
            "replacement": True,
            "displayRoll": True,
            "results": results,
            "folder": _folder_id("rollable-tables", "Class Talents"),
            "sort": 0,
            "ownership": {"default": 0},
            "flags": {},
        })

    # Extra talent tables -> a Talent per row (talentClass "class") + a RollTable.
    for extra in entry.get("extra_tables", []):
        table_id = extra_table_id(name, extra["title"])
        results = []
        for i, (low, high, text) in enumerate(extra["rows"]):
            m = re.match(r"^([^.]{2,40})\.\s+(.+)$", text)
            tname, body = (m.group(1).strip(), m.group(2)) if m else (_row_talent_name(text), text)
            talent = _talent_doc(name, f"extra:{extra['title'].lower()}", tname, body,
                                 "class", "Class", name)
            talent["system"]["level"] = 0
            _add_effects(talent, body)
            out["talents"].append(talent)
            result_id = stable_id(f"{table_id}:{i}")
            results.append({
                "_id": result_id,
                "_key": f"!tables.results!{table_id}.{result_id}",
                "type": "document",
                "name": tname,
                "description": "",
                "documentUuid": _uuid("talents", talent["_id"]),
                "img": "icons/svg/d20-black.svg",
                "range": [low, high],
                "weight": 1,
                "drawn": False,
                "flags": {},
            })
        out["rollable-tables"].append({
            "_id": table_id,
            "_key": f"!tables!{table_id}",
            "name": _extra_table_name(extra["title"]),
            "img": "icons/svg/d20-black.svg",
            "description": paragraphs_to_html([extra["note"]]) if extra["note"] else "",
            "formula": extra["formula"],
            "replacement": True,
            "displayRoll": True,
            "results": results,
            "folder": _folder_id("rollable-tables", "Class Talents"),
            "sort": 0,
            "ownership": {"default": 0},
            "flags": {},
        })
    return out


def extra_table_id(class_name, title):
    return stable_id(f"rolltable:class-extra:{class_name.lower()}:{title.lower()}")


def _extra_table_name(title):
    return title if title.lower().endswith("talents") else f"{title} Talents"


def class_extra_folders(entry):
    """Folder documents, per pack, that class_extras(entry) needs."""
    name = entry["name"]
    out = {"talents": [], "class-abilities": [], "rollable-tables": []}
    if entry.get("features"):
        out["talents"] += [
            _folder_doc(_folder_id("talents:class", "Class"), "Class", None,
                        _FOLDER_COLORS["class"]),
            _folder_doc(_folder_id("talents:class", name), name,
                        _folder_id("talents:class", "Class"), _FOLDER_COLORS["tier"])]
    if entry.get("talent_table") or entry.get("extra_tables"):
        out["rollable-tables"].append(
            _simple_folder("rollable-tables", "Class Talents", "RollTable"))
    if entry.get("talent_table"):
        out["talents"] += [
            _folder_doc(_folder_id("talents:level", "Level"), "Level", None,
                        _FOLDER_COLORS["class"]),
            _folder_doc(_folder_id("talents:level", name), name,
                        _folder_id("talents:level", "Level"), _FOLDER_COLORS["tier"])]
    if any(f.get("active") for f in entry.get("features", [])):
        out["class-abilities"].append(_simple_folder("class-abilities", name))
    return out


def ancestry_doc(entry):
    description = paragraphs_to_html(entry.get("description", [])) + "".join(
        _table_html(t) for t in entry.get("tables", []))
    system = {
        "description": description,
        "talents": [],
    }
    return _with_folder(_base_item(entry["name"], "Ancestry", system, "icons/svg/oak.svg"),
                        "ancestries", "Ancestries")


def background_doc(entry):
    system = {
        "description": paragraphs_to_html(entry.get("description", [])),
    }
    doc = _base_item(entry["name"], "Background", system, "icons/svg/village.svg")
    if entry.get("biome"):
        _with_folder(doc, "backgrounds", entry["biome"])
    return doc


def deity_doc(entry):
    description = paragraphs_to_html(entry.get("description", [])) + "".join(
        _table_html(t) for t in entry.get("tables", []))
    system = {
        "alignment": entry.get("alignment", ""),
        "description": description,
    }
    return _with_folder(_base_item(entry["name"], "Deity", system, "icons/svg/angel.svg"),
                        "deities", "Deities")


def boon_table_id(patron_name):
    return stable_id(f"rolltable:patron-boons:{patron_name}")


def patron_doc(entry):
    description = paragraphs_to_html(entry.get("description", [])) + "".join(
        _table_html(t) for t in entry.get("tables", []))
    system = {
        "description": description,
    }
    if entry.get("boons"):
        system["boonTable"] = (f"Compendium.{module_id()}.rollable-tables.RollTable."
                               f"{boon_table_id(entry['name'])}")
    return _with_folder(_base_item(entry["name"], "Patron", system, "icons/svg/eye.svg"),
                        "deities", "Patrons")


def boon_table_doc(entry):
    """The patron's boon table as a RollTable (None if the page has none).

    IDs are derived from the patron name so the patron's boonTable link
    survives re-imports. Results are plain text: the system's own boon
    tables link Talent documents, which this module doesn't have.
    """
    boons = entry.get("boons")
    if not boons:
        return None
    table_id = boon_table_id(entry["name"])
    results = []
    for i, (low, high, text) in enumerate(boons["rows"]):
        result_id = stable_id(f"{table_id}:{i}")
        results.append({
            "_id": result_id,
            "_key": f"!tables.results!{table_id}.{result_id}",
            "type": "text",
            "name": "",
            "description": text,
            "img": "icons/svg/d20-black.svg",
            "range": [low, high],
            "weight": 1,
            "drawn": False,
            "flags": {},
        })
    return {
        "_id": table_id,
        "_key": f"!tables!{table_id}",
        "name": f"Patron Boons: {entry['name']}",
        "img": "icons/svg/d20-black.svg",
        "description": boons["note"],
        "formula": boons["formula"],
        "replacement": True,
        "displayRoll": True,
        "results": results,
        "folder": _folder_id("rollable-tables", "Patron Boons"),
        "sort": 0,
        "ownership": {"default": 0},
        "flags": {},
    }


# ---------------------------------------------------------------------------
# actor builder


def npc_doc(entry):
    items = []
    for atk in entry.get("attacks", []):
        items.append(
            _embedded_item(
                atk["name"],
                "NPC Attack",
                {
                    "description": "",
                    "attack": {
                        "num": atk.get("num", 1),
                        "bonus": atk.get("bonus", 0),
                    },
                    "attackType": "physical",
                    "damage": {
                        "numDice": atk.get("num_dice", 1),
                        "value": atk.get("die", ""),
                        "bonus": atk.get("damage_bonus", 0),
                        "special": atk.get("special", ""),
                    },
                    "ranges": atk.get("ranges", ["close"]),
                },
                "icons/svg/sword.svg",
            )
        )
    for feat in entry.get("features", []):
        items.append(
            _embedded_item(
                feat["name"],
                "NPC Feature",
                {"description": paragraphs_to_html([feat["text"]])},
                "icons/svg/book.svg",
            )
        )

    system = {
        "alignment": entry.get("alignment", "neutral"),
        "attributes": {
            "ac": {"value": entry.get("ac", 10)},
            "hp": {
                "value": entry.get("hp", 1),
                "max": entry.get("hp", 1),
                "base": entry.get("hp", 1),
            },
        },
        "level": {"value": entry.get("level", 0)},
        "move": entry.get("move", "near"),
        "moveNote": entry.get("move_note", ""),
        "abilities": {
            "str": {"mod": entry.get("str", 0)},
            "dex": {"mod": entry.get("dex", 0)},
            "con": {"mod": entry.get("con", 0)},
            "int": {"mod": entry.get("int", 0)},
            "wis": {"mod": entry.get("wis", 0)},
            "cha": {"mod": entry.get("cha", 0)},
        },
        "notes": paragraphs_to_html(entry.get("description", [])),
        "spellcastingAbility": "",
        "darkAdapted": True,
    }
    return _with_folder(
        _base_actor(entry["name"], "NPC", system, items, "icons/svg/mystery-man.svg"),
        "monsters", "Monsters")
