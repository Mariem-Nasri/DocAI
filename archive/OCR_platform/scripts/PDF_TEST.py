#!/usr/bin/env python3
"""
FAST GPU-Optimized Structured PDF Analysis
- Single analyzer instance
- Full layout + tables + OCR
- Optimized for RTX 2050 (4GB VRAM)
- Saves handoff TXT for agent pipeline
"""

import os
import time
import gc
from pathlib import Path
from datetime import datetime
import argparse

import torch
import deepdoctection as dd
from PIL import Image

# =============================================================================
# GPU OPTIMIZATIONS
# =============================================================================

print(f"CUDA available: {torch.cuda.is_available()}")

if torch.cuda.is_available():
    torch.backends.cudnn.benchmark = True      # faster conv ops
    torch.backends.cuda.matmul.allow_tf32 = True
    torch.backends.cudnn.allow_tf32 = True


# =============================================================================
# TEXT CLEANING
# =============================================================================

def clean_ocr_text(text: str) -> str:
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

def rebuild_table_properly(table) -> str:
    if not hasattr(table, 'cells') or not table.cells:
        return "[TABLE - NO CELLS]"

    rows = getattr(table, "number_of_rows", 0)
    cols = getattr(table, "number_of_columns", 0)

    if rows == 0 or cols == 0:
        return "[TABLE - INVALID DIMENSIONS]"

    grid = [[""] * cols for _ in range(rows)]

    for cell in table.cells:
        row = getattr(cell, "row_number", None)
        col = getattr(cell, "column_number", None)
        if row and col and 1 <= row <= rows and 1 <= col <= cols:
            grid[row-1][col-1] = clean_ocr_text(getattr(cell, "text", "").strip())

    return "\n".join(" | ".join(row) for row in grid)


# =============================================================================
# FAST STRUCTURED ANALYSIS
# =============================================================================

def analyze_fast(pdf_path: str, output_dir: str = None, dpi: int = 150):

    if not os.path.exists(pdf_path):
        print("❌ File not found.")
        return

    start_total = time.perf_counter()

    # ── Output dirs ──────────────────────────────────────────────────────────
    if output_dir is None:
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        output_dir = f"data/output/fast_structured_{timestamp}"

    Path(output_dir).mkdir(parents=True, exist_ok=True)

    # Handoff folder for agent pipeline
    handoff_dir = Path(__file__).resolve().parents[2] / "data" / "intermediate"
    handoff_dir.mkdir(parents=True, exist_ok=True)

    # ── Load analyzer ────────────────────────────────────────────────────────
    print("\n🚀 Loading DeepDoctection (DocTr GPU mode)...")

    analyzer = dd.get_dd_analyzer(
        config_overwrite=[
            "USE_ROTATOR=False",
            "USE_LAYOUT=True",
            "USE_LAYOUT_NMS=True",
            "USE_LAYOUT_LINK=True",
            "USE_TABLE_SEGMENTATION=True",
            "USE_TABLE_REFINEMENT=False",   # big speedup
            "USE_OCR=True",
            "OCR.USE_DOCTR=True",
            "OCR.USE_TESSERACT=False",
            "USE_PDF_MINER=False",
        ]
    )

    # ── Run analysis ─────────────────────────────────────────────────────────
    print("⚡ Running structured analysis...")

    df = analyzer.analyze(path=pdf_path)
    df.reset_state()

    # Use list + join instead of string concat (much faster for large docs)
    output_parts = []
    total_tables = 0
    total_pages = 0

    # Wrap inference in no_grad for speed
    with torch.no_grad():
        for page_number, page in enumerate(df, start=1):
            total_pages += 1

            output_parts.append(f"\n{'='*60}\nPAGE {page_number}\n{'='*60}\n\n")

            # Collect and sort elements by reading order
            elements = []

            for layout in page.layouts:
                order = getattr(layout, "reading_order", None) or 10_000
                elements.append(("layout", order, layout))

            for table in page.tables:
                order = getattr(table, "reading_order", None) or 10_000
                elements.append(("table", order, table))

            elements.sort(key=lambda x: x[1])

            for elem_type, _, elem in elements:
                if elem_type == "layout":
                    if hasattr(elem, "text") and elem.text:
                        output_parts.append(clean_ocr_text(elem.text.strip()) + "\n\n")
                else:
                    output_parts.append(
                        "\n" + "-"*80 + "\nTABLE\n" + "-"*80 + "\n\n"
                        + rebuild_table_properly(elem) + "\n\n"
                    )
                    total_tables += 1

            # Only GC every 5 pages instead of every page
            if page_number % 5 == 0:
                del page
                gc.collect()
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()

    # ── Build final text ─────────────────────────────────────────────────────
    output_text = "".join(output_parts)

    # ── Save main output ─────────────────────────────────────────────────────
    output_file = Path(output_dir) / f"{Path(pdf_path).stem}_FAST_STRUCTURED.txt"
    output_file.write_text(output_text, encoding="utf-8")

    # ── Save handoff file for agent pipeline ─────────────────────────────────
    pdf_stem = Path(pdf_path).stem
    handoff_file = handoff_dir / f"{pdf_stem}_raw_text.txt"
    handoff_file.write_text(output_text, encoding="utf-8")

    # ── Stats ────────────────────────────────────────────────────────────────
    total_time = time.perf_counter() - start_total

    print("\n" + "="*80)
    print("✅ DONE (DocTr GPU Mode)")
    print("="*80)
    print(f"📊 Pages processed : {total_pages}")
    print(f"📊 Tables found    : {total_tables}")
    print(f"⏱  Total time      : {total_time:.2f}s")
    print(f"⚡ Avg per page    : {total_time/total_pages:.2f}s")
    print(f"📄 Output file     : {output_file}")
    print(f"📤 Handoff file    : {handoff_file}")
    print("="*80 + "\n")

    return str(handoff_file)


# =============================================================================
# ENTRY
# =============================================================================

def main():
    parser = argparse.ArgumentParser(description="Fast Structured OCR with DocTr")
    parser.add_argument("pdf_file")
    parser.add_argument(
        "--dpi", type=int, default=150,
        help="DPI for rendering (default 150, lower = faster)"
    )
    parser.add_argument("--output-dir")
    args = parser.parse_args()

    analyze_fast(
        args.pdf_file,
        output_dir=args.output_dir,
        dpi=args.dpi
    )


if __name__ == "__main__":
    main()