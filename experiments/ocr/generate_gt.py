#!/usr/bin/env python3
"""
Generate ground-truth text (+ HTML tables) from original digital PDFs.
Output goes to  data/gt/<stem>/  with:
    full_text.txt       — all pages concatenated, === PAGE N === headers
    page_<N>.txt        — per-page plain text
    page_<N>_tables.html— per-page tables as HTML (when detected)
    metadata.json       — page count, table counts, etc.
"""

import json
import os
import sys
from pathlib import Path

import pdfplumber

MAX_PAGES = 20   # cap per document

DIGITAL_INPUTS = {
    "scanned_Test2.pdf":     "data/input/Test2.pdf",
    "scanned_test2.pdf":     "data/input/Test2.pdf",   # duplicate
    "scanned_EX-10.59.pdf":  "data/input/EX-10.59.pdf",
    "scanned_2019-exposure-amount-derivative-contracts-3064-ae80-staff-003-03.pdf":
        "data/input/2019-exposure-amount-derivative-contracts-3064-ae80-staff-003-03.pdf",
}

GT_DIR = Path("data/gt")


def table_to_html(table: list) -> str:
    rows_html = []
    for i, row in enumerate(table):
        tag = "th" if i == 0 else "td"
        cells = "".join(
            f"<{tag}>{str(cell or '').strip()}</{tag}>" for cell in row
        )
        rows_html.append(f"  <tr>{cells}</tr>")
    return "<table border='1'>\n" + "\n".join(rows_html) + "\n</table>"


def extract_gt(scanned_name: str, original_path: str) -> dict:
    orig = Path(original_path)
    if not orig.exists():
        return {"error": f"original not found: orig"}

    out_dir = GT_DIR / Path(scanned_name).stem
    out_dir.mkdir(parents=True, exist_ok=True)

    all_pages_text = []
    meta = {"source": original_path, "pages": [], "table_count": 0}

    with pdfplumber.open(str(orig)) as pdf:
        n = min(len(pdf.pages), MAX_PAGES)
        print(f"  {scanned_name}: {len(pdf.pages)} pages in original, processing {n}")

        for i, page in enumerate(pdf.pages[:n], start=1):
            text = page.extract_text() or ""
            tables = page.extract_tables() or []

            # save per-page text
            (out_dir / f"page_{i:03d}.txt").write_text(text, encoding="utf-8")

            # save per-page tables as HTML
            table_html_parts = []
            for t in tables:
                table_html_parts.append(table_to_html(t))
            if table_html_parts:
                html = "\n\n".join(table_html_parts)
                (out_dir / f"page_{i:03d}_tables.html").write_text(html, encoding="utf-8")

            separator = "=" * 30
            all_pages_text.append(f"{separator}\nPAGE {i}\n{separator}\n{text}")
            meta["pages"].append({
                "page": i,
                "char_count": len(text),
                "table_count": len(tables),
            })
            meta["table_count"] += len(tables)
            print(f"    page {i}/{n}: {len(text)} chars, {len(tables)} tables")

    full_text = "\n\n".join(all_pages_text)
    (out_dir / "full_text.txt").write_text(full_text, encoding="utf-8")
    (out_dir / "metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"  -> saved to {out_dir}/")
    return meta


def main():
    GT_DIR.mkdir(parents=True, exist_ok=True)
    summary = {}

    for scanned_name, original_path in DIGITAL_INPUTS.items():
        print(f"\nGenerating GT for: {scanned_name}")
        result = extract_gt(scanned_name, original_path)
        summary[scanned_name] = result

    (GT_DIR / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\nDone. GT index at {GT_DIR}/summary.json")


if __name__ == "__main__":
    os.chdir(Path(__file__).parent.parent.parent)
    main()
