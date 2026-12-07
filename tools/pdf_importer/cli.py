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
from .extract import extract_text
from .parsers import gear, monsters, prose, spells
from .textutil import slugify

REPO_ROOT = Path(__file__).resolve().parents[2]

# type name -> (parse function, document builder, default data subdirectory)
TYPES = {
    "monsters": (monsters.parse, schema.npc_doc, "monsters"),
    "spells": (spells.parse, schema.spell_doc, "spells"),
    "weapons": (gear.parse_weapons, schema.weapon_doc, "gear"),
    "armor": (gear.parse_armor, schema.armor_doc, "gear"),
    "gear": (gear.parse_basic, schema.basic_doc, "gear"),
    "magic-items": (prose.parse, schema.magic_item_doc, "magic-items"),
    "classes": (prose.parse, schema.class_doc, "classes"),
    "ancestries": (prose.parse, schema.ancestry_doc, "ancestries"),
    "backgrounds": (prose.parse, schema.background_doc, "backgrounds"),
    "deities": (prose.parse, schema.deity_doc, "deities"),
    "patrons": (prose.parse, schema.patron_doc, "deities"),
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
    ap.add_argument("--columns", type=int, default=2,
                    help="Column count of the page layout (default 2; use 1 for tables)")
    ap.add_argument("--out", help="Output directory (default: data/<type>/)")
    ap.add_argument("--from-text", metavar="FILE",
                    help="Parse a plain-text file instead of a PDF (useful after "
                         "hand-cleaning a --dump-text output)")
    ap.add_argument("--dump-text", metavar="FILE",
                    help="Also write the raw extracted text to FILE for inspection/cleanup")
    ap.add_argument("--dry-run", action="store_true",
                    help="Parse and report, but write no JSON files")
    args = ap.parse_args(argv)

    if not args.pdf and not args.from_text:
        ap.error("provide a PDF path or --from-text FILE")

    if args.from_text:
        text = Path(args.from_text).read_text(encoding="utf-8")
    else:
        text = extract_text(args.pdf, pages=args.pages, columns=args.columns)

    if args.dump_text:
        Path(args.dump_text).write_text(text, encoding="utf-8")
        print(f"raw text written to {args.dump_text}")

    parse, build, subdir = TYPES[args.type]
    entries, warnings = parse(text)

    out_dir = Path(args.out) if args.out else REPO_ROOT / "data" / subdir
    out_dir.mkdir(parents=True, exist_ok=True)

    written = []
    for entry in entries:
        doc = build(entry)
        path = out_dir / f"{slugify(doc['name'])}.json"
        if path.exists():
            warnings.append(f"{doc['name']}: {path.name} already exists - skipped "
                            "(delete the file first to re-import)")
            continue
        if not args.dry_run:
            path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n",
                            encoding="utf-8")
        written.append(path.name)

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
