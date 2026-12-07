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
    casters = any(t["title"].lower().endswith("spells known")
                  for t in entry.get("tables", []))
    return "Spellcasters" if casters else "Martial"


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


def class_doc(entry):
    description = paragraphs_to_html(entry.get("description", [])) + "".join(
        _table_html(t) for t in entry.get("tables", []))
    system = {
        "description": description,
        "hitPoints": entry.get("hit_points", "1d4"),
        # These are UUID lists in the Shadowdark system and must be linked
        # by hand (or in the JSON) after import; a PDF cannot know the UUIDs
        # of talents/weapons/armor documents in other compendia.
        "armor": [],
        "weapons": [],
        "talents": [],
        "titles": [],
    }
    return _with_folder(_base_item(entry["name"], "Class", system, "icons/svg/combat.svg"),
                        "classes", _class_group(entry))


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
