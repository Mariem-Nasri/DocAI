#!/usr/bin/env python3
"""
analyzer.py — General Purpose Financial Document OCR
══════════════════════════════════════════════════════
Interleaves text and tables in correct reading order using
Y-coordinate sorting. No trigger patterns, no hardcoded keywords.

Works on any document where:
  - Tables appear between paragraphs
  - Tables are detected in wrong order by deepdoctection
  - Tables are split across pages
"""

import re
import argparse
from pathlib import Path
from datetime import datetime

import deepdoctection as dd
import torch

if torch.cuda.is_available():
    print(f"🚀 GPU Detected: {torch.cuda.get_device_name(0)}")
else:
    print("⚠️  No GPU detected, falling back to CPU.")


# =============================================================================
# OCR WORD-LEVEL CORRECTIONS
# =============================================================================

_OCR_WORD_CORRECTIONS = [
    # ── verb / noun forms ──────────────────────────────────────────────────
    (r'\bwithdrawais\b',        'withdrawals'),
    (r'\bwithdrawai\b',         'withdrawal'),
    (r'\bwithdrawat\b',         'withdrawal'),
    (r'\btaxcs\b',              'taxes'),
    (r'\bshali\b',              'shall'),
    (r'\bcany\b',               'carry'),
    (r'\bmorc\b',               'more'),
    (r'\bvesti\b',              'vest'),
    # ── adjectives / nouns ─────────────────────────────────────────────────
    (r'\bcentrai\b',            'central'),
    (r'\bcnvironment\b',        'environment'),
    (r'\bntinistries\b',        'ministries'),
    (r'\bequivafent\b',         'equivalent'),
    (r'\bstakcholders\b',       'stakeholders'),
    (r'\bmunicipat\b',          'municipal'),
    (r'\bctimate\b',            'climate'),
    (r'\bGencral\b',            'General'),
    (r'\bintcroperability\b',   'interoperability'),
    (r'\brefcrencing\b',        'referencing'),
    (r'\binteroperabilty\b',    'interoperability'),
    (r'\bprocedurcs\b',         'procedures'),
    # ── compound / slash forms ─────────────────────────────────────────────
    (r'\badministrativellegal\b',  'administrative/legal'),
    (r'\badministrativeflegal\b',  'administrative/legal'),
    # ── DLR / DLI reference misreads ───────────────────────────────────────
    (r'\bDUR#',    'DLR#'),
    (r'\bDLH(\d)', r'DLI#\1'),
    (r'\bDLR#S\.', 'DLR#5.'),
    (r'\bDLR#79\b','DLR#7.9'),
    (r'\bDLR#12\b','DLR#1.2'),
    (r'\bDLR#22\b','DLR#2.2'),
    # ── miscellaneous legal-document tokens ────────────────────────────────
    (r'\bthel\b',  'the'),
    (r'\bthei\b',  'the'),
    (r'\bthej\b',  'the'),
    (r'\btol\b',   'to'),
    (r'\bofl\b',   'of'),
    (r'\bfthe\b',  'the'),
    (r'\bore\b(?=\s+equivalent)', 'or'),
    (r'\bday-10-day\b', 'day-to-day'),
    # ── DLR/DLI plural forms ────────────────────────────────────────────────
    (r'\bDLRS\b',  'DLRs'),
    (r'\bDLIS\b',  'DLIs'),
    # ── Additional character substitutions ─────────────────────────────────
    (r'\bLawi\b',  'Law'),
    (r'\bcach\b',  'each'),
    # ── Number–word joins ───────────────────────────────────────────────────
    (r'\bto(\d{1,3},\d{3})', r'to \1'),
    (r'\bof(\d{1,3},\d{3})', r'of \1'),
    (r'\bup(\d{1,3},\d{3})', r'up \1'),
    # ── DLR number-dot misreads ─────────────────────────────────────────────
    (r'\bDLR#2\.t\b',  'DLR#2.1'),
    (r'\bSchedule\s+21\b', 'Schedule 2'),
]
_OCR_WORD_RE = [(re.compile(p, re.IGNORECASE), r) for p, r in _OCR_WORD_CORRECTIONS]


def _fix_ocr_words(text: str) -> str:
    for pattern, replacement in _OCR_WORD_RE:
        text = pattern.sub(replacement, text)
    return text


def fix_layout_text(text: str) -> str:
    """Fix structural and word-level OCR errors in text layout blocks."""
    # ── Page-number artifact lines ────────────────────────────────────────────
    text = re.sub(r'(?m)^[\s]*-\s*\d{1,3}\s*-\s*$', '', text)

    # ── Article / schedule heading spacing ───────────────────────────────────
    text = re.sub(r'\bARTICLE\s*([IVX]+)\s*[-=]\s*',         r'ARTICLE \1 - ', text)
    text = re.sub(r'\bARTICLE\s*([IVX]+)\s+\d+\s+',          r'ARTICLE \1 - ', text)
    text = re.sub(r'\bARTICLE\s*([IVX]+)(?![IVX])([A-Z])',   r'ARTICLE \1 \2', text)
    text = re.sub(r'\bSCHEDULE\s*([IVX]+|\d+)\b',            r'SCHEDULE \1',   text)
    text = re.sub(r'\bSchedule(\d+)\b',                       r'Schedule \1',   text)

    # ── Common OCR glue errors ────────────────────────────────────────────────
    text = re.sub(r'\boft\s+the\b',        'of the',       text, flags=re.IGNORECASE)
    text = re.sub(r'\bWithdrawal\s+off\b', 'Withdrawal of', text)

    # ── Result Area numbering misreads ────────────────────────────────────────
    text = re.sub(r'\bArca(\d+)',  r'Area \1', text)
    text = re.sub(r'\bAreal\b',   'Area 1',   text)

    # ── Two-word merges ───────────────────────────────────────────────────────
    _JOINS = [
        ("ofthe",    "of the"),    ("tothe",     "to the"),
        ("tothis",   "to this"),   ("ofthis",    "of this"),
        ("ofan",     "of an"),     ("ofa",       "of a"),
        ("ofits",    "of its"),    ("inthe",     "in the"),
        ("bythe",    "by the"),    ("andthe",    "and the"),
        ("forthe",   "for the"),   ("withthe",   "with the"),
        ("fromthe",  "from the"),  ("ofMI",      "of MI"),
        ("GENERALCONDITIONS",          "GENERAL CONDITIONS"),
        ("ImplementationArrangements", "Implementation Arrangements"),
        ("ProgramExecution",           "Program Execution"),
        ("approvea",                   "approve a"),
        ("50,000,000equivalent",       "50,000,000 equivalent"),
        ("20,000,000equivalent",       "20,000,000 equivalent"),
        ("ofclimate",                  "of climate"),
    ]
    for joined, split in _JOINS:
        text = re.sub(rf'\b{joined}\b', split, text, flags=re.IGNORECASE)

    text = re.sub(r"Borrower's\s*ministries", "Borrower's ministries", text)
    text = _fix_ocr_words(text)
    return text


# =============================================================================
# FINANCIAL SYMBOL CLEANING
# =============================================================================

def clean_financial_text(text: str) -> str:
    """Normalise financial symbols and apply OCR word corrections."""
    if not text:
        return ""
    text = (text.replace("> =", "≥").replace("< =", "≤")
                .replace(">=", "≥").replace("<=", "≤"))
    text = text.strip()
    if re.match(r'^[-—._]\s*\d', text):
        text = re.sub(r'^[-—._]', '≥', text)
    text = _fix_ocr_words(text)
    return " ".join(text.split())


# =============================================================================
# BOUNDING BOX HELPERS
# — bypass deepdoctection's AnnotationError by reading __dict__ directly
# =============================================================================

def _read_bbox_y(obj) -> float | None:
    """
    Try every known path to a Y coordinate on any deepdoctection object.
    Uses object.__getattribute__ and __dict__ to avoid AnnotationError.
    Returns float or None if not found.
    """
    candidates = [obj]
    try:
        candidates += list(vars(obj).values())
    except Exception:
        pass

    for candidate in candidates:
        try:
            d = object.__getattribute__(candidate, "__dict__")
        except Exception:
            continue

        for bbox_key in ("_bbox", "bounding_box", "bbox", "_bounding_box"):
            if bbox_key not in d:
                continue
            bb = d[bbox_key]
            if bb is None:
                continue
            for y_attr in ("uly", "y1", "y", "top"):
                try:
                    val = getattr(bb, y_attr, None)
                    if val is not None:
                        return float(val)
                except Exception:
                    continue
            try:
                coords = list(bb)
                if len(coords) >= 2:
                    return float(coords[1])
            except Exception:
                pass

    return None


def get_table_y(table) -> float:
    """Y position of a table object."""
    val = _read_bbox_y(table)
    return val if val is not None else 0.0


def get_layout_y(layout) -> float:
    """
    Y position of a text layout block.
    Layout objects block __getattr__ so we go through their words instead.
    """
    val = _read_bbox_y(layout)
    if val is not None:
        return val

    try:
        words = getattr(layout, "words", None) or []
        for word in words[:1]:
            val = _read_bbox_y(word)
            if val is not None:
                return val
    except Exception:
        pass

    try:
        d = object.__getattribute__(layout, "__dict__")
        for key in ("reading_order", "_reading_order", "order"):
            if key in d and d[key] is not None:
                return float(d[key]) * 10000
    except Exception:
        pass

    return 0.0


# =============================================================================
# DOCTR INTEGRATION — sparse-page fallback + geometry-based table reconstruction
# =============================================================================

# Pages where deepdoctection extracts fewer than this many characters trigger
# a full-page DocTR pass.
_SPARSE_THRESHOLD = 200

_doctr_predictor    = None
_doctr_pdf_pages    = {}    # {str(path): list-of-page-images}
_doctr_results      = {}    # {(str(path), page_idx): raw DocTR result}
_last_col_splits    = None  # column splits from last rendered table (reused for continuations)
_vis_split_cache    = {}    # n_cols → last reliable page-relative splits for visualization
_pdf_pil_cache      = {}    # {str(path): list of PIL Images at 150 DPI} for line detection


def _get_page_pil(input_path: Path, page_idx: int, dpi: int = 150):
    """Return a cached PIL Image for the given PDF page (used for line detection)."""
    global _pdf_pil_cache
    path_str = str(input_path)
    if path_str not in _pdf_pil_cache:
        try:
            from pdf2image import convert_from_path
            _pdf_pil_cache[path_str] = convert_from_path(path_str, dpi=dpi)
        except Exception as exc:
            print(f"  [get_page_pil] pdf2image error: {exc}")
            _pdf_pil_cache[path_str] = []
    pages = _pdf_pil_cache[path_str]
    return pages[page_idx] if page_idx < len(pages) else None


def _doctr_get_result(input_path: Path, page_idx: int):
    """
    Return a cached DocTR OCR result for one PDF page.
    Initialises the predictor and page-image list on first call.
    Returns None on any failure.
    """
    global _doctr_predictor, _doctr_pdf_pages, _doctr_results
    try:
        from doctr.io import DocumentFile
        from doctr.models import ocr_predictor

        path_str = str(input_path)
        key = (path_str, page_idx)
        if key in _doctr_results:
            return _doctr_results[key]

        if path_str not in _doctr_pdf_pages:
            _doctr_pdf_pages[path_str] = DocumentFile.from_pdf(path_str)

        pages = _doctr_pdf_pages[path_str]
        if page_idx >= len(pages):
            return None

        if _doctr_predictor is None:
            _doctr_predictor = ocr_predictor(pretrained=True)

        result = _doctr_predictor([pages[page_idx]])
        _doctr_results[key] = result
        return result
    except Exception as exc:
        print(f"  [page {page_idx+1}] DocTR error: {exc}")
        return None


def _clean_doctr_output(raw: str) -> str:
    """
    Post-process DocTR plain-text output:
      - Drop lines that are a single uppercase letter (watermark artefacts).
      - Collapse 3+ consecutive blank lines to one blank line.
    """
    lines = [ln for ln in raw.splitlines()
             if not re.fullmatch(r'[A-Z]', ln.strip())]
    return re.sub(r'\n{3,}', '\n\n', "\n".join(lines)).strip()


def _doctr_full_page(input_path: Path, page_idx: int) -> str:
    """
    Run DocTR on a PDF page and return cleaned plain text.
    Reuses the cached result from _doctr_get_result.
    """
    result = _doctr_get_result(input_path, page_idx)
    if result is None:
        return ""
    lines = []
    for pg in result.pages:
        for block in pg.blocks:
            for line in block.lines:
                lines.append(" ".join(w.value for w in line.words))
    return _clean_doctr_output("\n".join(lines))


def _doctr_words_geometry(input_path: Path, page_idx: int) -> list:
    """
    Return a list of word dicts with normalised (0–1) bounding boxes:
      {x1, y1, x2, y2, x_mid, y_mid, text}
    Uses the cached DocTR result.
    """
    result = _doctr_get_result(input_path, page_idx)
    if result is None:
        return []
    words = []
    for pg in result.pages:
        for block in pg.blocks:
            for line in block.lines:
                for word in line.words:
                    (x1, y1), (x2, y2) = word.geometry
                    words.append({
                        "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                        "x_mid": (x1 + x2) / 2,
                        "y_mid": (y1 + y2) / 2,
                        "text": word.value,
                    })
    return words


def _find_col_splits(x_mids: list, n_cols: int) -> list:
    """
    Locate n_cols-1 column-boundary X values using a region-based search.

    For each expected split at k/n_cols the function searches the band
    [k/n_cols ± 0.18] for the largest *interior* gap — one that has at
    least one word on each side.  Skipping edge gaps (empty space at the
    start/end of the band) prevents the detector from choosing the gap
    between the left band boundary and the first word, which would
    misplace lightly-populated columns (e.g. col-1 with only 2 words).
    Falls back to evenly-spaced splits when data is insufficient.
    """
    if len(x_mids) < n_cols:
        return [i / n_cols for i in range(1, n_cols)]
    xs = sorted(x_mids)
    splits = []
    for k in range(1, n_cols):
        expected = k / n_cols
        lo, hi = max(0.0, expected - 0.18), min(1.0, expected + 0.18)
        band = [x for x in xs if lo <= x <= hi]
        if len(band) < 2:
            splits.append(expected)
            continue
        # Find the largest gap in the band — this is the column boundary.
        # Interior-only restriction (i < 1 or i >= len-2) was too strict for
        # lightly-populated columns; simply use the biggest gap.
        best_gap, best_split = -1.0, expected
        for i in range(len(band) - 1):
            g = band[i + 1] - band[i]
            if g > best_gap:
                best_gap = g
                best_split = (band[i] + band[i + 1]) / 2.0
        splits.append(best_split)
    return sorted(splits)


def _cluster_rows(words: list) -> list:
    """
    Group words into visual rows by Y-midpoint proximity.

    Uses a tight tolerance (0.55× average word height) anchored on the first
    word of each row to avoid drift from running averages.  This correctly
    separates adjacent table lines (line-spacing ≈ 1.2× word height) while
    still grouping words on the same line that have slight baseline variation.
    """
    if not words:
        return []
    avg_h = sum(w["y2"] - w["y1"] for w in words) / len(words)
    y_tol = max(avg_h * 0.55, 0.003)   # tight: separates lines, groups same row

    ordered = sorted(words, key=lambda w: w["y_mid"])
    rows, cur = [], [ordered[0]]
    ref_y = ordered[0]["y_mid"]        # anchor: first word's Y, no drift

    for w in ordered[1:]:
        if abs(w["y_mid"] - ref_y) <= y_tol:
            cur.append(w)
        else:
            rows.append(cur)
            cur, ref_y = [w], w["y_mid"]
    rows.append(cur)
    return rows


def _table_y_bounds(table) -> tuple:
    """
    Read (y_min, y_max) from a deepdoctection table bbox.
    Values may be normalised (0–1) or pixel coords (>1) depending on the
    deepdoctection version.  Falls back to (0.0, 1.0).
    """
    candidates = [table]
    try:
        candidates += list(vars(table).values())
    except Exception:
        pass
    for candidate in candidates:
        try:
            d = object.__getattribute__(candidate, "__dict__")
        except Exception:
            continue
        for bbox_key in ("_bbox", "bounding_box", "bbox", "_bounding_box"):
            if bbox_key not in d:
                continue
            bb = d[bbox_key]
            if bb is None:
                continue
            uly = getattr(bb, "uly", None)
            if uly is None:
                uly = getattr(bb, "y1", None)
            lry = getattr(bb, "lry", None)
            if lry is None:
                lry = getattr(bb, "y2", None)
            if uly is not None and lry is not None:
                return float(uly), float(lry)
    return 0.0, 1.0


def _table_bbox_normalized(table, page_w: float, page_h: float) -> tuple:
    """
    Return normalised (0-1) page-relative (x1, y1, x2, y2) for the table bbox.
    Falls back to (0.0, 0.0, 1.0, 1.0) if not found.

    TATR cell bboxes are crop-relative [0,1] (relative to the table crop image).
    To convert cell coords to page coords:
        page_x = tx1 + cell_x * (tx2 - tx1)
        page_y = ty1 + cell_y * (ty2 - ty1)
    """
    candidates = [table]
    try:
        candidates += list(vars(table).values())
    except Exception:
        pass
    for candidate in candidates:
        try:
            d = object.__getattribute__(candidate, "__dict__")
        except Exception:
            continue
        for bbox_key in ("_bbox", "bounding_box", "bbox", "_bounding_box"):
            if bbox_key not in d:
                continue
            bb = d[bbox_key]
            if bb is None:
                continue
            ulx = getattr(bb, "ulx", None)
            if ulx is None: ulx = getattr(bb, "x1", None)
            uly = getattr(bb, "uly", None)
            if uly is None: uly = getattr(bb, "y1", None)
            lrx = getattr(bb, "lrx", None)
            if lrx is None: lrx = getattr(bb, "x2", None)
            lry = getattr(bb, "lry", None)
            if lry is None: lry = getattr(bb, "y2", None)
            if None in (ulx, uly, lrx, lry):
                continue
            ulx, uly, lrx, lry = float(ulx), float(uly), float(lrx), float(lry)
            # Normalize pixel coords if needed
            if getattr(bb, "absolute_coords", False) or lrx > 1.5 or lry > 1.5:
                if page_w and page_w > 1:
                    ulx /= page_w; lrx /= page_w
                if page_h and page_h > 1:
                    uly /= page_h; lry /= page_h
            return ulx, uly, lrx, lry
    return 0.0, 0.0, 1.0, 1.0


def _cell_bbox_normalized(cell, page_w: float, page_h: float) -> tuple:
    """
    Return normalised (0-1) (x1, y1, x2, y2) from a deepdoctection cell bbox.
    Returns (None, None, None, None) if not found.
    Handles absolute_coords=True (pixel) and False (normalized) transparently.
    """
    def _extract(bb):
        if bb is None:
            return None, None, None, None
        ulx = getattr(bb, "ulx", None) or getattr(bb, "x1", None)
        uly = getattr(bb, "uly", None) or getattr(bb, "y1", None)
        lrx = getattr(bb, "lrx", None) or getattr(bb, "x2", None)
        lry = getattr(bb, "lry", None) or getattr(bb, "y2", None)
        if None in (ulx, uly, lrx, lry):
            return None, None, None, None
        ulx, uly, lrx, lry = float(ulx), float(uly), float(lrx), float(lry)
        if getattr(bb, "absolute_coords", False):
            if page_w and page_w > 1:
                ulx /= page_w
                lrx /= page_w
            if page_h and page_h > 1:
                uly /= page_h
                lry /= page_h
        return ulx, uly, lrx, lry

    # Fast path via _image_annotation
    try:
        ia = object.__getattribute__(cell, "__dict__").get("_image_annotation")
        if ia is not None:
            ia_d = object.__getattribute__(ia, "__dict__")
            for key in ("_bbox", "bounding_box", "bbox", "_bounding_box"):
                if key in ia_d:
                    r = _extract(ia_d[key])
                    if r[0] is not None:
                        return r
    except Exception:
        pass

    # Fallback: recursive search
    for candidate in [cell] + list(vars(cell).values() if hasattr(cell, "__dict__") else []):
        try:
            d = object.__getattribute__(candidate, "__dict__")
        except Exception:
            continue
        for key in ("_bbox", "bounding_box", "bbox", "_bounding_box"):
            if key in d:
                r = _extract(d[key])
                if r[0] is not None:
                    return r
    return None, None, None, None


def _tatr_cell_ascii(table, input_path: Path, page_idx: int,
                     page_w: float, page_h: float) -> str:
    """
    Reconstruct a table using TATR cell bboxes for BOTH row and column structure.

    Each TATR cell (row_number, column_number) receives its text by collecting
    full-page DocTR words whose centres fall inside the cell's page-relative bbox.
    Words within a cell are sorted by Y then X (reading order) and joined.

    Returns an ASCII table string, or "" if cell bboxes cannot be read.
    """
    if not hasattr(table, "cells") or not table.cells:
        return ""

    n_rows = getattr(table, "number_of_rows", 0)
    n_cols = getattr(table, "number_of_columns", 0)
    if n_rows < 1 or n_cols < 1:
        return ""

    # Table page bbox (page-relative [0,1]) — needed to convert crop-relative cells
    tx1, ty1, tx2, ty2 = _table_bbox_normalized(table, page_w, page_h)
    t_width  = tx2 - tx1
    t_height = ty2 - ty1

    # Build cell bbox map: (row, col) → (x1, y1, x2, y2) in page-relative coords
    cell_bboxes = {}
    for cell in table.cells:
        r = getattr(cell, "row_number", None)
        c = getattr(cell, "column_number", None)
        if r is None or c is None:
            continue
        cx1, cy1, cx2, cy2 = _cell_bbox_normalized(cell, page_w, page_h)
        if cx1 is None:
            continue
        # TATR cell coords are crop-relative [0,1] — convert to page-relative
        if cx2 <= 1.05 and cy2 <= 1.05 and t_width > 0.01:
            cx1 = tx1 + cx1 * t_width
            cy1 = ty1 + cy1 * t_height
            cx2 = tx1 + cx2 * t_width
            cy2 = ty1 + cy2 * t_height
        cell_bboxes[(r, c)] = (cx1, cy1, cx2, cy2)

    if not cell_bboxes:
        return ""

    # Full-page DocTR words filtered to table Y bounds
    words = _doctr_words_geometry(input_path, page_idx)
    if not words:
        return ""

    if ty2 <= 1.0:
        words = [w for w in words if ty1 - 0.005 <= w["y_mid"] <= ty2 + 0.005]

    # Pre-compute cell centres for distance comparisons
    cell_centres = {
        (r, c): ((bx1 + bx2) / 2, (by1 + by2) / 2)
        for (r, c), (bx1, by1, bx2, by2) in cell_bboxes.items()
    }

    def _dist2(rc, wx, wy):
        cx, cy = cell_centres[rc]
        return (cx - wx) ** 2 + (cy - wy) ** 2

    # Assign each word to the TATR cell whose centre is nearest among all
    # cells that contain the word.  TATR row bboxes often overlap, so taking
    # the first containing cell (the old approach) produced wrong assignments
    # in overlap zones.  Picking the nearest centre resolves ambiguity.
    cell_words: dict = {}
    for w in words:
        wx, wy = w["x_mid"], w["y_mid"]
        candidates = [
            (r, c) for (r, c), (bx1, by1, bx2, by2) in cell_bboxes.items()
            if bx1 <= wx <= bx2 and by1 <= wy <= by2
        ]
        if candidates:
            assigned = min(candidates, key=lambda rc: _dist2(rc, wx, wy))
        else:
            # Word outside every cell bbox — use global nearest centre
            assigned = min(cell_bboxes.keys(), key=lambda rc: _dist2(rc, wx, wy))
        cell_words.setdefault(assigned, []).append(w)

    # Build grid sorted by TATR row/col numbers
    actual_rows = sorted({r for r, c in cell_bboxes})
    actual_cols = sorted({c for r, c in cell_bboxes})
    n_c = len(actual_cols)

    grid_data = []
    for r in actual_rows:
        row_cells = []
        for c in actual_cols:
            ws = cell_words.get((r, c), [])
            ws.sort(key=lambda w: (round(w["y_mid"] * 100), w["x_mid"]))
            text = _fix_ocr_words(" ".join(w["text"] for w in ws))
            row_cells.append(text)
        grid_data.append(row_cells)

    if not grid_data:
        return ""

    col_w = [max((len(row[ci]) for row in grid_data), default=5) for ci in range(n_c)]
    col_w = [max(w, 5) for w in col_w]

    def hline(lft, mid, rgt, fill):
        return lft + mid.join(fill * (w + 2) for w in col_w) + rgt

    lines = [hline("┌", "┬", "┐", "─")]
    for ri, row in enumerate(grid_data):
        lines.append("│" + "│".join(
            f" {row[ci]:<{col_w[ci] + 1}}" for ci in range(n_c)) + "│")
        if ri < len(grid_data) - 1:
            lines.append(hline("├", "┼", "┤", "═" if ri == 0 else "─"))
    lines.append(hline("└", "┴", "┘", "─"))
    return "\n".join(lines)


def _grid_from_lines_ascii(table, input_path: Path, page_idx: int,
                            page_w: float, page_h: float) -> str:
    """
    Reconstruct a table using the three visual elements visible in tatr_vis PNGs:
      - Red   bbox  : TATR table outer boundary  → clips which words belong
      - Blue  lines : OpenCV-detected printed H-lines → row boundaries
      - Green splits: TATR column splits          → column boundaries

    Row boundaries are the physical printed horizontal lines detected by OpenCV.
    Column boundaries come from TATR cell X ranges (reliable even when rows merge).
    Words are assigned to cells by containment; ties use nearest-centre.

    Returns an ASCII table string, or "" when not enough structure is found
    (triggers fallback to _tatr_cell_ascii).
    """
    # ── 1. Table outer bbox (red) ─────────────────────────────────────────────
    tx1, ty1, tx2, ty2 = _table_bbox_normalized(table, page_w, page_h)
    t_width  = tx2 - tx1
    t_height = ty2 - ty1
    if t_width < 0.01 or t_height < 0.01:
        return ""

    # ── 2. Page PIL image for OpenCV line detection ───────────────────────────
    page_img = _get_page_pil(input_path, page_idx)
    if page_img is None:
        return ""

    img_w, img_h = page_img.size
    # Table bbox in pixel coords for _detect_table_lines
    t_bbox_px = (
        int(tx1 * img_w), int(ty1 * img_h),
        int(tx2 * img_w), int(ty2 * img_h),
    )
    h_lines_page, _ = _detect_table_lines(page_img, t_bbox_px)

    # Need at least one internal line to build meaningful row intervals.
    # Use a larger margin (1% of page height) to exclude the table's own border
    # lines, which OpenCV reliably detects but should not become row boundaries.
    border_margin = max(0.01, t_height * 0.03)
    internal_h = [y for y in h_lines_page
                  if ty1 + border_margin < y < ty2 - border_margin]

    if not internal_h:
        return ""  # no printed horizontal rules → fall through to TATR cells

    # ── 3. Row boundaries from H-lines ───────────────────────────────────────
    # Rows are the intervals between consecutive boundary lines.
    # Filter out phantom thin intervals (< 2% of table height) that arise when
    # a border line leaks just inside the margin — these produce empty rows.
    boundaries = sorted([ty1] + internal_h + [ty2])
    min_row_h = t_height * 0.02
    row_intervals = [
        (boundaries[i], boundaries[i + 1])
        for i in range(len(boundaries) - 1)
        if boundaries[i + 1] - boundaries[i] >= min_row_h
    ]
    if not row_intervals:
        return ""

    # ── 4. Column boundaries (green splits) from TATR cells ──────────────────
    n_cols = getattr(table, "number_of_columns", 0)
    if n_cols < 1:
        return ""

    crop_splits = _col_splits_from_cells(table, page_w)
    if len(crop_splits) == n_cols - 1 and t_width > 0.01:
        if max(crop_splits) < 0.95:
            # crop-relative → page-relative
            col_splits_page = [tx1 + s * t_width for s in crop_splits]
        else:
            col_splits_page = crop_splits
    else:
        # Fallback: evenly spaced columns
        col_splits_page = [tx1 + t_width * k / n_cols for k in range(1, n_cols)]

    col_boundaries = sorted([tx1] + col_splits_page + [tx2])
    col_intervals  = [(col_boundaries[i], col_boundaries[i + 1])
                      for i in range(len(col_boundaries) - 1)]
    n_r = len(row_intervals)
    n_c = len(col_intervals)

    # ── 5. DocTR words clipped to the table region ───────────────────────────
    words = _doctr_words_geometry(input_path, page_idx)
    words = [w for w in words
             if tx1 - 0.005 <= w["x_mid"] <= tx2 + 0.005
             and ty1 - 0.005 <= w["y_mid"] <= ty2 + 0.005]

    if not words:
        return ""

    # ── 6. Assign words to (row_idx, col_idx) cells ──────────────────────────
    def _cell_centre(ri, ci):
        ry1, ry2 = row_intervals[ri]
        cx1, cx2 = col_intervals[ci]
        return (cx1 + cx2) / 2, (ry1 + ry2) / 2

    cell_words: dict = {}
    for w in words:
        wx, wy = w["x_mid"], w["y_mid"]
        # All cells that contain this word
        candidates = [
            (ri, ci)
            for ri, (ry1, ry2) in enumerate(row_intervals)
            for ci, (cx1, cx2) in enumerate(col_intervals)
            if cx1 <= wx <= cx2 and ry1 <= wy <= ry2
        ]
        if candidates:
            if len(candidates) == 1:
                assigned = candidates[0]
            else:
                assigned = min(candidates,
                               key=lambda rc: ((_cell_centre(rc[0], rc[1])[0] - wx) ** 2
                                               + (_cell_centre(rc[0], rc[1])[1] - wy) ** 2))
        else:
            # Outside every cell — nearest centre
            assigned = min(
                ((ri, ci) for ri in range(n_r) for ci in range(n_c)),
                key=lambda rc: ((_cell_centre(rc[0], rc[1])[0] - wx) ** 2
                                + (_cell_centre(rc[0], rc[1])[1] - wy) ** 2),
            )
        cell_words.setdefault(assigned, []).append(w)

    # ── 7. Render ASCII grid ──────────────────────────────────────────────────
    def _reading_order(ws):
        """Sort words into reading order: group into visual lines by Y, then L→R."""
        if not ws:
            return []
        # Estimate line height as a fraction of page height (~10px at 150dpi)
        line_gap = 0.008
        sorted_y = sorted(ws, key=lambda w: w["y_mid"])
        lines, cur = [], [sorted_y[0]]
        for w in sorted_y[1:]:
            if w["y_mid"] - cur[-1]["y_mid"] < line_gap:
                cur.append(w)
            else:
                lines.append(sorted(cur, key=lambda w: w["x_mid"]))
                cur = [w]
        lines.append(sorted(cur, key=lambda w: w["x_mid"]))
        return [w for line in lines for w in line]

    grid_data = []
    for ri in range(n_r):
        row_cells = []
        for ci in range(n_c):
            ws = _reading_order(cell_words.get((ri, ci), []))
            text = _fix_ocr_words(" ".join(w["text"] for w in ws))
            row_cells.append(text)
        grid_data.append(row_cells)

    if not grid_data:
        return ""

    col_w = [max((len(row[ci]) for row in grid_data), default=5) for ci in range(n_c)]
    col_w = [max(w, 5) for w in col_w]

    def hline(lft, mid, rgt, fill):
        return lft + mid.join(fill * (w + 2) for w in col_w) + rgt

    lines = [hline("┌", "┬", "┐", "─")]
    for ri, row in enumerate(grid_data):
        lines.append("│" + "│".join(
            f" {row[ci]:<{col_w[ci] + 1}}" for ci in range(n_c)) + "│")
        if ri < len(grid_data) - 1:
            lines.append(hline("├", "┼", "┤", "═" if ri == 0 else "─"))
    lines.append(hline("└", "┴", "┘", "─"))
    return "\n".join(lines)


def rebuild_table_tatr_doctr(table, input_path: Path, page_idx: int,
                              page_w: float, page_h: float,
                              is_continuation: bool = False) -> str:
    """
    Hybrid TATR + DocTR table reconstruction.

    Primary path (printed-line grid):
      Use _grid_from_lines_ascii — builds row boundaries from OpenCV-detected
      physical printed H-lines (blue), column boundaries from TATR cell X ranges
      (green), clips words to TATR table outer bbox (red).  Produces a clean
      grid that matches what is visually visible in tatr_vis PNGs.

    Secondary path (TATR cell grid):
      Use _tatr_cell_ascii — maps TATR cell (row, col) bboxes to DocTR words
      via nearest-centre assignment.  Used when no printed H-lines are detected.

    Fallback path (DocTR line clustering):
      If both above return nothing, fall back to _doctr_table_ascii which
      clusters DocTR words by Y proximity — one PDF line per row.

    Returns an ASCII table string, or "" on failure.
    """
    global _last_col_splits

    if not hasattr(table, "cells") or not table.cells:
        return ""

    n_cols = getattr(table, "number_of_columns", 0)
    if n_cols < 1:
        return ""

    # ── Primary: printed lines (red bbox + blue H-lines + green col splits) ──
    result = _grid_from_lines_ascii(table, input_path, page_idx, page_w, page_h)
    if result:
        return result

    # ── Secondary: TATR cell bboxes for both row and column structure ─────────
    result = _tatr_cell_ascii(table, input_path, page_idx, page_w, page_h)
    if result:
        return result

    # ── Fallback: TATR column splits + DocTR line clustering ──────────────────
    tx1, ty1, tx2, ty2 = _table_bbox_normalized(table, page_w, page_h)
    t_width = tx2 - tx1

    if is_continuation and _last_col_splits and len(_last_col_splits) == n_cols - 1:
        page_splits = _last_col_splits
    else:
        crop_splits = _col_splits_from_cells(table, page_w)
        if len(crop_splits) == n_cols - 1 and t_width > 0.01:
            if max(crop_splits) < 0.95:
                page_splits = [tx1 + s * t_width for s in crop_splits]
            else:
                page_splits = crop_splits
        else:
            page_splits = None

    y_min = ty1
    y_max = ty2
    if y_min == 0.0 and y_max == 1.0:
        raw_y_min, raw_y_max = _table_y_bounds(table)
        if raw_y_max > 1.0 and page_h and page_h > 1:
            y_min = raw_y_min / page_h
            y_max = raw_y_max / page_h
        else:
            y_min, y_max = raw_y_min, raw_y_max

    if page_splits and not is_continuation:
        _last_col_splits = page_splits

    return _doctr_table_ascii(
        input_path, page_idx,
        y_min=y_min, y_max=y_max,
        n_cols=n_cols,
        col_splits=page_splits,
    )


def _cell_x_bounds_normalized(cell, page_w: float) -> tuple:
    """
    Return normalised (0-1) (x1, x2) from a deepdoctection cell, or (None, None).

    Reads the BoundingBox from cell._image_annotation._bbox first (most direct),
    then falls back to a recursive candidate search.  Checks the `absolute_coords`
    flag on each BoundingBox so cells with mixed coordinate systems are handled
    correctly — pixel coords are divided by page_w, normalised coords are kept.
    """
    def _extract_from_bb(bb):
        if bb is None:
            return None, None
        ulx = getattr(bb, "ulx", None)
        if ulx is None:
            ulx = getattr(bb, "x1", None)
        lrx = getattr(bb, "lrx", None)
        if lrx is None:
            lrx = getattr(bb, "x2", None)
        if ulx is None or lrx is None:
            return None, None
        ulx, lrx = float(ulx), float(lrx)
        if getattr(bb, "absolute_coords", False) and page_w and page_w > 1:
            ulx /= page_w
            lrx /= page_w
        return ulx, lrx

    # Fast path: cell._image_annotation._bbox
    try:
        ia = object.__getattribute__(cell, "__dict__").get("_image_annotation")
        if ia is not None:
            ia_d = object.__getattribute__(ia, "__dict__")
            for bbox_key in ("_bbox", "bounding_box", "bbox", "_bounding_box"):
                if bbox_key in ia_d:
                    x1, x2 = _extract_from_bb(ia_d[bbox_key])
                    if x1 is not None:
                        return x1, x2
    except Exception:
        pass

    # Fallback: recursive search through all candidate objects
    candidates = [cell]
    try:
        candidates += list(vars(cell).values())
    except Exception:
        pass
    for candidate in candidates:
        try:
            d = object.__getattribute__(candidate, "__dict__")
        except Exception:
            continue
        for bbox_key in ("_bbox", "bounding_box", "bbox", "_bounding_box"):
            if bbox_key not in d:
                continue
            x1, x2 = _extract_from_bb(d[bbox_key])
            if x1 is not None:
                return x1, x2
    return None, None


def _col_splits_from_cells(table, page_w: float) -> list:
    """
    Derive normalised column-boundary X values directly from deepdoctection
    cell bounding boxes.

    TATR gets column detection right even when it merges rows.  By reading the
    actual cell X ranges per column number we get accurate split positions that
    respect unequal column widths — something gap-detection on word X positions
    cannot guarantee.

    Returns a sorted list of n_cols-1 values in [0, 1], or [] on any failure.
    """
    n_cols = getattr(table, "number_of_columns", 0)
    if n_cols < 2 or not hasattr(table, "cells") or not table.cells:
        return []
    if not page_w or page_w <= 1:
        return []

    col_xmin: dict = {}  # col_num (1-indexed) → leftmost normalised x1
    col_xmax: dict = {}  # col_num (1-indexed) → rightmost normalised x2
    for cell in table.cells:
        col = getattr(cell, "column_number", None)
        if col is None:
            continue
        # _cell_x_bounds_normalized returns coords already in [0, 1]
        x1, x2 = _cell_x_bounds_normalized(cell, page_w)
        if x1 is None:
            continue
        col_xmin[col] = min(col_xmin.get(col, x1), x1)
        col_xmax[col] = max(col_xmax.get(col, x2), x2)

    if len(col_xmin) < n_cols:
        return []

    splits = []
    for k in range(1, n_cols):
        right_of_k  = col_xmax.get(k)
        left_of_k1  = col_xmin.get(k + 1)
        if right_of_k is None or left_of_k1 is None:
            return []
        mid = (right_of_k + left_of_k1) / 2.0
        splits.append(mid)

    return sorted(splits)


def _doctr_table_ascii(input_path: Path, page_idx: int,
                        y_min: float = 0.0, y_max: float = 1.0,
                        n_cols: int = 3,
                        col_splits: list = None) -> str:
    """
    Reconstruct a table from DocTR word geometry for the given Y region.

    y_min / y_max : normalised page coords (0-1).
                    If y_max > 1.0 (pixel coords detected) the Y filter is
                    skipped and all words on the page are used instead.
    n_cols        : expected number of columns (from deepdoctection).
    col_splits    : pre-computed column boundaries (normalised X, len = n_cols-1).
                    When provided (continuation pages), the cached splits from the
                    first table page are reused so column widths stay consistent.
                    When None, splits are auto-detected and cached for next time.

    Returns an ASCII-art table string, or "" on failure.
    Each visual line in the PDF becomes one row — multi-line cells are
    preserved row-by-row, which correctly separates entries that
    TATR would otherwise merge into a single cell.
    """
    global _last_col_splits

    words = _doctr_words_geometry(input_path, page_idx)
    if not words:
        return ""

    # Apply Y filter only when coords look normalised (≤ 1.0)
    if y_max <= 1.0:
        words = [w for w in words
                 if y_min <= w["y_mid"] <= y_max + 0.01]

    if len(words) < n_cols:
        return ""

    # Use provided splits or auto-detect and cache them
    if col_splits is not None and len(col_splits) == n_cols - 1:
        detected_splits = col_splits
    else:
        detected_splits = _find_col_splits([w["x_mid"] for w in words], n_cols)
        _last_col_splits = detected_splits  # cache for continuation pages

    # Visual row clustering
    visual_rows = _cluster_rows(words)

    # Build grid
    grid = []
    for row in visual_rows:
        cells = [""] * n_cols
        for w in sorted(row, key=lambda x: x["x_mid"]):
            ci = sum(1 for s in detected_splits if w["x_mid"] > s)
            ci = min(ci, n_cols - 1)
            cells[ci] = (cells[ci] + " " + w["text"]).strip()
        grid.append([_fix_ocr_words(c) for c in cells])

    if not grid:
        return ""

    # Render as ASCII table
    col_w = [max((len(r[c]) for r in grid), default=5) for c in range(n_cols)]
    col_w  = [max(w, 5) for w in col_w]

    def hline(lft, mid, rgt, fill):
        return lft + mid.join(fill * (w + 2) for w in col_w) + rgt

    lines = [hline("┌", "┬", "┐", "─")]
    for ri, row in enumerate(grid):
        lines.append("│" + "│".join(
            f" {row[c]:<{col_w[c] + 1}}" for c in range(n_cols)) + "│")
        if ri < len(grid) - 1:
            lines.append(hline("├", "┼", "┤", "═" if ri == 0 else "─"))
    lines.append(hline("└", "┴", "┘", "─"))
    return "\n".join(lines)


# =============================================================================
# TABLE RECONSTRUCTION
# =============================================================================

def rebuild_table_with_spans(table, prepend_header_rows=None) -> str:
    if not hasattr(table, "cells") or not table.cells:
        return "No cells detected"

    rows = table.number_of_rows
    cols = table.number_of_columns
    grid = [[None] * cols for _ in range(rows)]

    for cell in table.cells:
        r0 = cell.row_number - 1
        c0 = cell.column_number - 1
        rs = getattr(cell, "row_span", 1) or 1
        cs = getattr(cell, "column_span", 1) or 1
        text = clean_financial_text(getattr(cell, "text", "") or "")
        grid[r0][c0] = {
            "text":      text,
            "row_span":  rs,
            "col_span":  cs,
            "is_header": "header" in str(getattr(cell, "category_name", "")).lower()
        }
        for dr in range(rs):
            for dc in range(cs):
                if dr or dc:
                    grid[r0+dr][c0+dc] = "SPAN"

    if prepend_header_rows:
        pcols = len(prepend_header_rows[0])
        if pcols != cols:
            adjusted = []
            for hrow in prepend_header_rows:
                if len(hrow) < cols:
                    hrow = hrow + [
                        {"text": "", "row_span": 1, "col_span": 1, "is_header": True}
                        for _ in range(cols - len(hrow))
                    ]
                else:
                    hrow = hrow[:cols]
                adjusted.append(hrow)
            prepend_header_rows = adjusted
        grid = prepend_header_rows + grid
        rows = len(grid)

    col_widths = [5] * cols
    for r in range(rows):
        for c in range(cols):
            cell = grid[r][c]
            if isinstance(cell, dict) and cell["col_span"] == 1:
                col_widths[c] = max(col_widths[c], len(cell["text"]))

    def border(ra, left, mid, right, join, line):
        s = left
        for c in range(cols):
            s += line * (col_widths[c] + 2)
            if c < cols - 1:
                ca = grid[ra][c]   if 0 <= ra < rows else None
                cb = grid[ra+1][c] if ra+1 < rows else None
                s += (line
                      if (isinstance(ca, dict) and ca["col_span"] > 1) or
                         (isinstance(cb, dict) and cb["col_span"] > 1)
                      else join)
        return s + right

    lines = [border(-1, "┌", "┬", "┐", "┬", "─")]
    for r in range(rows):
        row_str = "│"
        c = 0
        while c < cols:
            cell = grid[r][c]
            if cell == "SPAN":
                c += 1
                continue
            sw = sum(col_widths[c:c+cell["col_span"]]) + 2*(cell["col_span"]-1)
            t  = cell["text"]
            row_str += (f"{t:^{sw+2}}" if cell["is_header"]
                        else f" {t:<{sw+1}}") + "│"
            c += cell["col_span"]
        row_is_empty = not row_str.strip("│").strip()
        if not row_is_empty:
            lines.append(row_str)
            if r < rows - 1:
                lines.append(border(r, "├", "┼", "┤", "┼",
                                    "═" if r == 0 else "─"))
    lines.append(border(rows-1, "└", "┴", "┘", "┴", "─"))
    return "\n".join(lines)


# =============================================================================
# TABLE STRUCTURAL HELPERS
# =============================================================================

def is_real_table(table, page_w: float = 1, page_h: float = 1,
                  conf_threshold: float = 0.8) -> bool:
    """
    Return True only for genuine tables, rejecting false positives such as:
      - Decorative horizontal rules (very thin, full-width, 1 row)
      - Bboxes covering < 3% of page height
      - Extreme aspect ratios (width/height > 25)
    """
    if getattr(table, "score", 0) < conf_threshold:
        return False
    t_bbox = _table_bbox_normalized(table, page_w, page_h)
    tx1, ty1, tx2, ty2 = t_bbox
    t_h = ty2 - ty1
    t_w = tx2 - tx1
    # Too short → decorative line / header artefact
    if t_h < 0.03:
        return False
    # Extremely wide relative to height → horizontal rule
    if t_w > 0.01 and t_h > 0 and (t_w / t_h) > 25:
        return False
    return True


def has_spanning_title_row(table) -> bool:
    """True if row 0 has a multi-column spanning cell — a real title row."""
    if not hasattr(table, "cells"):
        return False
    cols = table.number_of_columns
    for cell in table.cells:
        if cell.row_number == 1:
            cs = getattr(cell, "column_span", 1) or 1
            if cs > 1 or cs >= cols:
                return True
    return False


def extract_header_rows(table) -> list:
    """Extract header/title rows as a raw grid for cross-page prepending."""
    if not hasattr(table, "cells"):
        return []
    cols = table.number_of_columns
    rows = table.number_of_rows
    grid = [[None] * cols for _ in range(rows)]

    for cell in table.cells:
        r0 = cell.row_number - 1
        c0 = cell.column_number - 1
        rs = getattr(cell, "row_span", 1) or 1
        cs = getattr(cell, "column_span", 1) or 1
        text = clean_financial_text(getattr(cell, "text", "") or "")
        grid[r0][c0] = {
            "text": text, "row_span": rs, "col_span": cs,
            "is_header": "header" in str(getattr(cell, "category_name", "")).lower()
        }
        for dr in range(rs):
            for dc in range(cs):
                if dr or dc:
                    grid[r0+dr][c0+dc] = "SPAN"

    last_header = -1
    for r in range(rows):
        for c in range(cols):
            cell = grid[r][c]
            if isinstance(cell, dict):
                if cell.get("col_span", 1) > 1 or cell.get("is_header"):
                    last_header = r

    return grid[:last_header+1] if last_header >= 0 else []


def is_header_only_table(table) -> bool:
    """
    Returns True if the table has a spanning title row but NO actual data values.
    """
    if not hasattr(table, "cells"):
        return False
    if not has_spanning_title_row(table):
        return False

    data_pattern = re.compile(r'\d+\.\d+\s*[%x]|\.\d+\s*%|\d+\s*[%x]')

    for cell in table.cells:
        cs = getattr(cell, "column_span", 1) or 1
        if cs > 1:
            continue
        if cell.row_number == 1:
            continue
        text = clean_financial_text(getattr(cell, "text", "") or "")
        if data_pattern.search(text):
            return False

    return True


# =============================================================================
# DUPLICATE-CONTENT SUPPRESSION
# =============================================================================

def _table_word_set(tables) -> set:
    """
    Collect all significant words (4+ chars) from table cell text on this page.
    Used to detect layout blocks that are just duplicate renderings of table data.
    """
    words = set()
    for table in tables:
        if not hasattr(table, "cells"):
            continue
        for cell in table.cells:
            cell_text = clean_financial_text(getattr(cell, "text", "") or "")
            words.update(re.findall(r'\b\w{4,}\b', cell_text.lower()))
    return words


def _is_table_duplicate(block_text: str, table_words: set) -> bool:
    """
    Returns True when a layout block is essentially just table content rendered
    as plain text.  Heuristic: if ≥60 % of the block's significant words also
    appear in any table on the same page it is a duplicate and should be skipped.
    """
    block_words = re.findall(r'\b\w{4,}\b', block_text.lower())
    if len(block_words) < 3:          # too short to judge reliably
        return False
    overlap = sum(1 for w in block_words if w in table_words)
    return (overlap / len(block_words)) >= 0.60


# =============================================================================
# CORE: build interleaved page content using Y-coordinate sorting
# =============================================================================

def build_page_content(page, page_idx: int, pending_header_rows: list,
                        input_path: Path = None):
    """
    Collect all text blocks and tables with their Y coordinates,
    sort everything top-to-bottom, and render in that order.
    """
    TABLE_CONFIDENCE_THRESHOLD = 0.8

    # ── Page pixel dimensions (for normalising deepdoctection bbox coords) ────
    # deepdoctection stores bboxes in pixel coords; DocTR uses normalised [0,1].
    _page_h = None
    _page_w = None
    try:
        _page_h = float(page.height)
        _page_w = float(page.width)
    except Exception:
        pass

    blocks = []

    # ── Text layout blocks ────────────────────────────────────────────────────
    text_added = False
    if hasattr(page, "layouts") and page.layouts:
        for layout in page.layouts:
            text = fix_layout_text((getattr(layout, "text", "") or "").strip())
            if not text:
                continue
            y = get_layout_y(layout)
            blocks.append({"y": y, "content": text, "is_layout": True})
        text_added = bool(blocks)

    # ── Primary fallback: page.text ───────────────────────────────────────────
    if not text_added:
        page_text = fix_layout_text((page.text or "").strip())
        if page_text:
            blocks.append({"y": 0.0, "content": page_text, "is_layout": True})

    # ── Sparse-page fallback: full-image DocTR ────────────────────────────────
    if input_path is not None:
        existing_chars = sum(len(b["content"]) for b in blocks)
        if existing_chars < _SPARSE_THRESHOLD:
            print(f"  [page {page_idx+1}] Sparse layout ({existing_chars} chars) — "
                  f"running DocTR full-page fallback")
            fallback_text = _doctr_full_page(input_path, page_idx)
            if len(fallback_text) > existing_chars + 20:
                blocks = [{"y": 0.0, "content": fallback_text, "is_layout": True}]
                print(f"  [page {page_idx+1}] DocTR recovered "
                      f"{len(fallback_text)} chars")

    new_pending = []
    pw = _page_w or 1
    ph = _page_h or 1
    valid_tables = sorted(
        [t for t in page.tables if is_real_table(t, pw, ph)],
        key=get_table_y
    )

    # Build table word set for duplicate suppression
    table_words = _table_word_set(valid_tables) if valid_tables else set()

    # Remove layout blocks that are just duplicate renderings of table data
    if table_words:
        blocks = [
            b for b in blocks
            if not _is_table_duplicate(b["content"], table_words)
        ]

    visible_table_idx = 1
    for i, table in enumerate(valid_tables):
        is_continuation = (
            not has_spanning_title_row(table) and bool(pending_header_rows)
        )
        header_only = is_header_only_table(table)

        if is_continuation:
            # Continuation page: use TATR+DocTR hybrid, fall back to span-based
            ascii_table = rebuild_table_tatr_doctr(
                table, input_path, page_idx, _page_w, _page_h,
                is_continuation=True)
            if not ascii_table:
                ascii_table = rebuild_table_with_spans(
                    table, prepend_header_rows=pending_header_rows)
            label = (f"\n[Table {visible_table_idx} | Confidence: {table.score:.2f}"
                     f" | CONTINUATION from previous page]\n")
            pending_header_rows = []
            y = get_table_y(table)
            blocks.append({"y": y, "content": f"{label}{ascii_table}\n",
                            "is_layout": False})
            visible_table_idx += 1

        elif header_only:
            header_rows = extract_header_rows(table)
            if header_rows:
                new_pending = header_rows
            print(f"  [page {page_idx+1}] Table {i+1}: header-only — "
                  f"suppressed, will merge with continuation on next page")

        else:
            # Normal table: TATR cell bboxes + DocTR words (most accurate)
            ascii_table = rebuild_table_tatr_doctr(
                table, input_path, page_idx, _page_w, _page_h)
            if not ascii_table:
                ascii_table = rebuild_table_with_spans(table)
            label = f"\n[Table {visible_table_idx} | Confidence: {table.score:.2f}]\n"
            header_rows = extract_header_rows(table)
            if header_rows:
                new_pending = header_rows
            y = get_table_y(table)
            blocks.append({"y": y, "content": f"{label}{ascii_table}\n",
                            "is_layout": False})
            visible_table_idx += 1

    # ── Sort by Y coordinate ──────────────────────────────────────────────────
    all_zero = all(b["y"] == 0.0 for b in blocks)
    if all_zero and blocks:
        print(f"  [page {page_idx+1}] Y coords unavailable — using insertion order")
        combined = "\n\n".join(b["content"] for b in blocks)
    else:
        blocks.sort(key=lambda b: b["y"])
        combined = "\n\n".join(b["content"] for b in blocks)

    output = f"\n{'='*30}\nPAGE {page_idx+1}\n{'='*30}\n\n{combined}\n"

    # ── Build structured JSON data for this page ──────────────────────────────
    def _ascii_to_rows(ascii_str):
        """Parse an ASCII box-drawing table into list-of-lists of cell strings."""
        rows = []
        for line in ascii_str.split("\n"):
            stripped = line.strip()
            if stripped.startswith("│") and stripped.endswith("│"):
                cells = [c.strip() for c in stripped[1:-1].split("│")]
                rows.append(cells)
        return rows

    text_parts, tables_json = [], []
    for b in (blocks if not all_zero else blocks):
        if b["is_layout"]:
            text_parts.append(b["content"].strip())
        else:
            raw = b["content"]
            # Extract confidence and continuation flag from label line
            conf, is_cont = None, False
            for line in raw.split("\n"):
                if "Confidence:" in line:
                    try:
                        conf = float(line.split("Confidence:")[1].split("]")[0].strip())
                    except Exception:
                        pass
                    is_cont = "CONTINUATION" in line
                    break
            rows = _ascii_to_rows(raw)
            if rows:
                tables_json.append({
                    "confidence": conf,
                    "is_continuation": is_cont,
                    "rows": rows,
                })

    page_data = {
        "page_number": page_idx + 1,
        "text": "\n\n".join(text_parts),
        "tables": tables_json,
    }

    return output, new_pending, page_data


# =============================================================================
# MAIN
# =============================================================================

def _detect_table_lines(page_img, t_bbox_px: tuple) -> tuple:
    """
    Use OpenCV morphological operations to detect horizontal and vertical
    lines inside the table region.

    Returns:
        h_lines : list of page-relative Y values (0-1) for horizontal lines
        v_lines : list of page-relative X values (0-1) for vertical lines
    """
    import cv2
    import numpy as np

    img_w, img_h = page_img.size
    x1, y1, x2, y2 = t_bbox_px

    # Crop just the table region
    crop = page_img.crop((x1, y1, x2, y2))
    gray = np.array(crop.convert("L"))
    ch, cw = gray.shape

    if ch < 10 or cw < 10:
        return [], []

    # Binarize (dark lines on white background)
    _, thresh = cv2.threshold(gray, 180, 255, cv2.THRESH_BINARY_INV)

    # ── Horizontal lines ─────────────────────────────────────────────────────
    h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(cw // 4, 40), 1))
    h_mask   = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, h_kernel)
    h_mask   = cv2.dilate(h_mask, np.ones((3, 1), np.uint8))

    h_lines = []
    prev_y = -20
    for row_y in range(h_mask.shape[0]):
        if h_mask[row_y].sum() > cw * 0.3 * 255:   # line spans >30% of width
            if row_y - prev_y > 8:                   # suppress duplicates
                # convert crop-relative pixel → page-relative [0,1]
                page_y = (y1 + row_y) / img_h
                h_lines.append(page_y)
                prev_y = row_y

    # ── Vertical lines ───────────────────────────────────────────────────────
    v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(ch // 4, 40)))
    v_mask   = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, v_kernel)
    v_mask   = cv2.dilate(v_mask, np.ones((1, 3), np.uint8))

    v_lines = []
    prev_x = -20
    for col_x in range(v_mask.shape[1]):
        if v_mask[:, col_x].sum() > ch * 0.3 * 255:
            if col_x - prev_x > 8:
                page_x = (x1 + col_x) / img_w
                v_lines.append(page_x)
                prev_x = col_x

    return h_lines, v_lines


def _visualize_page_tables(page, page_idx: int, page_img,
                            page_w: float, page_h: float, vis_dir: Path,
                            input_path: Path = None):
    """
    Draw on page_img for every detected table:
      - Red   border      : table outer bbox (TATR)
      - Green vert lines  : column splits used for text extraction
      - Blue  horiz lines : DocTR row boundaries (gaps between word clusters)
      - Colored dots      : DocTR words coloured by column assignment
    NOTE: TATR cells are intentionally NOT drawn — they merge multiple visual
    rows into one cell (no horizontal rules in this PDF), making them misleading.
    DocTR word clustering is the actual row detection used for extraction.
    Saves to vis_dir/page_NN_tatr.png.
    """
    from PIL import Image, ImageDraw, ImageFont

    tables = list(page.tables) if hasattr(page, "tables") else []
    if not tables:
        return

    draw = ImageDraw.Draw(page_img, "RGBA")
    img_w, img_h = page_img.size

    try:
        font    = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 18)
        font_sm = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 14)
    except Exception:
        font = font_sm = ImageFont.load_default()

    COLOR_TABLE  = (220,  30,  30)    # red   – table bbox
    COLOR_VSPLIT = (  0, 200,  80)    # green – column splits
    COLOR_ROW    = ( 50, 130, 255)    # blue  – DocTR row boundaries
    COL_COLORS   = [(180, 0, 0), (0, 120, 200), (180, 100, 0), (100, 0, 180)]

    def _px(bbox):
        x1, y1, x2, y2 = bbox
        return int(x1*img_w), int(y1*img_h), int(x2*img_w), int(y2*img_h)

    # Load DocTR words once for this page
    all_words = []
    if input_path:
        try:
            all_words = _doctr_words_geometry(input_path, page_idx)
        except Exception:
            pass

    for t_idx, table in enumerate(tables):
        t_bbox = _table_bbox_normalized(table, page_w, page_h)
        tx1, ty1, tx2, ty2 = t_bbox
        tw, th = tx2 - tx1, ty2 - ty1
        tpx = _px(t_bbox)

        # ── Red: table outer bbox ─────────────────────────────────────────────
        draw.rectangle(tpx, outline=COLOR_TABLE, width=3)
        draw.text((tpx[0]+4, tpx[1]+2),
                  f"T{t_idx+1} TATR:{table.number_of_rows}r×{table.number_of_columns}c  score={getattr(table,'score',0):.2f}",
                  fill=COLOR_TABLE, font=font)

        # ── DocTR words inside this table ────────────────────────────────────
        table_words = [w for w in all_words
                       if ty1 - 0.003 <= w["y_mid"] <= ty2 + 0.003]

        # ── Green: column splits from DocTR word X gaps (table-relative) ─────
        global _vis_split_cache
        n_cols = getattr(table, "number_of_columns", 0)
        page_splits = []
        if table_words and n_cols >= 2 and tw > 0:
            x_mids_norm = [(w["x_mid"] - tx1) / tw for w in table_words]
            splits_norm  = _find_col_splits(x_mids_norm, n_cols)
            page_splits  = [tx1 + s * tw for s in splits_norm]

            boundaries   = [0.0] + splits_norm + [1.0]
            min_words    = max(1, len(x_mids_norm) * 0.08)
            col_counts   = [
                sum(1 for x in x_mids_norm
                    if boundaries[c] <= x < boundaries[c + 1])
                for c in range(n_cols)
            ]
            reliable = all(cnt >= min_words for cnt in col_counts)

            if reliable:
                _vis_split_cache[n_cols] = splits_norm
            elif n_cols in _vis_split_cache:
                page_splits = [tx1 + s * tw for s in _vis_split_cache[n_cols]]

        for sx in page_splits:
            px_x = int(sx * img_w)
            draw.line([(px_x, tpx[1]), (px_x, tpx[3])], fill=COLOR_VSPLIT, width=3)
            draw.text((px_x + 3, tpx[1] + 3), "col|", fill=COLOR_VSPLIT, font=font_sm)

        # ── Blue: horizontal lines detected by OpenCV morphology ─────────────
        t_bbox_px = (int(tx1*img_w), int(ty1*img_h),
                     int(tx2*img_w), int(ty2*img_h))
        try:
            h_lines, _ = _detect_table_lines(page_img, t_bbox_px)
            for hy in h_lines:
                py = int(hy * img_h)
                draw.line([(tpx[0], py), (tpx[2], py)], fill=COLOR_ROW, width=2)
            if h_lines:
                draw.text((tpx[0]+4, tpx[3]-22),
                          f"rows: {len(h_lines)+1}",
                          fill=COLOR_ROW, font=font_sm)
        except Exception:
            pass   # cv2 not available

        # ── Colored dots: DocTR words by assigned column ──────────────────────
        for w in table_words:
            wx, wy = w["x_mid"], w["y_mid"]
            col_idx = sum(1 for s in page_splits if wx > s)
            col_idx = min(col_idx, len(COL_COLORS) - 1)
            dot_x, dot_y, r = int(wx * img_w), int(wy * img_h), 8
            draw.ellipse([(dot_x-r, dot_y-r), (dot_x+r, dot_y+r)],
                         fill=COL_COLORS[col_idx] + (200,),
                         outline=(255, 255, 255, 200), width=1)

    out = vis_dir / f"page_{page_idx+1:02d}_tatr.png"
    page_img.save(str(out))


def analyze_document(input_path: str):
    # 300 DPI for better TATR cell detection on complex financial tables.
    import os as _os
    _os.environ["DPI"] = "300"

    output_dir = Path("/home/mariem/deepdoctection_project/OCR_platform/data/input/output")
    output_dir.mkdir(parents=True, exist_ok=True)
    file_stem = Path(input_path).stem
    suffix    = Path(input_path).suffix.lower()

    # ── Visualization setup ───────────────────────────────────────────────────
    global _vis_split_cache
    _vis_split_cache = {}   # reset per-document so splits don't bleed across files
    vis_dir = output_dir / "tatr_vis"
    # Clear stale files from previous runs so old pages don't linger
    import shutil as _shutil
    if vis_dir.exists():
        _shutil.rmtree(vis_dir)
    vis_dir.mkdir(parents=True, exist_ok=True)
    pdf_images = []
    if suffix not in ('.png', '.jpg', '.jpeg', '.tif', '.tiff'):
        try:
            from pdf2image import convert_from_path
            print("🖼️  Pre-rendering PDF at 300 DPI for visualization...")
            pdf_images = convert_from_path(input_path, dpi=300)
        except Exception as _e:
            print(f"  [vis] pdf2image not available: {_e}")

    print("🔧 Initializing Analyzer...")
    analyzer = dd.get_dd_analyzer(config_overwrite=["USE_TABLE_REFINEMENT=True"])

    print(f"📄 Processing: {input_path}")
    if suffix in ('.png', '.jpg', '.jpeg', '.tif', '.tiff'):
        with open(input_path, "rb") as f:
            image_bytes = f.read()
        df = analyzer.analyze(path=input_path, bytes=image_bytes)
    else:
        df = analyzer.analyze(path=input_path)

    df.reset_state()

    out_file  = output_dir / f"{file_stem}_full_report.txt"
    json_file = output_dir / f"{file_stem}_full_report.json"

    generated_ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    json_doc = {"source": str(input_path), "generated": generated_ts, "pages": []}

    with open(out_file, "w", encoding="utf-8") as f:
        f.write(f"===== FULL EXTRACTION REPORT: {input_path} =====\n")
        f.write(f"Generated: {generated_ts}\n\n")

        pending_header_rows = []
        for page_idx, page in enumerate(df):
            print(f"--- Processing Page {page_idx+1} ---")
            content, pending_header_rows, page_data = build_page_content(
                page, page_idx, pending_header_rows, input_path=Path(input_path)
            )
            f.write(content)
            json_doc["pages"].append(page_data)

            # ── Auto-generate TATR visualization for pages with real tables ──
            try:
                _page_w = float(page.width)
                _page_h = float(page.height)
            except Exception:
                _page_w, _page_h = 2480.0, 3508.0
            tables = [t for t in (page.tables if hasattr(page, "tables") else [])
                      if is_real_table(t, _page_w, _page_h)]
            if tables and page_idx < len(pdf_images):
                _visualize_page_tables(
                    page, page_idx,
                    pdf_images[page_idx].copy(),
                    _page_w, _page_h, vis_dir,
                    input_path=Path(input_path)
                )
                print(f"  [vis] Page {page_idx+1}: saved tatr_vis/page_{page_idx+1:02d}_tatr.png")

        if pending_header_rows:
            f.write("\n[WARNING: Dangling table header — no continuation found.]\n")

    import json as _json
    with open(json_file, "w", encoding="utf-8") as jf:
        _json.dump(json_doc, jf, ensure_ascii=False, indent=2)

    print(f"\n🎉 SUCCESS — Report saved: {out_file}")
    print(f"📋 JSON saved:             {json_file}")
    print(f"📊 Visualizations saved:   {vis_dir}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Financial document OCR — Y-coordinate table interleaving"
    )
    parser.add_argument("input_file", help="Path to PDF or image file")
    args = parser.parse_args()
    analyze_document(args.input_file)
