"""Index of documents that already ship with the Shadowdark Foundry system.

Reads the system's pack sources (data/packs/*.db/*.json in
https://github.com/Muttley/foundryvtt-shadowdark) so the importer and the
dedupe command can tell which entries the module would only duplicate.
"""

import json
import re
from pathlib import Path

# Document type -> system packs that can hold it.
PACKS = {
    "Weapon": ["gear", "magic-items"],
    "Armor": ["gear", "magic-items"],
    "Basic": ["gear", "magic-items"],
    "Spell": ["spells"],
    "Class": ["classes"],
    "Ancestry": ["ancestries"],
    "Background": ["backgrounds"],
    "Deity": ["patrons-and-deities"],
    "Patron": ["patrons-and-deities"],
    "NPC": ["monsters"],
    "Property": ["properties"],
    "Language": ["languages"],
    "Talent": ["talents"],
}


def norm_name(name: str) -> str:
    """Case/punctuation-insensitive key; 'Willowman, The' == 'The Willowman'."""
    n = name.lower().replace("’", "'")
    n = re.sub(r"\s*\((patron|deity)\)\s*$", "", n)
    m = re.match(r"^(.*),\s*the$", n)
    if m:
        n = "the " + m.group(1)
    return re.sub(r"[^a-z0-9]+", " ", n).strip()


class SystemIndex:
    def __init__(self, packs_dir=None):
        """packs_dir=None gives an empty index (only the module's classes)."""
        self._docs = {}  # (pack, type, normalized name) -> document
        self.module_class_uuids = {}
        self._properties = {}  # (itemType, name) -> property UUID
        self.class_names = {}  # class id -> lowercase name (for spell comparison)
        if packs_dir is None:
            return
        self.packs_dir = Path(packs_dir)
        if not self.packs_dir.is_dir():
            raise SystemExit(f"system packs directory not found: {self.packs_dir}")
        for pack_dir in self.packs_dir.glob("*.db"):
            pack = pack_dir.name[: -len(".db")]
            for f in pack_dir.glob("*.json"):
                doc = json.loads(f.read_text(encoding="utf-8"))
                if not doc.get("_key", "").startswith(("!items!", "!actors!")):
                    continue
                if pack == "properties":
                    self._properties[(doc["system"]["itemType"], doc["name"])] = (
                        f"Compendium.shadowdark.properties.Item.{doc['_id']}")
                self._docs[(pack, doc["type"], norm_name(doc["name"]))] = doc
                if pack == "classes":
                    self.class_names[doc["_id"]] = doc["name"].lower()

    def find(self, doc_type, name):
        key = norm_name(name)
        for pack in PACKS.get(doc_type, []):
            hit = self._docs.get((pack, doc_type, key))
            if hit:
                return hit
        return None

    def property_uuid(self, item_type, name):
        """Compendium UUID of a system property ('weapon'/'armor', 'Finesse')."""
        return self._properties.get((item_type, name))

    def add_module_classes(self, classes_dir, module_id):
        """Register the module's own classes so their UUIDs resolve to names
        (spells link to classes by UUID) and can be linked from spells."""
        self.module_class_uuids = {}
        for f in Path(classes_dir).glob("*.json"):
            doc = json.loads(f.read_text(encoding="utf-8"))
            if doc["_key"].startswith("!items!") and doc.get("type") == "Class":
                self.class_names[doc["_id"]] = doc["name"].lower()
                self.module_class_uuids[doc["name"].lower()] = (
                    f"Compendium.{module_id}.classes.Item.{doc['_id']}")

    def add_module_gear(self, gear_dir, module_id):
        """Register the module's own weapons/armor so classes can link them."""
        self.module_gear = {}
        for f in Path(gear_dir).glob("*.json"):
            doc = json.loads(f.read_text(encoding="utf-8"))
            if doc["_key"].startswith("!items!") and doc.get("type") in ("Weapon", "Armor"):
                self.module_gear[(doc["type"], norm_name(doc["name"]))] = (
                    f"Compendium.{module_id}.gear.Item.{doc['_id']}")

    def uuid_for(self, doc_type, name):
        """UUID of the system's document of this type and name, else the
        module's (weapons/armor only); None if neither has it."""
        key = norm_name(name)
        for pack in PACKS.get(doc_type, []):
            hit = self._docs.get((pack, doc_type, key))
            if hit:
                return f"Compendium.shadowdark.{pack}.Item.{hit['_id']}"
        return getattr(self, "module_gear", {}).get((doc_type, key))

    def names_containing(self, doc_type, fragment):
        """Names of weapons/armor (system and module) containing a word, e.g.
        'sword' for a class that can use "all swords"."""
        fragment = fragment.lower()
        names = {n for (pack, t, n) in self._docs
                 if pack == "gear" and t == doc_type and fragment in n}
        names |= {n for (t, n) in getattr(self, "module_gear", {}) if t == doc_type
                  and fragment in n}
        return sorted(names)

    def class_uuid(self, name):
        """UUID of the class a spell should link to: the system's own class if
        it has one, else the module's. None if neither exists."""
        doc = self.find("Class", name)
        if doc:
            return f"Compendium.shadowdark.classes.Item.{doc['_id']}"
        return getattr(self, "module_class_uuids", {}).get(name.lower())

    def class_list(self, doc):
        """Spell 'class' UUIDs -> lowercase class names."""
        names = []
        for uuid in doc["system"].get("class", []):
            names.append(self.class_names.get(uuid.rsplit(".", 1)[-1], uuid))
        return sorted(names)
