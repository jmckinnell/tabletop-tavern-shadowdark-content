"""Resolve a parsed class's names (weapons, armor, languages, spell list) to
the compendium UUIDs the system stores, using the system index first and the
module's own gear/classes second."""

import re



def resolve_class_links(entry, index, warnings):
    """Adds weapon_uuids / armor_uuids / language_uuids / flags and the
    spellcasting class UUID to the entry. Unresolvable names are warned about
    and left out."""
    who = entry["name"]
    entry["all_armor"] = False
    entry["all_weapons"] = False

    def link(doc_type, names, label):
        uuids = []
        for name in names:
            uuid = index.uuid_for(doc_type, name)
            if uuid:
                uuids.append(uuid)
            else:
                warnings.append(f"{who}: no {label} document for '{name}' - not linked")
        return uuids

    # -- armor
    armor_text = entry["armor"].lower().strip().rstrip(".")
    armor_names = []
    if armor_text in ("none", ""):
        pass
    elif armor_text.startswith("all armor"):
        entry["all_armor"] = True
    else:
        for part in re.split(r",|\band\b", armor_text):
            part = part.strip()
            if part in ("shield", "shields"):
                armor_names += ["shield", "round shield"]
            elif part:
                armor_names.append(part)
    entry["armor_uuids"] = link("Armor", armor_names, "armor")

    # -- weapons
    weapon_text = entry["weapons"].lower().strip().rstrip(".")
    weapon_names = []
    if weapon_text.startswith("all weapons"):
        entry["all_weapons"] = True
    else:
        for part in re.split(r",", weapon_text):
            part = part.strip()
            m = re.match(r"all (\w+?)s$", part)  # "all swords"
            if m:
                weapon_names += index.names_containing("Weapon", m.group(1))
            elif part:
                weapon_names.append(part)
    entry["weapon_uuids"] = link("Weapon", weapon_names, "weapon")
    # name -> UUID, so a feature about a weapon ("Pseudopod ... See its
    # details below.") can link to it.
    entry["weapon_links"] = {n: index.uuid_for("Weapon", n) for n in weapon_names
                             if index.uuid_for("Weapon", n)}

    # -- languages
    entry["language_uuids"] = link_languages(entry["languages"]["fixed"], index, warnings, who)

    # -- spellcasting list
    sc = entry.get("spellcasting")
    if sc:
        wanted = {"druid": "wizard"}.get(sc["list"], sc["list"])  # druids use wizard spells
        if wanted == entry["name"].lower():
            sc["class_uuid"] = ""  # the class's own spell list
        else:
            sc["class_uuid"] = index.class_uuid(wanted) or ""
            if not sc["class_uuid"]:
                warnings.append(f"{who}: no class document for spell list '{wanted}'")


def link_languages(names, index, warnings, who):
    uuids = []
    for name in names:
        uuid = index.uuid_for("Language", name)
        if uuid:
            uuids.append(uuid)
        else:
            warnings.append(f"{who}: no language document for '{name}' - not linked")
    return uuids


_STATS = ("Strength", "Dexterity", "Constitution", "Intelligence", "Wisdom", "Charisma")
# Whole-row phrasing -> the system's generic Level talents (which carry the
# Active Effects that adjust the character automatically).
_WHOLE = {
    "+1 to melee or ranged attacks and damage":
        ["+1 to Melee Attacks and Damage", "+1 to Ranged Attacks and Damage"],
}
_PART = {
    "+1 to melee attacks and damage": "+1 to Melee Attacks and Damage",
    "+1 to ranged attacks and damage": "+1 to Ranged Attacks and Damage",
    "+1 to melee and ranged attacks": "+1 to Melee and Ranged Attacks",
    "+1 to melee attacks": "+1 to Melee Attacks",
    "+1 to ranged attacks": "+1 to Ranged Attacks",
}
_SPELL = re.compile(r"^\+1 to (?:your |\w+ )?spellcasting checks$", re.IGNORECASE)
_STAT_LIST = re.compile(r"^\+2 to ((?:[A-Z][a-z]+)(?:,? (?:or )?[A-Z][a-z]+)*) stats?$")


def _system_names(part):
    """System talent names matching one clause of a talent-table row."""
    part = part.strip().rstrip(".")
    if part.lower() in _PART:
        return [_PART[part.lower()]]
    if _SPELL.match(part):
        return ["+1 on Spellcasting Checks"]
    m = _STAT_LIST.match(part)
    if m:
        return [f"+2 to {s}" for s in re.findall(r"[A-Z][a-z]+", m.group(1)) if s in _STATS]
    return []


def resolve_talent_rows(entry, index, warnings):
    """For each talent-table row, the options that map onto the system's own
    talents, plus any leftover clause as the module's own talent.

    entry["row_options"][i] is None (no mapping: the row becomes a talent of
    its own) or a list of {"system": uuid, "name": name} / {"own": text}.
    """
    options = []
    for low, high, text in entry.get("talent_table", {}).get("rows", []):
        clauses = ([text.strip().rstrip(".")] if text.strip().rstrip(".").lower() in _WHOLE
                   else re.split(r"\s+or\s+(?=\+)", text.strip()))
        found = []
        for clause in clauses:
            names = (_WHOLE.get(clause.lower()) or _system_names(clause))
            if names:
                for name in names:
                    uuid = index.uuid_for("Talent", name) if index else None
                    found.append({"system": uuid, "name": name} if uuid
                                 else {"own": clause})
            else:
                found.append({"own": clause})
        if any("system" in f for f in found):
            options.append(found)
        else:
            options.append(None)
    entry["row_options"] = options
