"""Command-line interface.

Examples (run from the tools/ directory):

    py -m pdf_importer book.pdf --type monsters --pages 194-250
    py -m pdf_importer book.pdf --type spells --pages 52-61 --dump-text spells.txt
    py -m pdf_importer --from-text spells-cleaned.txt --type spells
    py -m pdf_importer book.pdf --type weapons --pages 36 --columns 1

Output: one JSON file per entry under data/<type>/ (or --out).
"""

import argparse
import json
import sys
from pathlib import Path

from . import schema
from .extract import (extract_ancestry_text, extract_class_text,
                      extract_god_text, extract_item_table_text,
                      extract_text, extract_title_text)
from .parsers import ancestries, backgrounds, classes, gods, gear, monsters, prose, spells
from .class_links import resolve_class_links, resolve_talent_rows
from .dedupe import differences
from .ids import module_id
from .system_index import SystemIndex
from .textutil import slugify

REPO_ROOT = Path(__file__).resolve().parents[2]

# type name -> (parse function, document builder, default data subdirectory)
TYPES = {
    "monsters": (monsters.parse, schema.npc_doc, "monsters"),
    "spells": (spells.parse, schema.spell_doc, "spells"),
    "weapons": (gear.parse_weapons, schema.weapon_doc, "gear"),
    "armor": (gear.parse_armor, schema.armor_doc, "gear"),
    "properties": (gear.parse_properties, schema.property_doc, "properties"),
    "gear": (gear.parse_basic, schema.basic_doc, "gear"),
    "magic-items": (prose.parse, schema.magic_item_doc, "magic-items"),
    "classes": (classes.parse, schema.class_doc, "classes"),
    "ancestries": (ancestries.parse, schema.ancestry_doc, "ancestries"),
    "backgrounds": (backgrounds.parse, schema.background_doc, "backgrounds"),
    "deities": (gods.parse, schema.deity_doc, "deities"),
    "patrons": (gods.parse, schema.patron_doc, "deities"),
}


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="pdf_importer",
        description="Parse a PDF (or text file) into Shadowdark JSON library entries.",
    )
    ap.add_argument("pdf", nargs="?", help="Path to the PDF to parse")
    ap.add_argument("--type", required=True, choices=sorted(TYPES),
                    help="Kind of content on the given pages")
    ap.add_argument("--pages", help="Page range, e.g. '194-250' or '36,38-40' (1-based)")
    ap.add_argument("--columns", type=int, default=None,
                    help="Column count of the page layout (default 2, or 1 for "
                         "backgrounds; use 1 for tables)")
    ap.add_argument("--out", help="Output directory (default: data/<type>/)")
    ap.add_argument("--from-text", metavar="FILE",
                    help="Parse a plain-text file instead of a PDF (useful after "
                         "hand-cleaning a --dump-text output)")
    ap.add_argument("--dump-text", metavar="FILE",
                    help="Also write the raw extracted text to FILE for inspection/cleanup")
    ap.add_argument("--system-packs", metavar="DIR",
                    help="The Shadowdark system's data/packs directory. Entries the "
                         "system already ships (same type and name, same stats) are "
                         "skipped; same-name entries with different stats are written "
                         "with a warning.")
    ap.add_argument("--titles-pages", metavar="PAGES",
                    help="Page range of the class Titles tables (with --type classes)")
    ap.add_argument("--overwrite", action="store_true",
                    help="Replace files that already exist (their IDs are kept)")
    ap.add_argument("--dry-run", action="store_true",
                    help="Parse and report, but write no JSON files")
    args = ap.parse_args(argv)

    if not args.pdf and not args.from_text:
        ap.error("provide a PDF path or --from-text FILE")

    if args.from_text:
        text = Path(args.from_text).read_text(encoding="utf-8")
    elif args.type == "classes":
        # Class pages mix columns and full-width tables; --columns is ignored.
        text = extract_class_text(args.pdf, pages=args.pages)
    elif args.type in ("weapons", "armor", "gear", "properties"):
        text = extract_item_table_text(args.pdf, pages=args.pages)
    elif args.type in ("deities", "patrons"):
        text = extract_god_text(args.pdf, pages=args.pages)
    elif args.type == "ancestries":
        text = extract_ancestry_text(args.pdf, pages=args.pages)
    else:
        columns = args.columns or (1 if args.type == "backgrounds" else 2)
        text = extract_text(args.pdf, pages=args.pages, columns=columns)

    if args.dump_text:
        Path(args.dump_text).write_text(text, encoding="utf-8")
        print(f"raw text written to {args.dump_text}")

    parse, build, subdir = TYPES[args.type]
    if args.type == "classes":
        titles = extract_title_text(args.pdf, pages=args.titles_pages) \
            if args.pdf and args.titles_pages else ""
        entries, warnings = parse(text, titles)
    else:
        entries, warnings = parse(text)

    out_dir = Path(args.out) if args.out else REPO_ROOT / "data" / subdir
    out_dir.mkdir(parents=True, exist_ok=True)

    index = SystemIndex(args.system_packs) if args.system_packs else None
    if args.type == "classes":
        # Weapons, armor, languages and the spell list become UUID links: the
        # system's documents where it has them, the module's own otherwise.
        resolver = index or SystemIndex(None)
        resolver.add_module_gear(REPO_ROOT / "data" / "gear", module_id())
        resolver.add_module_classes(REPO_ROOT / "data" / "classes", module_id())
        for entry in entries:
            resolve_class_links(entry, resolver, warnings)
            resolve_talent_rows(entry, index, warnings)
    if args.type == "spells":
        # Spells link to their classes by UUID: the system's class if it has
        # one (needs --system-packs), otherwise the module's own.
        resolver = index or SystemIndex(None)
        resolver.add_module_classes(REPO_ROOT / "data" / "classes", module_id())
        for entry in entries:
            uuids = [resolver.class_uuid(c) for c in entry.get("classes", [])]
            missing = [c for c, u in zip(entry.get("classes", []), uuids) if not u]
            if missing:
                warnings.append(f"{entry['name']}: no class document for {missing}; "
                                "left as plain names")
            else:
                entry["class_uuids"] = uuids
    if args.type in ("weapons", "armor"):
        for entry in entries:
            gear.apply_properties(entry, index, args.type.rstrip("s"))
    written = []

    seen_folders = set()

    def emit(doc, directory, name=None):
        """Write one document; returns False if it was skipped."""
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{name or slugify(doc['name'])}.json"
        if path.exists():
            if not args.overwrite:
                warnings.append(f"{doc['name']}: {path.name} already exists - skipped "
                                "(delete the file first, or pass --overwrite)")
                return False
            # Keep the existing ID so anything stored against it stays valid.
            old = json.loads(path.read_text(encoding="utf-8"))
            prefix = doc["_key"].rsplit("!", 1)[0]
            doc["_id"], doc["_key"] = old["_id"], f"{prefix}!{old['_id']}"
        if not args.dry_run:
            path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n",
                            encoding="utf-8")
        written.append(f"{directory.name}/{path.name}" if directory != out_dir else path.name)
        return True

    def ensure_folder(folder, directory, spell=None):
        """Write a folder document once. Folder files start with '_' so they
        sort first and can't collide with a document's file name."""
        if folder["_id"] in seen_folders:
            return
        seen_folders.add(folder["_id"])
        if spell:  # spell folders: class, then "<class>-tier-N"
            parts = [spell["classes"][0]] + (["tier", str(spell["tier"])]
                                             if folder["folder"] else [])
            name = "_folder-" + slugify(" ".join(parts))
        else:
            name = "_folder-" + slugify(folder["name"])
        emit(folder, directory, name=name)

    def ensure_folders(folders, directory):
        """Write folder documents; a folder inside another is named
        '<parent>-<name>' so same-named folders (a class under Class and
        under Level) don't share a file."""
        names = {f["_id"]: f["name"] for f in folders}
        for folder in folders:
            if folder["_id"] in seen_folders:
                continue
            seen_folders.add(folder["_id"])
            parent = names.get(folder["folder"])
            emit(folder, directory,
                 name="_folder-" + slugify(f"{parent} {folder['name']}" if parent
                                           else folder["name"]))

    for entry in entries:
        doc = build(entry)
        if index:
            theirs = index.find(doc["type"], doc["name"])
            if theirs:
                diffs = differences(index, doc, theirs)
                if not diffs:
                    warnings.append(f"{doc['name']}: already in the system - skipped")
                    continue
                warnings.append(f"{doc['name']}: also in the system but differs "
                                f"({'; '.join(diffs)}) - written")
        if not emit(doc, out_dir):
            continue
        for folder in schema.folder_docs_for(args.type, entry):
            ensure_folder(folder, out_dir, entry if args.type == "spells" else None)
        if args.type == "classes":
            extras = schema.class_extras(entry)
            folders = schema.class_extra_folders(entry)
            for pack, docs in extras.items():
                pack_dir = REPO_ROOT / "data" / pack
                ensure_folders(folders[pack], pack_dir)
                for extra in docs:
                    # Many classes share talent wording ("+1 to melee attacks"),
                    # so class-specific documents are filed under the class name.
                    prefix = slugify(entry["name"]) + "-" if pack != "rollable-tables" else ""
                    emit(extra, pack_dir, name=prefix + slugify(extra["name"]))
        if args.type == "patrons":
            table = schema.boon_table_doc(entry)
            if table:
                tables_dir = REPO_ROOT / "data" / "rollable-tables"
                for folder in schema.boon_table_folder_docs():
                    ensure_folder(folder, tables_dir)
                emit(table, tables_dir)

    verb = "would write" if args.dry_run else "wrote"
    print(f"{len(entries)} entrie(s) parsed; {verb} {len(written)} file(s) to {out_dir}")
    for name in written:
        print(f"  + {name}")
    if warnings:
        print(f"\n{len(warnings)} warning(s) - review these entries by hand:",
              file=sys.stderr)
        for w in warnings:
            print(f"  ! {w}", file=sys.stderr)
    return 0 if entries else 1
