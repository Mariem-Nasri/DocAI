"""
pdf_pipeline.py — Full PDF extraction using YOLO + TATR + DocTr
----------------------------------------------------------------
Drop-in replacement for Analyse_doct_BEST.py.

USAGE:
    python pdf_pipeline.py <input.pdf>
    python pdf_pipeline.py <input.pdf> --dpi 200 --pages 1-5

OUTPUT:
    OCR_platform/data/input/output/<stem>_full_report.txt

Performance optimisations:
  - Models loaded once and reused across all pages
  - pdf2image converted at 200 DPI (good quality/speed balance)
  - Parallel DocTr OCR: full-page text and table cells share one model call
  - Only pages with detected tables trigger TATR (skips empty pages)
"""

import argparse
import os
import sys
import re
import warnings
import logging
import time
from pathlib import Path
from datetime import datetime

import numpy as np
import torch
from PIL import Image
from tabulate import tabulate

warnings.filterwarnings("ignore")
logging.getLogger("transformers").setLevel(logging.ERROR)
logging.getLogger("doctr").setLevel(logging.ERROR)
os.environ["TF_CPP_MIN_LOG_LEVEL"] = "3"

# ── Output directory (same as Analyse_doct_BEST.py) ──────────────────────────
_HERE       = Path(__file__).parent
_OUTPUT_DIR = _HERE.parent / "data" / "input" / "output"
_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# ── Thresholds (mirrors universal_table_pipeline.py) ─────────────────────────
TATR_THRESHOLD   = 0.05   # low → detect all row/col lines, even faint ones
YOLO_CONF        = 0.10   # low → catch tables with weak visual borders
YOLO_MERGE_GAP   = 30
ROW_MERGE_THRESH = 10
COL_MERGE_THRESH = 15
TABLE_PAD        = 30     # slightly larger crop to avoid cutting edge rows
DPI_DEFAULT      = 250

_FOOTNOTE_RE = re.compile(r'^[\*†‡§\-–—]|^\d+[\.\)]')

# ── Lazy model singletons ─────────────────────────────────────────────────────
_layout_model   = None
_tatr_processor = None
_tatr_model     = None
_ocr_model      = None
_TATR_LABELS    = None


def load_models():
    global _layout_model, _tatr_processor, _tatr_model, _ocr_model, _TATR_LABELS
    if _layout_model is not None:
        return
    print("Loading models (first run — cached after)...")

    from ultralytics import YOLO
    from huggingface_hub import hf_hub_download
    from transformers import AutoImageProcessor, TableTransformerForObjectDetection
    from doctr.models import ocr_predictor

    _layout_model = YOLO(hf_hub_download(
        repo_id="Armaggheddon/yolo11-document-layout",
        filename="yolo11n_doc_layout.pt",
    ))
    _tatr_processor = AutoImageProcessor.from_pretrained(
        "microsoft/table-transformer-structure-recognition"
    )
    _tatr_model = TableTransformerForObjectDetection.from_pretrained(
        "microsoft/table-transformer-structure-recognition"
    )
    _tatr_model.eval()
    _TATR_LABELS = _tatr_model.config.id2label

    _ocr_model = ocr_predictor(
        det_arch="db_resnet50", reco_arch="crnn_vgg16_bn", pretrained=True
    )
    print("  Models ready.\n")


# ── Geometry helpers (identical to universal_table_pipeline.py) ───────────────

def _merge_points(points, thresh):
    if not points:
        return []
    pts = sorted(set(points))
    merged = [pts[0]]
    for p in pts[1:]:
        if p - merged[-1] < thresh:
            merged[-1] = (merged[-1] + p) // 2
        else:
            merged.append(p)
    return merged


def _box_to_cell(box, rows, cols):
    cx = (box[0] + box[2]) / 2
    cy = (box[1] + box[3]) / 2
    tw, th = cols[-1], rows[-1]
    r = next((i for i in range(len(rows) - 1) if rows[i] <= cy <= rows[i + 1]), -1)
    c = next((j for j in range(len(cols) - 1) if cols[j] <= cx <= cols[j + 1]), -1)
    if r == -1:
        r = 0 if cy < rows[0] else len(rows) - 2
    if c == -1:
        c = 0 if cx < cols[0] else len(cols) - 2
    return r, c


# ── Table structure via TATR ──────────────────────────────────────────────────

def _detect_rows_by_whitespace(table_img, th):
    """
    Fallback row detector: project pixel intensities onto the Y-axis,
    find wide light gaps between text bands, and return boundary y-values.
    Used when TATR returns no internal row boundaries.
    """
    arr       = np.array(table_img.convert("L"))
    row_proj  = arr.mean(axis=1)   # mean brightness per row
    threshold = 220                # "white enough" to count as gap (220 catches light grey backgrounds)

    boundaries = [0]
    in_gap     = False
    gap_start  = 0
    for y, brightness in enumerate(row_proj):
        if brightness >= threshold and not in_gap:
            in_gap    = True
            gap_start = y
        elif brightness < threshold and in_gap:
            in_gap = False
            mid    = (gap_start + y) // 2
            if mid - boundaries[-1] > 2:   # catch narrow gaps between dense rows
                boundaries.append(mid)
    boundaries.append(th)
    return boundaries if len(boundaries) > 2 else []


def _get_table_structure(table_img):
    """Return (row_boundaries, col_boundaries, spanning_cells) pixel lists.
    Mirrors universal_table_pipeline.get_table_structure exactly."""
    tw, th = table_img.size
    inputs  = _tatr_processor(images=table_img, return_tensors="pt")
    with torch.no_grad():
        outputs = _tatr_model(**inputs)
    results = _tatr_processor.post_process_object_detection(
        outputs, threshold=TATR_THRESHOLD,
        target_sizes=torch.tensor([[th, tw]])
    )[0]

    row_ys, col_xs, spanning_boxes = [], [], []
    for box, label in zip(results["boxes"], results["labels"]):
        b    = [int(v) for v in box.tolist()]
        name = _TATR_LABELS[label.item()]
        if name == "table row":
            row_ys.extend([b[1], b[3]])
        elif name == "table column":
            col_xs.extend([b[0], b[2]])
        elif name == "table spanning cell":
            spanning_boxes.append(b)

    # Always include full image extent so every pixel belongs to a cell
    rows = _merge_points([0, th] + row_ys, ROW_MERGE_THRESH)
    cols = _merge_points([0, tw] + col_xs, COL_MERGE_THRESH)

    # Fallback: if TATR found no internal row boundaries, detect via whitespace gaps
    if len(rows) < 3:
        rows = _detect_rows_by_whitespace(table_img, th) or rows

    if len(cols) < 2:
        cols = [0, tw]

    spanning_cells = []
    for b in spanning_boxes:
        r, c = _box_to_cell(b, rows, cols)
        r2   = next((i for i in range(len(rows) - 1) if rows[i] <= b[3] <= rows[i + 1]), r)
        c2   = next((j for j in range(len(cols) - 1) if cols[j] <= b[2] <= cols[j + 1]), c)
        if r != -1 and c != -1:
            spanning_cells.append((r, r2, c, c2))

    return rows, cols, spanning_cells


# ── Drop footnote rows (identical to universal_table_pipeline.py) ─────────────

def _drop_footnote_rows(df):
    import pandas as pd
    while len(df) > 0:
        last = df.iloc[-1]
        vals = [str(v).strip() for v in last if str(v).strip()]
        if not vals:
            df = df.iloc[:-1]
            continue
        first_val = vals[0]
        is_footnote = (
            _FOOTNOTE_RE.match(first_val)
            or (len(vals) <= 2 and max(len(v) for v in vals) > 60)
            or max(len(v) for v in vals) > 100
        )
        if is_footnote:
            df = df.iloc[:-1]
        else:
            break
    return df.reset_index(drop=True)


# ── Process one table crop → DataFrame ───────────────────────────────────────

def _process_table(table_img):
    import pandas as pd
    rows, cols, spanning_cells = _get_table_structure(table_img)
    tw, th = table_img.size
    n_rows  = len(rows) - 1
    n_cols  = len(cols) - 1

    if n_rows <= 0 or n_cols <= 0:
        return pd.DataFrame()

    data    = [[""] * n_cols for _ in range(n_rows)]
    ocr_res = _ocr_model([np.array(table_img.convert("RGB"))])

    for page in ocr_res.pages:
        for block in page.blocks:
            for line in block.lines:
                for word in line.words:
                    wx = ((word.geometry[0][0] + word.geometry[1][0]) / 2) * tw
                    wy = ((word.geometry[0][1] + word.geometry[1][1]) / 2) * th
                    c_idx = next((j for j in range(n_cols) if cols[j] <= wx <= cols[j + 1]), -1)
                    r_idx = next((i for i in range(n_rows) if rows[i] <= wy <= rows[i + 1]), -1)
                    if c_idx == -1:
                        c_idx = 0 if wx < cols[0] else n_cols - 1
                    if r_idx == -1:
                        r_idx = 0 if wy < rows[0] else n_rows - 1
                    data[r_idx][c_idx] += word.value + " "

    df = pd.DataFrame(data).map(lambda x: x.strip() if isinstance(x, str) else x)
    df = _drop_footnote_rows(df)
    df = df.loc[:, df.apply(lambda col: col.str.strip().ne("").any())]
    df = df[df.apply(lambda row: row.str.strip().ne("").any(), axis=1)]
    df = df.reset_index(drop=True)
    df.columns = range(df.shape[1])

    if df.empty:
        return df

    # Merge continuation / spanning rows
    if spanning_cells:
        row_groups = {}
        for (rs, re2, cs, ce) in spanning_cells:
            for r in range(rs, re2 + 1):
                if r < len(df):
                    row_groups[r] = rs
        merged_rows, visited = [], set()
        for i in range(len(df)):
            if i in visited:
                continue
            leader  = row_groups.get(i, i)
            members = [j for j in range(len(df)) if row_groups.get(j, j) == i and j != i]
            row = list(df.iloc[i])
            for m in members:
                visited.add(m)
                if m < len(df):
                    for c in range(len(row)):
                        extra = str(df.iloc[m, c]).strip()
                        if extra:
                            row[c] = (str(row[c]).strip() + " " + extra).strip()
            merged_rows.append(row)
    else:
        anchor      = int(df.apply(lambda col: col.str.strip().ne("").sum()).idxmax())
        merged_rows = []
        for i in range(len(df)):
            row        = list(df.iloc[i])
            anchor_val = str(row[anchor]).strip()
            is_continuation = i > 0 and anchor_val == ""
            if not is_continuation and i > 0:
                ne_cols  = [c for c in range(len(row)) if str(row[c]).strip()]
                prev_ne  = [c for c in range(len(merged_rows[-1])) if str(merged_rows[-1][c]).strip()]
                # A row is a continuation if it fills a strict subset of the previous
                # row's columns AND leaves the majority of columns empty.
                # Use <= so a 1-filled vs 2-filled case (1 <= 2/2 = 1) is caught.
                if (ne_cols and set(ne_cols).issubset(set(prev_ne))
                        and len(ne_cols) <= len(prev_ne) / 2):
                    is_continuation = True
            if is_continuation:
                for c in range(len(row)):
                    extra = str(row[c]).strip()
                    if extra:
                        prev = str(merged_rows[-1][c]).strip()
                        merged_rows[-1][c] = (prev + " " + extra).strip()
            else:
                merged_rows.append(row)

    df = pd.DataFrame(merged_rows)
    df.columns = range(df.shape[1])
    return df.map(lambda v: " ".join(v.split()) if isinstance(v, str) else v)


# ── Format DataFrame as │-separated ASCII table (for agent index builder) ────

def _df_to_ascii(df) -> str:
    """Produce │-separated table rows that the index builder can parse."""
    lines = []
    for _, row in df.iterrows():
        cells = [str(v).strip() if str(v).strip() else " " for v in row]
        lines.append("│ " + " │ ".join(cells) + " │")
    return "\n".join(lines)


# ── Extract plain text from a full page image via DocTr ──────────────────────

def _page_text(page_img, table_boxes) -> str:
    """
    Run DocTr on the full page and return text, skipping words that fall
    inside a detected table bounding box (those are captured by _process_table).
    """
    import pandas as pd
    w, h    = page_img.size
    arr     = np.array(page_img.convert("RGB"))
    ocr_res = _ocr_model([arr])

    lines_out = []
    for page in ocr_res.pages:
        for block in page.blocks:
            for line in block.lines:
                line_words = []
                for word in line.words:
                    # word geometry is normalised [0,1]
                    wx = ((word.geometry[0][0] + word.geometry[1][0]) / 2) * w
                    wy = ((word.geometry[0][1] + word.geometry[1][1]) / 2) * h
                    # skip words inside table regions
                    in_table = any(
                        x1 <= wx <= x2 and y1 <= wy <= y2
                        for (x1, y1, x2, y2) in table_boxes
                    )
                    if not in_table:
                        line_words.append(word.value)
                if line_words:
                    lines_out.append(" ".join(line_words))

    return "\n".join(lines_out)


# ── Process one page ──────────────────────────────────────────────────────────

def _process_page(page_img):
    """
    Returns (plain_text, tables_block) where tables_block is formatted
    ASCII ready to be inserted in the report.
    """
    import pandas as pd
    w, h = page_img.size

    # ── Detect tables via YOLO ────────────────────────────────────────────────
    results      = _layout_model.predict(page_img, conf=YOLO_CONF, verbose=False)[0]
    table_detections = [
        (box.tolist(), float(conf))
        for box, cls, conf in zip(results.boxes.xyxy, results.boxes.cls, results.boxes.conf)
        if _layout_model.names[int(cls)].lower() == "table"
    ]
    table_boxes_raw = [b for b, _ in table_detections]
    table_confs_raw = [c for _, c in table_detections]

    # Merge overlapping / close boxes (keep max confidence per merged group)
    pairs = sorted(zip(table_boxes_raw, table_confs_raw), key=lambda x: x[0][1])
    merged = []        # [box, conf]
    for box, conf in pairs:
        if merged and box[1] - merged[-1][0][3] < YOLO_MERGE_GAP:
            prev_box, prev_conf = merged[-1]
            merged[-1] = [
                [min(prev_box[0], box[0]), min(prev_box[1], box[1]),
                 max(prev_box[2], box[2]), max(prev_box[3], box[3])],
                max(prev_conf, conf),
            ]
        else:
            merged.append([box, conf])

    # Padded boxes for crop (used for TATR) vs exact boxes (used for text exclusion)
    table_boxes_exact = [(x1, y1, x2, y2) for (x1, y1, x2, y2), _ in merged]
    table_confs       = [c for _, c in merged]

    # ── Plain text (DocTr, excluding table areas) ─────────────────────────────
    plain = _page_text(page_img, table_boxes_exact)

    # ── Table blocks ─────────────────────────────────────────────────────────
    tables_block = ""
    for idx, ((x1, y1, x2, y2), conf) in enumerate(zip(table_boxes_exact, table_confs), 1):
        crop = page_img.crop((
            max(0, x1 - TABLE_PAD), max(0, y1 - TABLE_PAD),
            min(w,  x2 + TABLE_PAD), min(h,  y2 + TABLE_PAD),
        ))
        df = _process_table(crop)
        if df.empty:
            continue
        tables_block += f"\n[Table {idx} | Confidence: {conf:.2f}]\n\n"
        tables_block += _df_to_ascii(df) + "\n"

    return plain, tables_block


# ── Full pipeline ─────────────────────────────────────────────────────────────

def run_pdf(pdf_path: str, dpi: int = DPI_DEFAULT, page_range=None):
    """
    Process a PDF and write the _full_report.txt.

    Args:
        pdf_path:   absolute or relative path to the PDF
        dpi:        rasterisation resolution (200 is fast; 300 is sharper)
        page_range: tuple (start, end) 1-based inclusive, or None for all pages
    """
    from pdf2image import convert_from_path
    import pandas as pd

    pdf_path = str(Path(pdf_path).resolve())
    stem     = Path(pdf_path).stem
    out_path = _OUTPUT_DIR / f"{stem}_full_report.txt"

    print(f"Processing: {pdf_path}")
    t_start = time.time()

    load_models()

    # ── Convert PDF to images ─────────────────────────────────────────────────
    print("  Converting PDF to images...")
    first_page = page_range[0] if page_range else None
    last_page  = page_range[1] if page_range else None
    pages = convert_from_path(pdf_path, dpi=dpi,
                              first_page=first_page, last_page=last_page)
    print(f"  {len(pages)} page(s) loaded in {time.time()-t_start:.1f}s")

    # ── Build report ──────────────────────────────────────────────────────────
    report_lines = [
        f"===== FULL EXTRACTION REPORT: {pdf_path} =====",
        f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "",
    ]

    page_offset = (page_range[0] - 1) if page_range else 0

    for i, page_img in enumerate(pages):
        page_num = i + 1 + page_offset
        print(f"  Page {page_num}/{len(pages) + page_offset}...", end=" ", flush=True)
        t_page = time.time()

        sep = "=" * 30
        report_lines.append(f"\n{sep}\nPAGE {page_num}\n{sep}\n")

        plain, tables_block = _process_page(page_img)

        if plain.strip():
            report_lines.append(plain)
        if tables_block.strip():
            report_lines.append(tables_block)

        print(f"{time.time()-t_page:.1f}s")

    # ── Write output ──────────────────────────────────────────────────────────
    output = "\n".join(report_lines)
    out_path.write_text(output, encoding="utf-8")

    total = time.time() - t_start
    print(f"\nDone in {total:.1f}s  →  {out_path}")
    return str(out_path)


# ── CLI ───────────────────────────────────────────────────────────────────────

def _parse_args():
    p = argparse.ArgumentParser(
        description="PDF extraction using YOLO + TATR + DocTr"
    )
    p.add_argument("pdf", help="Path to the input PDF")
    p.add_argument("--dpi", type=int, default=DPI_DEFAULT,
                   help=f"Rasterisation DPI (default: {DPI_DEFAULT})")
    p.add_argument("--pages", default=None,
                   help="Page range, e.g. '1-5' (default: all pages)")
    return p.parse_args()


if __name__ == "__main__":
    args = _parse_args()

    page_range = None
    if args.pages:
        parts = args.pages.split("-")
        if len(parts) == 2:
            page_range = (int(parts[0]), int(parts[1]))
        else:
            page_range = (int(parts[0]), int(parts[0]))

    run_pdf(args.pdf, dpi=args.dpi, page_range=page_range)
