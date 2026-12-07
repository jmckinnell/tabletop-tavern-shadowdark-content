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

from .ids import foundry_id
from .textutil import paragraphs_to_html


# ---------------------------------------------------------------------------
# generic wrappers


def _base_item(name, item_type, system, img):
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


def spell_doc(entry):
    system = {
        "description": paragraphs_to_html(entry.get("description", [])),
        "tier": entry.get("tier", 1),
        "class": entry.get("classes", []),
        "duration": entry.get("duration", {"type": "instant", "value": -1}),
        "range": entry.get("range", ""),
    }
    return _base_item(entry["name"], "Spell", system, "icons/svg/daze.svg")


def weapon_doc(entry):
    system = {
        "description": paragraphs_to_html(entry.get("description", [])),
        "type": entry.get("weapon_type", "melee"),
        "range": entry.get("range", "close"),
        "damage": {
            "numDice": entry.get("num_dice", 1),
            "oneHanded": entry.get("one_handed", ""),
            "twoHanded": entry.get("two_handed", ""),
            "bonus": 0,
        },
        "baseWeapon": "",
        "properties": entry.get("properties", []),
        "cost": _cost(entry),
        "slots": _slots(entry),
        "quantity": 1,
    }
    return _base_item(entry["name"], "Weapon", system, "icons/svg/sword.svg")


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
    return _base_item(entry["name"], "Armor", system, "icons/svg/shield.svg")


def basic_doc(entry):
    system = {
        "description": paragraphs_to_html(entry.get("description", [])),
        "cost": _cost(entry),
        "slots": _slots(entry),
        "quantity": entry.get("quantity", 1),
        "treasure": False,
    }
    return _base_item(entry["name"], "Basic", system, "icons/svg/item-bag.svg")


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
    return _base_item(entry["name"], "Basic", system, "icons/svg/stoned.svg")


def class_doc(entry):
    system = {
        "description": paragraphs_to_html(entry.get("description", [])),
        "hitPoints": entry.get("hit_points", "1d4"),
        # These are UUID lists in the Shadowdark system and must be linked
        # by hand (or in the JSON) after import; a PDF cannot know the UUIDs
        # of talents/weapons/armor documents in other compendia.
        "armor": [],
        "weapons": [],
        "talents": [],
        "titles": [],
    }
    return _base_item(entry["name"], "Class", system, "icons/svg/combat.svg")


def ancestry_doc(entry):
    system = {
        "description": paragraphs_to_html(entry.get("description", [])),
        "talents": [],
    }
    return _base_item(entry["name"], "Ancestry", system, "icons/svg/oak.svg")


def background_doc(entry):
    system = {
        "description": paragraphs_to_html(entry.get("description", [])),
    }
    return _base_item(entry["name"], "Background", system, "icons/svg/village.svg")


def deity_doc(entry):
    system = {
        "description": paragraphs_to_html(entry.get("description", [])),
    }
    return _base_item(entry["name"], "Deity", system, "icons/svg/angel.svg")


def patron_doc(entry):
    system = {
        "description": paragraphs_to_html(entry.get("description", [])),
    }
    return _base_item(entry["name"], "Patron", system, "icons/svg/eye.svg")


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
    return _base_actor(
        entry["name"], "NPC", system, items, "icons/svg/mystery-man.svg"
    )
