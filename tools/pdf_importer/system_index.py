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
    def __init__(self, packs_dir):
        self.packs_dir = Path(packs_dir)
        if not self.packs_dir.is_dir():
            raise SystemExit(f"system packs directory not found: {self.packs_dir}")
        self._docs = {}  # (pack, type, normalized name) -> document
        self._properties = {}  # (itemType, name) -> property UUID
        self.class_names = {}  # class id -> lowercase name (for spell comparison)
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

    def class_list(self, doc):
        """Spell 'class' UUIDs -> lowercase class names."""
        names = []
        for uuid in doc["system"].get("class", []):
            names.append(self.class_names.get(uuid.rsplit(".", 1)[-1], uuid))
        return sorted(names)
