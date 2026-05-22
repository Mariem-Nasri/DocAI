#!/usr/bin/env python3
"""
visualize_tatr_cells.py
─────────────────────────────────────────────────────────────────────────────
Draw TATR cell bounding boxes on PDF pages that contain tables.

For each page with a detected table, saves a PNG with:
  - Red  rectangle  : table outer bbox
  - Blue rectangles : individual cell bboxes (with row,col label)
  - Green line      : column split positions (from _col_splits_from_cells)

Usage:
  python scripts/visualize_tatr_cells.py data/input/Test2.pdf
Output PNGs saved to:  data/input/output/tatr_vis/
"""

import sys
import argparse
from pathlib import Path

import deepdoctection as dd
import torch
from pdf2image import convert_from_path
from PIL import Image, ImageDraw, ImageFont

# ── color palette ──────────────────────────────────────────────────────────
COLOR_TABLE  = (255,  30,  30)   # red  – table outer bbox
COLOR_CELL   = ( 30,  80, 255)   # blue – cell bbox
COLOR_HEADER = ( 30, 180,  80)   # green – header cell
COLOR_SPLIT  = (255, 165,   0)   # orange – column split lines
LINE_WIDTH   = 3


def get_bbox_normalized(obj, page_w, page_h):
    """Try to extract (x1,y1,x2,y2) in [0,1] from a deepdoctection object."""
    def _try(bb):
        if bb is None:
            return None
        ulx = getattr(bb, "ulx", None)
        if ulx is None: ulx = getattr(bb, "x1", None)
        uly = getattr(bb, "uly", None)
        if uly is None: uly = getattr(bb, "y1", None)
        lrx = getattr(bb, "lrx", None)
        if lrx is None: lrx = getattr(bb, "x2", None)
        lry = getattr(bb, "lry", None)
        if lry is None: lry = getattr(bb, "y2", None)
        if None in (ulx, uly, lrx, lry):
            return None
        ulx, uly, lrx, lry = float(ulx), float(uly), float(lrx), float(lry)
        if getattr(bb, "absolute_coords", False) and page_w > 1 and page_h > 1:
            ulx /= page_w; lrx /= page_w
            uly /= page_h; lry /= page_h
        # If still > 1, likely pixel coords without absolute_coords flag
        if lrx > 1.5 or lry > 1.5:
            ulx /= page_w; lrx /= page_w
            uly /= page_h; lry /= page_h
        return ulx, uly, lrx, lry

    # Try via _image_annotation first
    try:
        ia = object.__getattribute__(obj, "__dict__").get("_image_annotation")
        if ia is not None:
            ia_d = object.__getattribute__(ia, "__dict__")
            for k in ("_bbox", "bounding_box", "bbox", "_bounding_box"):
                if k in ia_d:
                    r = _try(ia_d[k])
                    if r: return r
    except Exception:
        pass

    # Fallback: search all attributes
    for candidate in [obj] + list(vars(obj).values() if hasattr(obj, "__dict__") else []):
        try:
            d = object.__getattribute__(candidate, "__dict__")
        except Exception:
            continue
        for k in ("_bbox", "bounding_box", "bbox", "_bounding_box"):
            if k in d:
                r = _try(d[k])
                if r: return r
    return None


def norm_to_px(bbox, img_w, img_h):
    """Convert normalized [0,1] bbox to pixel coords."""
    x1, y1, x2, y2 = bbox
    return (
        int(x1 * img_w), int(y1 * img_h),
        int(x2 * img_w), int(y2 * img_h),
    )


def draw_tables_on_page(page, page_img: Image.Image, page_idx: int, page_w: float, page_h: float):
    """Draw all table + cell bboxes for one page."""
    draw = ImageDraw.Draw(page_img, "RGBA")
    img_w, img_h = page_img.size

    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 14)
        font_sm = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 12)
    except Exception:
        font = ImageFont.load_default()
        font_sm = font

    tables = list(page.tables) if hasattr(page, "tables") else []
    if not tables:
        return False  # no tables on this page

    for t_idx, table in enumerate(tables):
        # Draw table outer bbox (page-relative)
        t_bbox = get_bbox_normalized(table, page_w, page_h)
        if t_bbox:
            px = norm_to_px(t_bbox, img_w, img_h)
            draw.rectangle(px, outline=COLOR_TABLE, width=LINE_WIDTH + 1)
            draw.text((px[0]+4, px[1]+2), f"TABLE {t_idx+1}  ({table.number_of_rows}r×{table.number_of_columns}c)",
                      fill=COLOR_TABLE, font=font)

        # TATR cell bboxes are crop-relative [0,1].
        # Convert to page-relative: page_coord = t_min + crop * t_size
        tx1, ty1, tx2, ty2 = t_bbox if t_bbox else (0.0, 0.0, 1.0, 1.0)
        t_width  = tx2 - tx1
        t_height = ty2 - ty1

        # Draw each cell bbox
        cells = list(table.cells) if hasattr(table, "cells") else []
        for cell in cells:
            r = getattr(cell, "row_number", "?")
            c = getattr(cell, "column_number", "?")
            is_header = "header" in str(getattr(cell, "category_name", "")).lower()
            color = COLOR_HEADER if is_header else COLOR_CELL

            # Try to get raw cell bbox (may be crop-relative or abs pixel)
            raw = get_bbox_normalized(cell, page_w, page_h)
            if raw is None:
                print(f"  WARNING: cell r{r}c{c} – no bbox found")
                continue

            cx1, cy1, cx2, cy2 = raw

            # If values look crop-relative (all ≤ 1 and within plausible range),
            # apply the crop→page transform using the table bbox.
            if cx2 <= 1.05 and cy2 <= 1.05:
                # Crop-relative → page-relative
                cx1 = tx1 + cx1 * t_width
                cy1 = ty1 + cy1 * t_height
                cx2 = tx1 + cx2 * t_width
                cy2 = ty1 + cy2 * t_height

            px = norm_to_px((cx1, cy1, cx2, cy2), img_w, img_h)
            fill_color = color + (40,)
            draw.rectangle(px, fill=fill_color, outline=color, width=LINE_WIDTH)
            label = f"r{r}c{c}"
            draw.text((px[0]+3, px[1]+3), label, fill=color, font=font_sm)

    return True


def visualize(pdf_path: Path, out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"Loading deepdoctection analyzer...")
    analyzer = dd.get_dd_analyzer()

    print(f"Converting PDF to images for rendering...")
    pdf_images = convert_from_path(str(pdf_path), dpi=300)

    print(f"Running deepdoctection on {pdf_path.name} ...")
    df = analyzer.analyze(path=str(pdf_path))
    df.reset_state()

    page_idx = 0
    pages_with_tables = 0

    for page in df:
        page_idx += 1
        tables = list(page.tables) if hasattr(page, "tables") else []

        if not tables:
            print(f"  Page {page_idx}: no tables, skipping")
            continue

        print(f"  Page {page_idx}: {len(tables)} table(s) detected")
        for t_idx, table in enumerate(tables):
            print(f"    Table {t_idx+1}: {table.number_of_rows} rows × {table.number_of_columns} cols, "
                  f"{len(list(table.cells)) if hasattr(table,'cells') else 0} cells")

        # Get page pixel dimensions from deepdoctection
        try:
            page_w = float(page.width)
            page_h = float(page.height)
        except Exception:
            page_w, page_h = 2480.0, 3508.0  # fallback A4 at 300dpi

        # Use the pdf2image rendering for this page (0-indexed)
        img_idx = page_idx - 1
        if img_idx >= len(pdf_images):
            print(f"  WARNING: page {page_idx} image not found")
            continue
        page_img = pdf_images[img_idx].copy()

        had_tables = draw_tables_on_page(page, page_img, page_idx, page_w, page_h)
        if had_tables:
            out_path = out_dir / f"page_{page_idx:02d}_tatr.png"
            page_img.save(str(out_path))
            print(f"  → Saved: {out_path}")
            pages_with_tables += 1

    print(f"\nDone. {pages_with_tables} page(s) with tables visualized → {out_dir}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Visualize TATR cell bboxes on PDF pages")
    parser.add_argument("pdf", help="Input PDF file")
    parser.add_argument("--out", default=None, help="Output directory (default: data/input/output/tatr_vis/)")
    args = parser.parse_args()

    pdf_path = Path(args.pdf)
    if args.out:
        out_dir = Path(args.out)
    else:
        out_dir = pdf_path.parent.parent / "output" / "tatr_vis"

    visualize(pdf_path, out_dir)
