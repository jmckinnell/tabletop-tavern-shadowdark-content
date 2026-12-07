[![Release](https://github.com/jmckinnell/tabletop-tavern-shadowdark-content/actions/workflows/release.yml/badge.svg)](https://github.com/jmckinnell/tabletop-tavern-shadowdark-content/actions/workflows/release.yml)


# Shadowdark Content Kit

A toolkit for building a Foundry VTT content module for the
[Shadowdark system](https://github.com/Muttley/foundryvtt-shadowdark):

1. **Parse a PDF** into a reviewable JSON library (`tools/pdf_importer`)
2. **Fix / polish the JSON** by hand (`data/`)
3. **Compile the JSON** into compendium packs (`scripts/build-packs.mjs`)
4. **Install the module** (`module/`) into Foundry

```
shadowdark-content-kit/
├── module/              The Foundry module (manifest + compiled packs)
│   └── module.json
├── data/                Your editable JSON library - one file per entry
│   ├── classes/  ancestries/  backgrounds/  spells/
│   ├── monsters/ gear/        magic-items/  deities/
├── tools/
│   ├── pdf_importer/    Python CLI: PDF/text -> JSON documents
│   └── requirements.txt
├── scripts/
│   ├── build-packs.mjs  Node: JSON -> LevelDB compendium packs
│   └── package.json
└── samples/             Example input text for trying the importer
```

Every `data/` folder ships with a sample document that doubles as a
schema reference for that content type.

## Requirements

- **Python 3.10+** (installed — use the `py` launcher) with `pdfplumber`:
  ```
  py -m pip install -r tools/requirements.txt
  ```
- **Node.js 18+** (only for the pack build step — not yet installed on
  this machine; get it from https://nodejs.org), then once:
  ```
  cd scripts && npm install
  ```

## Step 1 — Parse a PDF

Run from the `tools/` directory. Pick the content `--type` and the page
range where that content lives:

```
py -m pdf_importer "C:\path\to\book.pdf" --type monsters --pages 194-250
py -m pdf_importer "C:\path\to\book.pdf" --type spells   --pages 52-61
py -m pdf_importer "C:\path\to\book.pdf" --type weapons  --pages 36 --columns 1
```

Types: `monsters`, `spells`, `weapons`, `armor`, `gear`, `properties`, `magic-items`,
`classes`, `ancestries`, `backgrounds`, `deities`, `patrons`.

Each parsed entry becomes one JSON file in the matching `data/` folder
(existing files are never overwritten). Warnings list anything the
parser wasn't sure about — those entries are still written, just review
them.

### Properties (Charge, Devastating, ...)

The system's Properties pack has no entry for rules the book adds. Run the
`properties` type over the weapon and armor pages to create them as the
module's own `properties` pack (`data/properties/`):

```
py -m pdf_importer book.pdf --type properties --pages 110-112 --system-packs PATH/data/packs
```

Their IDs are derived from the item type and name, so `weapons` / `armor`
imports link to them by UUID (`Compendium.shadowdark-custom-content.properties.Item.<id>`)
and the links survive re-imports. Properties the system already has
(Finesse, Thrown, ...) link to the system's documents instead when you
pass `--system-packs`.

### Folders

Every compendium is organised into folders; the importer writes the folder
documents (`_folder-*.json`) next to the entries they hold, with IDs derived
from the folder's name so they are stable across re-imports:

| Compendium | Folders |
|---|---|
| Spells | class, then tier |
| Gear | Weapons / Armor / Basic Gear |
| Properties | Weapon / Armor |
| Gods & Patrons | Patrons (and Deities) |
| Rollable Tables | Patron Boons |
| Backgrounds | the book's biome headings |
| Classes | Spellcasters / Martial |
| Ancestries, Magic Items, Monsters | one folder each |

### Spell folders

`--type spells` also writes folder documents (`data/spells/_folder-*.json`)
so the Spells compendium is organised like the system's: a folder per class,
holding a folder per tier. A spell several classes share goes in the first
class's folder. Folder IDs are derived from the class and tier, so they are
stable across re-imports.

### Classes

`--type classes --pages 34-73 --titles-pages 82-89` builds a full class, not
just text:

- **Class** - hit die, weapons and armor (UUID links to the system's gear, or
  this module's own where the system lacks it), languages, spell list and
  Spells Known table, and the Titles table.
- **Talents** (`talents` pack) - one per class feature under `Class/<class>`,
  and one per talent-table row under `Level/<class>`.
- **Class Abilities** (`class-abilities` pack) - class features that are
  activated (a DC check or limited uses), under a folder per class.
- **Class Talents: <class>** (`rollable-tables`, folder "Class Talents") - the
  2d6 talent table, each result linking its Talent.

A second dice table of talents on a class page (Wyrdling's Corruption) becomes
its own roll table (`Corruption Talents`, also in "Class Talents") with a
Talent per row under `Class/<class>`; the features and talent-table rows that
tell you to roll on it link to it.

Talent-table rows that are plain stat or roll bonuses ("+2 to Strength,
Dexterity, or Constitution", "+1 to melee attacks and damage", "+1 to
spellcasting checks") link the system's own generic talents instead of making
new ones, since those carry the Active Effects that adjust the character
automatically; several options become a "Choose 1" group like the system's
tables. This needs `--system-packs`. Our own talents are descriptions only,
except for a few simple patterns (currently "+N to your armor class") that get
an Active Effect. Import gear before
classes so module-only weapons (Rapier, Strikes...) can be linked.

### Spell classes

A spell's `class` field links to class documents by UUID, as in the system.
With `--system-packs`, wizard/priest/witch/seer link to the system's own
classes and anything else (Necromancer) links to this module's `classes`
pack, so import classes before spells. Without `--system-packs` only the
module's classes can be linked; the rest stay as plain names with a warning.

### Patron boon tables

`--type patrons` also writes each patron's boon table to
`data/rollable-tables/` and links it from the patron's `boonTable` field
(compendium `rollable-tables`). IDs are derived from the patron's name, so
the link survives re-imports.

### Sources

Every document in the module is tagged `system.source.title =
shadowdark-custom-content`, and `module.json` registers that source under
`flags.shadowdark.sources`, so the system's source filter treats the whole
module as one source. The importer sets it on new documents and
`scripts/build-packs.mjs` enforces it when packing. To rename the source's
display name, edit the label in `module.json`.

### Re-importing

Existing files are skipped unless you pass `--overwrite`, which replaces
them but keeps their IDs.

### When extraction is messy (it will be, sometimes)

PDF layout extraction is heuristic. The intended loop for a stubborn
section:

```
py -m pdf_importer book.pdf --type spells --pages 52-61 --dump-text raw.txt --dry-run
# edit raw.txt: delete page headers/art captions, fix broken lines
py -m pdf_importer --from-text raw.txt --type spells
```

Useful flags:

- `--dump-text FILE` — save the raw extracted text for cleanup
- `--from-text FILE` — parse a cleaned text file instead of the PDF
- `--columns N` — pages are split into N columns before extraction
  (default 2). Use `--columns 1` for full-width tables (gear lists).
- `--dry-run` — parse and report without writing files
- `--out DIR` — write somewhere other than `data/<type>/`

### What each parser expects

- **monsters** — standard Shadowdark stat blocks (`AC 11, HP 9, ATK ...,
  MV near, S +0 ... AL C, LV 2`). Attacks become embedded *NPC Attack*
  items, trailing paragraphs become *NPC Feature* items.
- **spells** — `NAME` / `Tier N, class` / `Duration:` / `Range:` /
  description.
- **weapons / armor / gear** — one table row per line (see
  `samples/example-weapons.txt`). Tables are the flakiest to extract;
  expect to use the `--dump-text` cleanup loop.
- **everything else** — all-caps heading + prose paragraphs into the
  item's description. Class hit dice are detected; talent/title/weapon
  links are UUID references the PDF can't know, so link those inside
  Foundry (or in the JSON) afterwards.

## Step 2 — Fix the JSON

Each file in `data/` is a complete Foundry document. Edit names,
descriptions (HTML), costs, stats freely. Keep the `_id`/`_key` pair
unique per file; if you copy a file, change both (16 alphanumeric
characters, `_key` is `!items!<id>` or `!actors!<id>` for monsters).

Field names target the Shadowdark system's current schema. If a field
doesn't land after import (check an imported document in Foundry),
adjust it in `tools/pdf_importer/schema.py` — every document is built
there — and in the affected JSON. Missing fields are harmless: Foundry
fills them with system defaults.

## Step 3 — Build the packs

```
cd scripts
npm run build
```

This compiles every `data/` folder into a LevelDB pack under
`module/packs/`. Re-run after every JSON change (Foundry must be closed,
or at least the module's compendia unlocked/unused, when you rebuild a
deployed copy).

## Step 4 — Install into Foundry

Copy the `module/` folder into your Foundry user data folder as
`Data/modules/shadowdark-custom-content/`, or set `FOUNDRY_DATA_PATH`
and use:

```
cd scripts
npm run deploy
```

Then enable **Shadowdark Custom Content** in your world (it requires the
`shadowdark` system). The compendia appear with the `SDCC` prefix.

To rename the module, change `id`/`title` in `module/module.json` and
the folder/target name in `scripts/build-packs.mjs`.

## A note on licensing

This toolkit is for building your own library from PDFs you own. If you
ever distribute the module, make sure the content complies with the
Shadowdark RPG third-party license (shadowdarkrpg.com) — verbatim rules
text from the books generally may not be redistributed.
