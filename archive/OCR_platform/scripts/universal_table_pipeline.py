"""
Universal Table Extraction Pipeline
------------------------------------
INSTALLATION (run once):
    # 1. Create and activate a virtual environment (recommended)
    python -m venv .venv
    source .venv/bin/activate          # Linux/macOS/WSL
    .venv\\Scripts\\activate            # Windows PowerShell

    # 2. Install PyTorch first (CPU build — swap index URL for CUDA if needed)
    pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu

    # 3. Install all other dependencies
    pip install -r OCR_platform/requirements.txt

    # 4. (WSL / headless only) install poppler for pdf2image
    sudo apt-get install -y poppler-utils

USAGE:
    python universal_table_pipeline.py <image_path> [--debug] [--output csv|json|excel|txt]

Examples:
    python universal_table_pipeline.py test.png
    python universal_table_pipeline.py test.png --debug
    python universal_table_pipeline.py test.png --output csv
"""

import argparse
import re
import sys
import os
import warnings
import logging

import torch
import numpy as np
import pandas as pd
from PIL import Image
import matplotlib
import matplotlib.pyplot as plt
from ultralytics import YOLO
from doctr.models import ocr_predictor
from transformers import AutoImageProcessor, TableTransformerForObjectDetection
from tabulate import tabulate
from huggingface_hub import hf_hub_download

warnings.filterwarnings("ignore", category=UserWarning)
logging.getLogger("transformers").setLevel(logging.ERROR)
os.environ["TF_CPP_MIN_LOG_LEVEL"] = "3"

# ----------------------------
# CONFIG — tune these if needed
# ----------------------------
TATR_THRESHOLD   = 0.3
YOLO_CONF        = 0.3
YOLO_MERGE_GAP   = 30
ROW_MERGE_THRESH = 10
COL_MERGE_THRESH = 15
TABLE_PAD        = 25

# Regex that matches the start of a footnote / caption line
_FOOTNOTE_RE = re.compile(r'^[\*†‡§\-–—]|^\d+[\.\)]')

# ----------------------------
# 1. Model initialisation (lazy, done once)
# ----------------------------
_layout_model   = None
_tatr_processor = None
_tatr_model     = None
_ocr_model      = None
_TATR_LABELS    = None


def load_models():
    global _layout_model, _tatr_processor, _tatr_model, _ocr_model, _TATR_LABELS
    if _layout_model is not None:
        return
    print("Loading models (first run only)...")
    _layout_model  = YOLO(hf_hub_download(
        repo_id="Armaggheddon/yolo11-document-layout",
        filename="yolo11n_doc_layout.pt",
    ))
    _tatr_processor = AutoImageProcessor.from_pretrained(
        "microsoft/table-transformer-structure-recognition"
    )
    _tatr_model = TableTransformerForObjectDetection.from_pretrained(
        "microsoft/table-transformer-structure-recognition"
    ).eval()
    _ocr_model  = ocr_predictor(det_arch="db_resnet50", reco_arch="crnn_vgg16_bn", pretrained=True)
    _TATR_LABELS = _tatr_model.config.id2label
    print("Models ready.\n")


# ----------------------------
# 2. Utilities
# ----------------------------

def merge_points(points, thresh=8):
    if not points:
        return []
    ps = sorted(set(points))
    merged = [ps[0]]
    for p in ps[1:]:
        if p - merged[-1] > thresh:
            merged.append(p)
    return merged


def box_to_cell(box, rows, cols):
    x1, y1, x2, y2 = box
    r_start = next((i for i in range(len(rows)-1) if rows[i] <= y1 <= rows[i+1]), -1)
    r_end   = next((i for i in range(len(rows)-1) if rows[i] <= y2 <= rows[i+1]), r_start)
    c_start = next((j for j in range(len(cols)-1) if cols[j] <= x1 <= cols[j+1]), -1)
    c_end   = next((j for j in range(len(cols)-1) if cols[j] <= x2 <= cols[j+1]), c_start)
    return r_start, r_end, c_start, c_end


def detect_anchor_column(df):
    n_rows = len(df)
    best_col, best_score = 0, -1
    for c in range(min(3, df.shape[1])):
        non_empty = df.iloc[:, c].str.strip().ne("").sum()
        if 0 < non_empty < n_rows:
            score = non_empty
            if score > best_score:
                best_score, best_col = score, c
    return best_col


def drop_footnote_rows(df):
    """Remove trailing rows that are footnotes / captions outside the table body."""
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


# ----------------------------
# 3. Structure detection
# ----------------------------

def get_table_structure(table_img):
    inputs = _tatr_processor(images=table_img, return_tensors="pt")
    with torch.no_grad():
        outputs = _tatr_model(**inputs)
    target_sizes = torch.tensor([table_img.size[::-1]])
    processed = _tatr_processor.post_process_object_detection(
        outputs, threshold=TATR_THRESHOLD, target_sizes=target_sizes
    )[0]

    ai_rows, ai_cols, spanning_boxes = [], [], []

    for box, label in zip(processed["boxes"], processed["labels"]):
        name = _TATR_LABELS[label.item()]
        b    = [int(v) for v in box.tolist()]
        if name == "table row":
            ai_rows.extend([b[1], b[3]])
        elif name == "table column":
            ai_cols.extend([b[0], b[2]])
        elif name == "table spanning cell":
            spanning_boxes.append(b)

    final_rows = merge_points([0, table_img.height] + ai_rows, thresh=ROW_MERGE_THRESH)
    final_cols = merge_points([0, table_img.width]  + ai_cols, thresh=COL_MERGE_THRESH)

    if len(final_cols) < 2:
        final_cols = [0, table_img.width]

    spanning_cells = []
    for b in spanning_boxes:
        rs, re, cs, ce = box_to_cell(b, final_rows, final_cols)
        if rs != -1 and cs != -1:
            spanning_cells.append((rs, re, cs, ce))

    return final_rows, final_cols, spanning_cells


# ----------------------------
# 4. Table processing
# ----------------------------

def process_table(table_img):
    rows, cols, spanning_cells = get_table_structure(table_img)
    tw, th = table_img.size
    n_rows = len(rows) - 1
    n_cols = len(cols) - 1

    if n_rows <= 0 or n_cols <= 0:
        return pd.DataFrame()

    data    = [["" for _ in range(n_cols)] for _ in range(n_rows)]
    ocr_res = _ocr_model([np.array(table_img.convert("RGB"))])

    for page in ocr_res.pages:
        for block in page.blocks:
            for line in block.lines:
                for word in line.words:
                    wx = ((word.geometry[0][0] + word.geometry[1][0]) / 2) * tw
                    wy = ((word.geometry[0][1] + word.geometry[1][1]) / 2) * th

                    c_idx = next((j for j in range(n_cols) if cols[j] <= wx <= cols[j+1]), -1)
                    if c_idx == -1:
                        c_idx = 0 if wx < cols[0] else n_cols - 1

                    r_idx = next((i for i in range(n_rows) if rows[i] <= wy <= rows[i+1]), -1)
                    if r_idx == -1:
                        r_idx = 0 if wy < rows[0] else n_rows - 1

                    data[r_idx][c_idx] += word.value + " "

    df = pd.DataFrame(data).map(lambda x: x.strip() if isinstance(x, str) else x)

    # Drop footnote / caption rows that YOLO captured below the table border
    df = drop_footnote_rows(df)

    df = df.loc[:, df.apply(lambda col: col.str.strip().ne("").any())]
    df = df[df.apply(lambda row: row.str.strip().ne("").any(), axis=1)]
    df = df.reset_index(drop=True)
    df.columns = range(df.shape[1])

    if df.empty:
        return df

    if spanning_cells:
        row_groups = {}
        for (rs, re, cs, ce) in spanning_cells:
            for r in range(rs, re + 1):
                if r < len(df):
                    row_groups[r] = rs

        merged_rows = []
        visited = set()
        for i in range(len(df)):
            if i in visited:
                continue
            leader = row_groups.get(i, i)
            if leader != i:
                visited.add(i)
                continue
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
        anchor = detect_anchor_column(df)
        merged_rows = []
        for i in range(len(df)):
            row        = list(df.iloc[i])
            anchor_val = str(row[anchor]).strip()
            is_continuation = i > 0 and anchor_val == ""

            if not is_continuation and i > 0:
                non_empty_cols = [c for c in range(len(row)) if str(row[c]).strip()]
                prev_non_empty = [c for c in range(len(merged_rows[-1])) if str(merged_rows[-1][c]).strip()]
                if (non_empty_cols
                        and set(non_empty_cols).issubset(set(prev_non_empty))
                        and len(non_empty_cols) < len(prev_non_empty) / 2):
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


# ----------------------------
# 5. Debug visualisation
# ----------------------------

def debug_show_cells(table_img, row_boundaries, col_boundaries, table_idx):
    """Draw the TATR cell grid on the image and label each cell with its OCR content."""
    import matplotlib.patches as patches

    tw, th = table_img.size
    n_rows = len(row_boundaries) - 1
    n_cols = len(col_boundaries) - 1

    ocr_res = _ocr_model([np.array(table_img.convert("RGB"))])
    cell_text = [["" for _ in range(n_cols)] for _ in range(n_rows)]
    for page in ocr_res.pages:
        for block in page.blocks:
            for line in block.lines:
                for word in line.words:
                    wx = ((word.geometry[0][0] + word.geometry[1][0]) / 2) * tw
                    wy = ((word.geometry[0][1] + word.geometry[1][1]) / 2) * th
                    c_idx = next((j for j in range(n_cols) if col_boundaries[j] <= wx <= col_boundaries[j+1]), -1)
                    if c_idx == -1:
                        c_idx = 0 if wx < col_boundaries[0] else n_cols - 1
                    r_idx = next((i for i in range(n_rows) if row_boundaries[i] <= wy <= row_boundaries[i+1]), -1)
                    if r_idx == -1:
                        r_idx = 0 if wy < row_boundaries[0] else n_rows - 1
                    cell_text[r_idx][c_idx] += word.value + " "

    fig, ax = plt.subplots(1, figsize=(max(20, tw / 50), max(14, th / 50)))
    ax.imshow(table_img)
    colors = plt.cm.tab20.colors

    for ri in range(n_rows):
        for ci in range(n_cols):
            x0 = col_boundaries[ci]
            y0 = row_boundaries[ri]
            w  = col_boundaries[ci + 1] - x0
            h  = row_boundaries[ri + 1] - y0
            color = colors[(ri * n_cols + ci) % len(colors)]
            rect = patches.Rectangle((x0, y0), w, h,
                                      linewidth=1.5, edgecolor="black",
                                      facecolor=color, alpha=0.25)
            ax.add_patch(rect)
            txt = cell_text[ri][ci].strip()
            label = f"[R{ri},C{ci}]\n{txt[:40]}{'…' if len(txt) > 40 else ''}"
            ax.text(x0 + w / 2, y0 + h / 2, label,
                    ha="center", va="center", fontsize=6, wrap=True,
                    bbox=dict(facecolor="white", alpha=0.6, boxstyle="round,pad=0.1"))

    for y in row_boundaries:
        ax.axhline(y=y, color="red", linewidth=1.2, alpha=0.9)
    for x in col_boundaries:
        ax.axvline(x=x, color="blue", linewidth=1.2, alpha=0.9)

    plt.title(f"Table {table_idx} — {n_rows} rows × {n_cols} cols (TATR grid + OCR content)",
              fontsize=11)
    plt.axis("off")
    plt.tight_layout()
    debug_path = f"debug_table_{table_idx}_cells.png"
    plt.savefig(debug_path, dpi=180, bbox_inches="tight")
    plt.close()
    print(f"  [debug] cell map saved → {debug_path}")


# ----------------------------
# 6. Export helpers
# ----------------------------

def export_dataframe(df, table_idx, fmt, base_name):
    stem = f"{base_name}_table{table_idx}"
    if fmt == "csv":
        path = f"{stem}.csv"
        df.to_csv(path, index=False, header=False)
    elif fmt == "json":
        path = f"{stem}.json"
        df.to_json(path, orient="records", force_ascii=False, indent=2)
    elif fmt == "excel":
        path = f"{stem}.xlsx"
        df.to_excel(path, index=False, header=False)
    elif fmt == "txt":
        path = f"{stem}.txt"
        with open(path, "w", encoding="utf-8") as f:
            f.write(tabulate(df, tablefmt="grid", showindex=False))
            f.write("\n")
    else:
        return
    print(f"  Exported → {path}")


# ----------------------------
# 7. Pipeline runner
# ----------------------------

def run_pipeline(image_path, debug=False, output_fmt=None):
    if not os.path.isfile(image_path):
        print(f"Error: file not found — {image_path}", file=sys.stderr)
        sys.exit(1)

    load_models()

    image   = Image.open(image_path).convert("RGB")
    results = _layout_model.predict(image, conf=YOLO_CONF, verbose=False)[0]

    table_boxes = [
        box.tolist()
        for box, cls in zip(results.boxes.xyxy, results.boxes.cls)
        if _layout_model.names[int(cls)].lower() == "table"
    ]

    if not table_boxes:
        print("No tables detected.")
        return

    table_boxes.sort(key=lambda b: b[1])
    merged = [table_boxes[0]]
    for box in table_boxes[1:]:
        prev = merged[-1]
        if box[1] - prev[3] < YOLO_MERGE_GAP:
            merged[-1] = [
                min(prev[0], box[0]), min(prev[1], box[1]),
                max(prev[2], box[2]), max(prev[3], box[3]),
            ]
        else:
            merged.append(box)

    base_name = os.path.splitext(os.path.basename(image_path))[0]

    for idx, (x1, y1, x2, y2) in enumerate(merged, 1):
        print(f"\n--- Table {idx} ---")
        crop = image.crop((
            max(0,            x1 - TABLE_PAD),
            max(0,            y1 - TABLE_PAD),
            min(image.width,  x2 + TABLE_PAD),
            min(image.height, y2 + TABLE_PAD),
        ))

        if debug:
            rows, cols, _ = get_table_structure(crop)
            debug_show_cells(crop, rows, cols, idx)

        df = process_table(crop)
        if df.empty:
            print("Empty structure detected.")
        else:
            print(tabulate(df, tablefmt="grid", showindex=False))
            if output_fmt:
                export_dataframe(df, idx, output_fmt, base_name)


# ----------------------------
# 8. CLI entry point
# ----------------------------

def parse_args():
    parser = argparse.ArgumentParser(
        description="Universal table extraction pipeline",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("image", help="Path to the input image (PNG, JPG, …)")
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Save cell visualisation image alongside the output",
    )
    parser.add_argument(
        "--output",
        choices=["csv", "json", "excel", "txt"],
        default=None,
        help="Export each table to a file in the chosen format",
    )
    return parser.parse_args()


if __name__ == "__main__":
    matplotlib.use("Agg")
    args = parse_args()
    run_pipeline(args.image, debug=args.debug, output_fmt=args.output)
