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
