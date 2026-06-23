#!/usr/bin/env python3
"""
Run DeepDoctection on the benchmark corpus, extract HTML tables via dp.tables[i].html,
and compute TEDS against the LightOn ground truth.

Usage:
    python experiments/ocr/deepdoc_teds.py \
        --benchmark experiments/benchmark_results/full_benchmark_20260607_141118
"""

from __future__ import annotations

import argparse
import csv
import io
import re
import time
from pathlib import Path

import pypdfium2

BASE       = Path(__file__).parent.parent.parent
DATA_DIR   = BASE / "data" / "output"
GT_DIR     = BASE / "data" / "gt"
MAX_PAGES  = 20
_TABLE_RE  = re.compile(r"<table[^>]*>.*?</table>", re.DOTALL | re.IGNORECASE)

DOCS = [
    "scanned_Test2",
    "scanned_exhibit1",
    "scanned_exhibit4.52",
    "scanned_exhibit10.1",
    "scanned_2019-exposure-amount-derivative-contracts-3064-ae80-staff-003-03",
]


# ──────────────────────────────────────────────────────────────────────────────
# PDF → PIL pages
# ──────────────────────────────────────────────────────────────────────────────

def pdf_to_images(pdf_path: Path, n: int):
    doc = pypdfium2.PdfDocument(str(pdf_path))
    pages = []
    for i in range(min(n, len(doc))):
        bmp = doc[i].render(scale=150 / 72)
        pages.append(bmp.to_pil())
    return pages


# ──────────────────────────────────────────────────────────────────────────────
# DeepDoctection runner — returns concatenated HTML tables per document
# ──────────────────────────────────────────────────────────────────────────────

def run_deepdoc(pdf_path: Path, n: int) -> str:
    import deepdoctection as dd

    analyzer = dd.get_dd_analyzer()
    images = pdf_to_images(pdf_path, n)
    all_tables_html: list[str] = []

    for i, img in enumerate(images):
        buf = io.BytesIO()
        img.save(buf, "PNG")
        img_bytes = buf.getvalue()

        tmp = f"/tmp/deepdoc_teds_{i:03d}.png"
        df = analyzer.analyze(path=tmp, bytes=img_bytes)
        df.reset_state()
        dp = next(iter(df))

        for t in dp.tables:
            html = t.html
            if html and "<td>" in html:
                all_tables_html.append(html)

        print(f"    page {i+1}/{len(images)} — {len(dp.tables)} table(s) detected")

    return "\n".join(all_tables_html)


# ──────────────────────────────────────────────────────────────────────────────
# TEDS
# ──────────────────────────────────────────────────────────────────────────────

def html_to_tree(html: str):
    from apted.helpers import Tree
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    table = soup.find("table")
    if table is None:
        return Tree("empty")

    def convert(el):
        if not hasattr(el, "name") or el.name is None:
            text = (el.string or "").strip().replace("{", "").replace("}", "")
            return Tree(text) if text else None
        kids = [k for c in el.children for k in [convert(c)] if k is not None]
        return Tree(el.name, *kids)

    return convert(table)


def tree_size(node) -> int:
    if node is None:
        return 0
    return 1 + sum(tree_size(c) for c in (node.children or []))


def teds_score(pred_html: str, gt_html: str) -> float:
    from apted import APTED

    pt = html_to_tree(pred_html)
    gt = html_to_tree(gt_html)
    dist = APTED(pt, gt).compute_edit_distance()
    denom = max(tree_size(pt), tree_size(gt))
    return round(1.0 - dist / denom, 4) if denom else 1.0


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────

def main(benchmark_dir: Path) -> None:
    raw_dir = benchmark_dir / "raw_text"
    raw_dir.mkdir(exist_ok=True)
    csv_path = benchmark_dir / "per_doc_per_model.csv"

    # load existing CSV
    rows: list[dict] = []
    with open(csv_path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    print(f"Processing {len(DOCS)} documents with DeepDoctection (HTML table extraction)")

    teds_results: dict[str, float | str] = {}

    for stem in DOCS:
        pdf_path = DATA_DIR / f"{stem}.pdf"
        if not pdf_path.exists():
            print(f"  SKIP {stem} — PDF not found")
            continue

        gt_path = GT_DIR / stem / "full_text.txt"
        gt_text  = gt_path.read_text(encoding="utf-8") if gt_path.exists() else ""
        gt_tables = _TABLE_RE.findall(gt_text)

        print(f"\n[{stem}]  GT tables: {len(gt_tables)}")
        t0 = time.time()
        pred_html_concat = run_deepdoc(pdf_path, MAX_PAGES)
        elapsed = round(time.time() - t0, 1)

        # save raw HTML output
        out_file = raw_dir / f"{stem}__DeepDoctection_HTML.txt"
        out_file.write_text(pred_html_concat, encoding="utf-8")
        print(f"  elapsed: {elapsed}s — saved to {out_file.name}")

        pred_tables = _TABLE_RE.findall(pred_html_concat)
        print(f"  pred tables extracted: {len(pred_tables)} | GT tables: {len(gt_tables)}")

        if pred_tables and gt_tables:
            pairs  = list(zip(pred_tables, gt_tables))
            scores = [teds_score(p, g) for p, g in pairs]
            teds   = round(sum(scores) / len(scores), 4)
            print(f"  TEDS over {len(pairs)} pairs = {teds}")
        else:
            teds = "N/A"
            print(f"  TEDS = N/A (no table pairs)")

        teds_results[stem] = teds

    # update CSV
    updated = 0
    for row in rows:
        if row["model"] == "DeepDoctection" and row["document"] in teds_results:
            row["TEDS"] = teds_results[row["document"]]
            updated += 1

    fieldnames = list(rows[0].keys()) if rows else []
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    print(f"\nUpdated {updated} DeepDoctection TEDS entries in {csv_path}")
    print("\nSummary:")
    for stem, score in teds_results.items():
        print(f"  {stem:<60}  TEDS = {score}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--benchmark", required=True)
    args = ap.parse_args()
    main(Path(args.benchmark))
