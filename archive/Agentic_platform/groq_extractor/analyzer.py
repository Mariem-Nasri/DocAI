"""
ocr_engine/analyzer.py
───────────────────────
Wraps your existing deepdoctection OCR pipeline.
Produces a full_report.txt with --- Page N --- markers
that the extraction agents can parse.

If deepdoctection is not installed, run_pipeline.py
automatically falls back to pdfplumber.
"""

import os
import sys
from pathlib import Path


def analyze_document(pdf_path: str, output_txt: str) -> None:
    """
    Run deepdoctection OCR on a PDF and write output to output_txt.
    Replace the body of this function with your existing OCR code.
    """
    try:
        import deepdoctection as dd
    except ImportError:
        raise ImportError("deepdoctection not installed")

    # ── paste your existing deepdoctection pipeline here ──────────────────────
    #
    # Example (replace with your actual code):
    #
    # analyzer = dd.get_dd_analyzer(tables=True)
    # df = analyzer.analyze(path=pdf_path)
    # df.reset_state()
    #
    # pages = []
    # for page_num, dp in enumerate(df, 1):
    #     text = rebuild_table_with_spans(dp)   # your existing function
    #     pages.append(f"--- Page {page_num} ---\n{text}")
    #
    # Path(output_txt).write_text("\n\n".join(pages), encoding="utf-8")
    #
    # ─────────────────────────────────────────────────────────────────────────

    raise NotImplementedError(
        "Paste your existing deepdoctection code into ocr_engine/analyzer.py"
    )
