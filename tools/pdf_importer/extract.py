"""Text extraction from PDFs.

RPG books are almost always laid out in two columns. pdfplumber extracts
text in reading order only within a crop box, so each page is sliced into
vertical columns and the columns are concatenated left-to-right.
"""

import re


def parse_page_spec(spec: str, max_pages: int) -> list[int]:
    """'12-15,20' -> [12, 13, 14, 15, 20] (1-based, clamped to document)."""
    pages: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        m = re.fullmatch(r"(\d+)\s*-\s*(\d+)", part)
        if m:
            pages.extend(range(int(m.group(1)), int(m.group(2)) + 1))
        elif part.isdigit():
            pages.append(int(part))
        else:
            raise ValueError(f"Bad page spec: {part!r}")
    return [p for p in pages if 1 <= p <= max_pages]


def extract_text(pdf_path: str, pages: str | None = None, columns: int = 2) -> str:
    try:
        import pdfplumber
    except ImportError as exc:
        raise SystemExit(
            "pdfplumber is not installed. Run: py -m pip install -r tools/requirements.txt"
        ) from exc

    chunks: list[str] = []
    with pdfplumber.open(pdf_path) as pdf:
        page_numbers = (
            parse_page_spec(pages, len(pdf.pages))
            if pages
            else list(range(1, len(pdf.pages) + 1))
        )
        for number in page_numbers:
            page = pdf.pages[number - 1]
            if columns <= 1:
                chunks.append(page.extract_text() or "")
                continue
            col_width = page.width / columns
            for i in range(columns):
                box = (i * col_width, 0, (i + 1) * col_width, page.height)
                crop = page.crop(box)
                chunks.append(crop.extract_text() or "")
    return "\n".join(chunks)


# --- Class pages -----------------------------------------------------------
#
# Class pages mix layouts: a big title, two text columns, then full-width
# centered section headings (TALENTS, SPELLS KNOWN, ...) with tables under
# them. Cropping the whole page into two columns slices those tables, so
# class pages are read region by region and emitted with marker lines:
#
#   @@CLASS Bard            (only on the page that carries the class title)
#   ...two-column body text...
#   @@SECTION BARD TALENTS
#   ...full-width table text...

_TITLE_SIZE = 30
_HEADING_SIZE = 12
_FOOTER_TOP = 555


def _undouble(text: str) -> str:
    """Some titles have a doubled text layer: 'DDuueelliisstt' -> 'Duelist'."""
    words = []
    for w in text.split(" "):
        if len(w) >= 2 and len(w) % 2 == 0 and w[0::2] == w[1::2]:
            w = w[0::2]
        words.append(w)
    return " ".join(words)


def _line_size(line) -> float:
    return line["chars"][0]["size"]


def _is_section_heading(line, page_width) -> bool:
    text = line["text"].strip()
    centered = abs((line["x0"] + line["x1"]) / 2 - page_width / 2) < 20
    return (_line_size(line) > _HEADING_SIZE and text.isupper() and centered
            and _line_size(line) < _TITLE_SIZE)


def _region_lines(page, top, bottom, columns, mark_bold=False):
    """Text lines in a vertical band, read column by column.

    With mark_bold, a line that starts in a bold font is prefixed "@@B ": in
    class pages that is where a feature ("Languages.", "Weapons:") begins.
    """
    out = []
    width = page.width / columns
    for i in range(columns):
        box = (i * width, max(top, 0), (i + 1) * width, min(bottom, page.height))
        if box[3] <= box[1]:
            continue
        for line in page.crop(box).extract_text_lines():
            # Drop quotes/attributions (big, non-heading), titles and footers.
            if _line_size(line) > _HEADING_SIZE or line["top"] > _FOOTER_TOP:
                continue
            text = line["text"].strip()
            if mark_bold and "Bold" in line["chars"][0]["fontname"]:
                text = "@@B " + text
            out.append(text)
    return out


_DICE_HEADER = re.compile(r"^\d*d\d+\s+(Effect|Details)\b", re.IGNORECASE)
_LONE_ROLL_WORD = re.compile(r"^\d+(?:-\d+)?$")


def _dice_table_lines(page, top, bottom):
    """Rows of a dice table ("2d6 Effect", "d10 Effect") as @@HEAD/@@ROW lines,
    or None if the region isn't one.

    Rolls are often vertically centered beside a multi-line cell, so a row is
    every line within one line-gap of the next (clustered on vertical
    distance), with the roll taken from the left edge.
    """
    words = [w for w in page.crop((0, max(top, 0), page.width, min(bottom, _FOOTER_TOP))
                                  ).extract_words()
             if w["bottom"] - w["top"] >= 5]
    lines = _word_lines(words)
    if not lines or not _DICE_HEADER.match(" ".join(w["text"] for w in lines[0])):
        return None
    out = ["@@HEAD " + " ".join(w["text"] for w in lines[0])]
    clusters, last = [], None
    for line in lines[1:]:
        if last is not None and line[0]["top"] - last <= _ROW_GAP:
            clusters[-1].extend(line)
        else:
            clusters.append(list(line))
        last = line[0]["top"]
    for c in clusters:
        c.sort(key=lambda w: (round(w["top"]), w["x0"]))
        roll = next((w for w in c if _LONE_ROLL_WORD.match(w["text"]) and w["x0"] < 75), None)
        if roll is None:
            return None  # not the shape we understand; fall back to plain lines
        text = " ".join(w["text"] for w in c if w is not roll)
        out.append(f"@@ROW {roll['text']} | {text}")
    return out


def extract_class_text(pdf_path: str, pages: str | None = None) -> str:
    try:
        import pdfplumber
    except ImportError as exc:
        raise SystemExit(
            "pdfplumber is not installed. Run: py -m pip install -r tools/requirements.txt"
        ) from exc

    out: list[str] = []
    with pdfplumber.open(pdf_path) as pdf:
        numbers = (parse_page_spec(pages, len(pdf.pages)) if pages
                   else range(1, len(pdf.pages) + 1))
        for number in numbers:
            page = pdf.pages[number - 1]
            lines = page.extract_text_lines()
            for line in lines:
                if _line_size(line) >= _TITLE_SIZE:
                    title = re.sub(r"\s+Class$", "", _undouble(line["text"].strip()),
                                   flags=re.IGNORECASE)
                    out.append(f"@@CLASS {title}")
                    break
            headings = [l for l in lines if _is_section_heading(l, page.width)]
            tops = [l["top"] for l in headings]
            out.extend(_region_lines(page, 0, tops[0] if tops else page.height, 2,
                                     mark_bold=True))
            for i, h in enumerate(headings):
                out.append(f"@@SECTION {h['text'].strip()}")
                end = tops[i + 1] if i + 1 < len(tops) else page.height
                out.extend(_dice_table_lines(page, h["bottom"], end)
                           or _region_lines(page, h["bottom"], end, 1))
    return "\n".join(out)


# --- Ancestry pages --------------------------------------------------------
#
# An ancestry is two pages. The first has a title, then a left column of prose
# (name, flavor, talent, POPULATION, ORIGINS) beside a right-hand NAMES table.
# The second is a "<NAME> TRINKET" page: a d100 table printed as two side by
# side halves (1-50 | 51-00). Output uses the same marker style as classes:
#
#   @@ANCESTRY Dwarf
#   ...left column prose...
#   @@SECTION POPULATION
#   ...
#   @@SECTION NAMES
#   d10 Part 1 Part 2
#   1 Den- -dor
#   @@SECTION DWARF TRINKET
#   d100 Details
#   1-2 Granite dwarf figurine

_ROLL_ROW = re.compile(r"^\d+(?:-\d+)?\s")


def _column_lines(page, columns=2):
    """Yield (column index, line) for each text line, column by column."""
    width = page.width / columns
    for i in range(columns):
        crop = page.crop((i * width, 0, (i + 1) * width, page.height))
        for line in crop.extract_text_lines():
            if line["top"] > _FOOTER_TOP:
                continue
            yield i, line


def extract_ancestry_text(pdf_path: str, pages: str | None = None) -> str:
    try:
        import pdfplumber
    except ImportError as exc:
        raise SystemExit(
            "pdfplumber is not installed. Run: py -m pip install -r tools/requirements.txt"
        ) from exc

    out: list[str] = []
    with pdfplumber.open(pdf_path) as pdf:
        numbers = (parse_page_spec(pages, len(pdf.pages)) if pages
                   else range(1, len(pdf.pages) + 1))
        for number in numbers:
            page = pdf.pages[number - 1]
            full = page.extract_text_lines()
            title = next((l for l in full if _line_size(l) >= _TITLE_SIZE), None)
            name = None
            if title:
                name = re.sub(r"\s+Ancestry$", "", _undouble(title["text"].strip()),
                              flags=re.IGNORECASE)
                out.append(f"@@ANCESTRY {name}")

            trinket = next((l for l in full if _is_section_heading(l, page.width)
                            and l["text"].strip().endswith("TRINKET")), None)
            if trinket:
                out.append(f"@@SECTION {trinket['text'].strip()}")
                out.append("d100 Details")
                rows = [t for _, l in _column_lines(page)
                        if _ROLL_ROW.match(t := l["text"].strip())]
                out.extend(rows)
                # Footnote ("PCs may start with one trinket...") spans both halves.
                for l in full:
                    t = l["text"].strip()
                    if (l is not trinket and trinket["bottom"] < l["top"] <= _FOOTER_TOP
                            and not _ROLL_ROW.match(t) and not t.startswith("d100")):
                        out.append(f"@@NOTE {t}")
                continue

            for _, line in _column_lines(page):
                text = line["text"].strip()
                if _line_size(line) >= _TITLE_SIZE:
                    continue
                if _line_size(line) > _HEADING_SIZE and text.isupper():
                    # The big all-caps name under the title just repeats it.
                    if name and text.lower() == name.lower():
                        continue
                    out.append(f"@@SECTION {text}")
                else:
                    out.append(text)
    return "\n".join(out)


# --- Deity and patron pages ------------------------------------------------
#
# Each god/patron has a title, an optional alignment subtitle ("LAWFUL
# GODDESS"), flavor text in the left column, then headed sections. Centered
# headings (BOONS, SPELL PENANCE, HOLY DAYS...) introduce full-width tables;
# left-aligned "... IN THE REACHES" headings introduce two text columns
# (the tenets/demands list beside a paragraph of lore). Tables often vertically
# center the roll or name beside a multi-line cell, so rows are rebuilt by
# clustering lines on vertical gaps and assigning words to header columns.
#
#   @@ENTRY Madeera the Covenant
#   @@SUBTITLE LAWFUL GODDESS
#   ...flavor...
#   @@SECTION SPELL PENANCE
#   @@HEAD Spell Tier | Details
#   @@ROW 1 | Cleanse all rust...

_SUBTITLE_MAX_TOP = 140
_ROW_GAP = 16
_COL_GAP = 20
_DICE = re.compile(r"^\d*d\d+$", re.IGNORECASE)


def _word_lines(words):
    """Group words into visual lines (tolerance 3pt), words sorted by x."""
    lines: list[list[dict]] = []
    for w in sorted(words, key=lambda w: (w["top"], w["x0"])):
        if lines and abs(lines[-1][0]["top"] - w["top"]) <= 3:
            lines[-1].append(w)
        else:
            lines.append([w])
    return [sorted(l, key=lambda w: w["x0"]) for l in lines]


def _column_starts(header_words):
    """x positions where header cells begin (gap >= _COL_GAP, or after a dice
    word like '2d6' so the roll column splits from the text)."""
    starts = [header_words[0]["x0"]]
    for prev, w in zip(header_words, header_words[1:]):
        if w["x0"] - prev["x1"] >= _COL_GAP or (
                len(starts) == 1 and _DICE.match(header_words[0]["text"])
                and prev is header_words[0]):
            starts.append(w["x0"])
    return starts


def _grid_lines(page, top, bottom):
    # crop() keeps anything overlapping the box, so drop the clipped slivers of
    # words that straddle an edge; otherwise neighbouring section headings leak in.
    words = [w for w in page.crop((0, max(top, 0), page.width, min(bottom, page.height)))
             .extract_words(extra_attrs=["fontname"])
             # Clipped words keep a sliver of height, so require a full line.
             if w["bottom"] - w["top"] >= 5 and w["top"] <= _FOOTER_TOP]
    lines = _word_lines(words)
    if not lines:
        return []
    header = [l for l in lines if "Bold" in l[0]["fontname"]]
    head_line = header[0] if header else lines[0]
    starts = _column_starts(head_line)
    if len(starts) == 1:
        # Headers like "Spell Tier Details" have no gap to split on; fall back
        # to where the text begins on rows that start with a number.
        text_x = [l[1]["x0"] for l in lines
                  if l is not head_line and len(l) > 1 and l[0]["text"].isdigit()]
        if text_x:
            starts.append(min(text_x))
    bounds = [s - 3 for s in starts[1:]]

    def cell_of(w):
        return sum(1 for b in bounds if w["x0"] >= b)

    def cells(ws):
        out = [[] for _ in starts]
        for w in ws:
            out[cell_of(w)].append(w["text"])
        return " | ".join(" ".join(c) for c in out)

    out = ["@@HEAD " + cells(head_line)]
    body = [l for l in lines if l is not head_line]
    clusters: list[list[list[dict]]] = []
    for l in body:
        if clusters and l[0]["top"] - clusters[-1][-1][0]["top"] <= _ROW_GAP:
            clusters[-1].append(l)
        else:
            clusters.append([l])
    for c in clusters:
        out.append("@@ROW " + cells([w for l in c for w in l]))
    return out


def extract_god_text(pdf_path: str, pages: str | None = None) -> str:
    try:
        import pdfplumber
    except ImportError as exc:
        raise SystemExit(
            "pdfplumber is not installed. Run: py -m pip install -r tools/requirements.txt"
        ) from exc

    out: list[str] = []
    with pdfplumber.open(pdf_path) as pdf:
        numbers = (parse_page_spec(pages, len(pdf.pages)) if pages
                   else range(1, len(pdf.pages) + 1))
        for number in numbers:
            page = pdf.pages[number - 1]
            lines = page.extract_text_lines()
            title = next((l for l in lines if _line_size(l) >= _TITLE_SIZE), None)
            if title:
                out.append("@@ENTRY " + _undouble(title["text"].strip()))
            caps = [l for l in lines if _HEADING_SIZE < _line_size(l) < _TITLE_SIZE
                    and l["text"].strip().isupper()]
            headings = []
            for l in caps:
                # On a titled page the alignment line under the title is a
                # subtitle, not a section heading.
                if title and l["top"] < _SUBTITLE_MAX_TOP:
                    out.append("@@SUBTITLE " + l["text"].strip())
                else:
                    headings.append(l)
            first = headings[0]["top"] if headings else page.height
            out.extend(_region_lines(page, 0, first, 2))
            for i, h in enumerate(headings):
                name = h["text"].strip()
                end = headings[i + 1]["top"] if i + 1 < len(headings) else page.height
                centered = abs((h["x0"] + h["x1"]) / 2 - page.width / 2) < 8
                if centered:
                    out.append(f"@@SECTION {name}")
                    out.extend(_grid_lines(page, h["bottom"], end))
                else:
                    left, _, _ = name.partition(" IN THE REACHES")
                    left_col = _region_lines_col(page, h["bottom"], end, 0)
                    right_col = _region_lines_col(page, h["bottom"], end, 1)
                    out.append(f"@@SECTION {left}")
                    out.extend(left_col)
                    out.append("@@SECTION IN THE REACHES")
                    out.extend(right_col)
    return "\n".join(out)


def _region_lines_col(page, top, bottom, col):
    width = page.width / 2
    box = (col * width, max(top, 0), (col + 1) * width, min(bottom, page.height))
    if box[3] <= box[1]:
        return []
    return [l["text"].strip() for l in page.crop(box).extract_text_lines()
            if _line_size(l) <= _HEADING_SIZE and l["top"] <= _FOOTER_TOP]


# --- Gear / weapon / armor tables -----------------------------------------
#
# These pages hold an indented table (text starts at x=40) followed by
# left-aligned (x=36) two-column prose: item descriptions or a property
# legend. Item names wrap onto extra lines above/below their data line
# ("Chainmail," / "240 gp 1 13 + DEX mod M" / "mithral"), so rows are rebuilt
# by clustering lines on vertical gaps; the name is every word left of the
# Cost column. Output:
#
#   @@ROW Chainmail, mithral | 240 gp 1 13 + DEX mod M
#   @@ITEM Arrows. Ammunition for        (a bold line starts a new item)
#   shortbows or longbows.

_TABLE_INDENT = 38
_COINS = {"gp", "sp", "cp"}


def _cost_x(cluster):
    """x of the cost cell in a row cluster: a number before gp/sp/cp, or
    'Varies' / '-' when the price is not a fixed amount."""
    xs = []
    for line in _word_lines(cluster):
        for w, nxt in zip(line, line[1:] + [None]):
            if w["text"].isdigit() and nxt and nxt["text"] in _COINS:
                xs.append(w["x0"])
            elif w["text"] == "Varies" or (w["text"] == "-" and w["x0"] > 100):
                xs.append(w["x0"])
    return min(xs) if xs else None


def extract_item_table_text(pdf_path: str, pages: str | None = None) -> str:
    try:
        import pdfplumber
    except ImportError as exc:
        raise SystemExit(
            "pdfplumber is not installed. Run: py -m pip install -r tools/requirements.txt"
        ) from exc

    out: list[str] = []
    in_table = False  # continuation pages (no header row) keep the table going
    with pdfplumber.open(pdf_path) as pdf:
        numbers = (parse_page_spec(pages, len(pdf.pages)) if pages
                   else range(1, len(pdf.pages) + 1))
        for number in numbers:
            page = pdf.pages[number - 1]
            lines = [l for l in page.extract_text_lines()
                     if _line_size(l) <= _HEADING_SIZE and l["top"] <= _FOOTER_TOP]
            table_top = 0
            for l in lines:
                if ("Bold" in l["chars"][0]["fontname"] and l["x0"] >= _TABLE_INDENT
                        and "Cost" in l["text"].split()):
                    in_table = True
                    table_top = l["bottom"]
                    out.append("@@HEAD " + l["text"])
                    break
            body = [l for l in lines if l["top"] > table_top]
            end = next((l["top"] for l in body if l["x0"] < _TABLE_INDENT),
                       _FOOTER_TOP)
            if in_table and end > table_top:
                words = [w for w in page.crop((0, table_top, page.width, end)
                                              ).extract_words()
                         if w["bottom"] - w["top"] >= 5]
                clusters: list[list[dict]] = []
                last_top = None
                for line in _word_lines(words):
                    if last_top is not None and line[0]["top"] - last_top <= _ROW_GAP:
                        clusters[-1].extend(line)
                    else:
                        clusters.append(list(line))
                    last_top = line[0]["top"]
                for c in clusters:
                    limit = _cost_x(c)
                    if limit is None:
                        continue
                    limit -= 4
                    key = lambda w: (round(w["top"]), w["x0"])
                    name = " ".join(w["text"] for w in sorted(
                        (w for w in c if w["x0"] < limit), key=key))
                    rest = " ".join(w["text"] for w in sorted(
                        (w for w in c if w["x0"] >= limit), key=key))
                    out.append(f"@@ROW {name} | {rest}")
            for col in (0, 1):
                width = page.width / 2
                box = (col * width, end, (col + 1) * width, _FOOTER_TOP)
                if box[3] <= box[1]:
                    continue
                for l in page.crop(box).extract_text_lines():
                    if _line_size(l) > _HEADING_SIZE:
                        continue
                    bold = "Bold" in l["chars"][0]["fontname"]
                    out.append(("@@ITEM " if bold else "") + l["text"].strip())
    return "\n".join(out)


# --- Class titles ----------------------------------------------------------
#
# "<CLASS> TITLES" tables: Level | Lawful | Chaotic | Neutral, left-aligned
# with multi-word cells ("Stone Warrior"), so cells are cut at the x of each
# header word. Output:
#
#   @@TITLES BARD
#   @@TROW 1-2 | Storyteller | Guttersnipe | Seeker

def extract_title_text(pdf_path: str, pages: str | None = None) -> str:
    try:
        import pdfplumber
    except ImportError as exc:
        raise SystemExit(
            "pdfplumber is not installed. Run: py -m pip install -r tools/requirements.txt"
        ) from exc

    out: list[str] = []
    with pdfplumber.open(pdf_path) as pdf:
        numbers = (parse_page_spec(pages, len(pdf.pages)) if pages
                   else range(1, len(pdf.pages) + 1))
        for number in numbers:
            page = pdf.pages[number - 1]
            lines = page.extract_text_lines()
            heads = [l for l in lines if _HEADING_SIZE < _line_size(l) < _TITLE_SIZE
                     and l["text"].strip().endswith(" TITLES")]
            for i, h in enumerate(heads):
                end = heads[i + 1]["top"] if i + 1 < len(heads) else _FOOTER_TOP
                words = [w for w in page.crop((0, h["bottom"], page.width, end)
                                              ).extract_words()
                         if w["bottom"] - w["top"] >= 5 and w["top"] <= _FOOTER_TOP]
                rows = _word_lines(words)
                if not rows:
                    continue
                starts = [w["x0"] - 3 for w in rows[0]]  # Level, Lawful, ...
                out.append("@@TITLES " + h["text"].strip()[: -len(" TITLES")])
                for row in rows[1:]:
                    # Quotes under the last table are bigger text; stop there.
                    if not re.match(r"^\d+-\d+$", row[0]["text"]):
                        break
                    cells = [[] for _ in starts]
                    for w in row:
                        cells[sum(1 for x in starts if w["x0"] >= x) - 1].append(w["text"])
                    out.append("@@TROW " + " | ".join(" ".join(c) for c in cells))
    return "\n".join(out)
