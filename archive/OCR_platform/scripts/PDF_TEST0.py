#!/usr/bin/env python3
"""
FAST GPU-Optimized Structured PDF Analysis
Single analyzer instance
Batch image processing
Full layout + tables + OCR
Optimized 
"""

import os
import time
import gc
from pathlib import Path
from datetime import datetime
import argparse
import torch
import numpy as np
from pdf2image import convert_from_path
import deepdoctection as dd
from PIL import Image

import torch
print(torch.cuda.is_available())

# =============================================================================
# TEXT CLEANING
# =============================================================================

def clean_ocr_text(text):
    replacements = {
        ' tot ': ' to ', ' ber ': ' be ', ' oft ': ' of ', ' att ': ' at ',
        ' isi ': ' is ', ' isl ': ' is ', ' aret ': ' are ', ' thel ': ' the ',
        ' hiSNPs': ' htSNPs', ' SNPS': ' SNPs', ' inti ': ' in ', ' ont ': ' on ',
    }
    for old, new in replacements.items():
        text = text.replace(old, new)
    while '  ' in text:
        text = text.replace('  ', ' ')
    return text


# =============================================================================
# TABLE RECONSTRUCTION
# =============================================================================

def rebuild_table_properly(table):
    if not hasattr(table, 'cells') or not table.cells:
        return "[TABLE - NO CELLS]"

    rows = getattr(table, "number_of_rows", 0)
    cols = getattr(table, "number_of_columns", 0)

    if rows == 0 or cols == 0:
        return "[TABLE - INVALID DIMENSIONS]"

    grid = [["" for _ in range(cols)] for _ in range(rows)]

    for cell in table.cells:
        row = getattr(cell, "row_number", None)
        col = getattr(cell, "column_number", None)
        if row and col:
            grid[row-1][col-1] = clean_ocr_text(getattr(cell, "text", "").strip())

    lines = []
    for row in grid:
        lines.append(" | ".join(row))

    return "\n".join(lines)


# =============================================================================
# FAST STRUCTURED ANALYSIS
# =============================================================================

def analyze_fast(pdf_path, output_dir=None, dpi=200):

    if not os.path.exists(pdf_path):
        print("❌ File not found.")
        return

    start_total = time.perf_counter()

    if output_dir is None:
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        output_dir = f"data/output/fast_structured_{timestamp}"

    Path(output_dir).mkdir(parents=True, exist_ok=True)

    print("\n🚀 Loading DeepDoctection (DocTr GPU mode)...")

    analyzer = dd.get_dd_analyzer(
        config_overwrite=[
            "USE_ROTATOR=False",                 # 🔥 disable Tesseract OSD
            "USE_LAYOUT=True",
            "USE_LAYOUT_NMS=True",
            "USE_LAYOUT_LINK=True",
            "USE_TABLE_SEGMENTATION=True",
            "USE_TABLE_REFINEMENT=False",        # faster
            "USE_OCR=True",
            "OCR.USE_DOCTR=True",                # 🔥 force DocTr
            "OCR.USE_TESSERACT=False",
            "USE_PDF_MINER=False",
        ]
    )

    print("⚡ Running structured analysis (stream mode)...")

    df = analyzer.analyze(path=pdf_path)
    df.reset_state()

    output_text = ""
    total_tables = 0
    total_pages = 0

    for page_number, page in enumerate(df, start=1):
        total_pages += 1

        output_text += f"\n{'='*60}\nPAGE {page_number}\n{'='*60}\n\n"

        # Save annotated image (optional – comment out for more speed)
        #try:
            #img = page.viz(show_tables=True, show_layouts=True)
           # Image.fromarray(img).save(
             #   Path(output_dir) / f"page_{page_number:03d}_annotated.png"
           # )
        #except:
            #pass

        elements = []

        for layout in page.layouts:
            order = getattr(layout, "reading_order", None)
            if order is None:
                order = 10_000
            elements.append(("layout", order, layout))

        for table in page.tables:
            order = getattr(table, "reading_order", None)
            if order is None:
                order = 10_000
            elements.append(("table", order, table))

        elements.sort(key=lambda x: x[1])

        for elem_type, _, elem in elements:

            if elem_type == "layout":
                if hasattr(elem, "text") and elem.text:
                    output_text += clean_ocr_text(elem.text.strip()) + "\n\n"

            else:
                output_text += "\n" + "-"*80 + "\nTABLE\n" + "-"*80 + "\n\n"
                output_text += rebuild_table_properly(elem) + "\n\n"
                total_tables += 1

        del page
        gc.collect()

    output_file = Path(output_dir) / f"{Path(pdf_path).stem}_FAST_STRUCTURED.txt"

    with open(output_file, "w", encoding="utf-8") as f:
        f.write(output_text)

    total_time = time.perf_counter() - start_total

    print("\n" + "="*80)
    print("✅ DONE (DocTr GPU Mode)")
    print("="*80)
    print(f"📊 Pages: {total_pages}")
    print(f"📊 Tables: {total_tables}")
    print(f"⏱ Total time: {total_time:.2f}s")
    print(f"⚡ Avg per page: {total_time/total_pages:.2f}s")
    print(f"📄 Output: {output_file}")
    print("="*80 + "\n")


# =============================================================================
# ENTRY
# =============================================================================

def main():
    parser = argparse.ArgumentParser(description="Fast Structured OCR with DocTr")
    parser.add_argument("pdf_file")
    parser.add_argument("--dpi", type=int, default=200,
                        help="Lower DPI = faster (recommended 200 for RTX 2050)")
    parser.add_argument("--output-dir")
    args = parser.parse_args()

    analyze_fast(
        args.pdf_file,
        output_dir=args.output_dir,
        dpi=args.dpi
    )


if __name__ == "__main__":
    main()
