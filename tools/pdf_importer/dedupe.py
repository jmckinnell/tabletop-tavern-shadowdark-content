"""Find (and optionally set aside) library entries the Shadowdark system
already ships, so the module doesn't duplicate them.

    python -m pdf_importer.dedupe --system-packs PATH/data/packs            # report
    python -m pdf_importer.dedupe --system-packs PATH/data/packs --apply    # move

Every entry is classed as:
  duplicate - same type and name as a system document, with matching stats
              (or a type with no comparable stats: backgrounds, deities...)
  conflict  - same name but the stats differ; kept, listed for you to decide
  new       - not in the system

--apply moves duplicates to data/_in-system/<folder>/ (outside the folders
build-packs.mjs compiles), so it is reversible. Files tracked by git (your
hand-made entries) are left alone unless --include-tracked is given.
"""

import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path

from .ids import module_id
from .system_index import SystemIndex

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA = REPO_ROOT / "data"


def _num(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def differences(index, ours, theirs):
    """Human-readable stat differences between our doc and the system's."""
    a, b = ours["system"], theirs["system"]
    t = ours["type"]
    diffs = []

    def cmp(label, x, y):
        if x != y:
            diffs.append(f"{label}: {x} (ours) vs {y} (system)")

    if t in ("Weapon", "Armor", "Basic"):
        for coin in ("gp", "sp", "cp"):
            cmp(f"cost {coin}", a["cost"].get(coin, 0), b["cost"].get(coin, 0))
        cmp("slots", a["slots"].get("slots_used"), b["slots"].get("slots_used"))
    if t == "Weapon":
        cmp("type", a.get("type"), b.get("type"))
        cmp("one-handed die", a["damage"].get("oneHanded"), b["damage"].get("oneHanded"))
        cmp("two-handed die", a["damage"].get("twoHanded"), b["damage"].get("twoHanded"))
    if t == "Armor":
        for k in ("base", "modifier", "attribute"):
            # The system leaves unused AC fields null where we write 0 / "".
            cmp(f"ac {k}", a["ac"].get(k) or 0, b["ac"].get(k) or 0) if k != "attribute" \
                else cmp("ac attribute", a["ac"].get(k) or "", b["ac"].get(k) or "")
    if t == "Spell":
        cmp("tier", a.get("tier"), b.get("tier"))
        ours_names = sorted(index.class_names.get(c.rsplit(".", 1)[-1], c)
                            for c in a.get("class", []))
        cmp("classes", ours_names, index.class_list(theirs))
        cmp("duration", a["duration"]["type"], b["duration"]["type"])
        if a["duration"]["type"] in ("rounds", "turns", "hours", "days", "minutes"):
            cmp("duration value", _num(a["duration"]["value"]), _num(b["duration"]["value"]))
        cmp("range", a.get("range"), b.get("range"))
    if t == "Class":
        cmp("hit die", a.get("hitPoints", "").lstrip("1"), b.get("hitPoints", "").lstrip("1"))
    return diffs


def _tracked(path):
    out = subprocess.run(["git", "ls-files", "--error-unmatch", str(path)],
                         cwd=REPO_ROOT, capture_output=True)
    return out.returncode == 0


def classify(index, data_dir=DATA):
    index.add_module_classes(data_dir / "classes", module_id())
    rows = []
    for f in sorted(data_dir.glob("*/*.json")):
        doc = json.loads(f.read_text(encoding="utf-8"))
        if not doc["_key"].startswith(("!items!", "!actors!")):
            continue  # folders and roll tables have no system counterpart to compare
        theirs = index.find(doc["type"], doc["name"])
        if not theirs:
            status, diffs = "new", []
        else:
            diffs = differences(index, doc, theirs)
            status = "conflict" if diffs else "duplicate"
        extra = "<table" in doc["system"].get("description", "")
        rows.append({"file": f, "doc": doc, "status": status, "diffs": diffs,
                     "extra": extra and status == "duplicate"})
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(prog="pdf_importer.dedupe", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--system-packs", required=True,
                    help="The system's data/packs directory (from the shadowdark repo)")
    ap.add_argument("--apply", action="store_true",
                    help="Move duplicates to data/_in-system/")
    ap.add_argument("--include-tracked", action="store_true",
                    help="Also move files already tracked by git")
    args = ap.parse_args(argv)

    index = SystemIndex(args.system_packs)
    rows = classify(index)
    for status in ("duplicate", "conflict", "new"):
        group = [r for r in rows if r["status"] == status]
        print(f"\n{status}: {len(group)}")
        if status == "new":
            continue
        for r in group:
            line = f"  {r['doc']['type']:10} {r['doc']['name']}"
            if r["diffs"]:
                line += "  -- " + "; ".join(r["diffs"])
            if r["extra"]:
                line += "  [has book tables the system version lacks]"
            print(line)

    if not args.apply:
        print("\n(dry run - pass --apply to move duplicates)")
        return 0
    moved = skipped = 0
    for r in rows:
        if r["status"] != "duplicate":
            continue
        if not args.include_tracked and _tracked(r["file"]):
            skipped += 1
            continue
        dest = DATA / "_in-system" / r["file"].parent.name
        dest.mkdir(parents=True, exist_ok=True)
        shutil.move(str(r["file"]), dest / r["file"].name)
        moved += 1
    print(f"\nmoved {moved} duplicate(s) to data/_in-system/; "
          f"left {skipped} git-tracked file(s) in place")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
