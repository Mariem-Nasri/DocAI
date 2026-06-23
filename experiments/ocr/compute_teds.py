#!/usr/bin/env python3
"""
TEDS (Tree Edit Distance Similarity) post-processing.
Reads raw text outputs saved by run_full_benchmark.py, extracts HTML
tables, and computes TEDS vs the LightOn GT.

Only meaningful for models that produce HTML <table> markup in output:
  - GLM-OCR (API)       — API returns HTML tables directly
  - DeepDoctection      — USE_TABLE_REFINEMENT=True gives cell structure → converted to HTML
  - YOLOv11+TATR+DocTR  — hybrid pipeline emits <table> blocks per page

Models excluded from TEDS (no HTML table output):
  - DocTR / Tesseract — plain text
  - GOT-OCR 2.0 — plain text (ocr_type="ocr" mode)

Usage:
  python experiments/ocr/compute_teds.py --benchmark experiments/benchmark_results/full_benchmark_20260607_141118
"""

from __future__ import annotations

import argparse
import csv
import re
from collections import defaultdict
from pathlib import Path

BASE = Path(__file__).parent.parent.parent

# ─────────────────────────────────────────────────────────────────────────────
# HTML table extractor  (works for both LightOn GT and GLM-OCR output)
# ─────────────────────────────────────────────────────────────────────────────

_TABLE_RE = re.compile(r"<table[^>]*>.*?</table>", re.DOTALL | re.IGNORECASE)


def extract_html_tables(text: str) -> list[str]:
    """Return all <table>…</table> blocks found in text."""
    return _TABLE_RE.findall(text)


# ─────────────────────────────────────────────────────────────────────────────
# TEDS implementation using apted
# ─────────────────────────────────────────────────────────────────────────────

def html_to_tree(html: str):
    """Convert an HTML table string to an apted Tree node."""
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


def teds_score(pred_html: str, gt_html: str) -> float:
    """Compute TEDS between two HTML table strings. Returns 0–1."""
    from apted import APTED

    pred_tree = html_to_tree(pred_html)
    gt_tree   = html_to_tree(gt_html)

    apted = APTED(pred_tree, gt_tree)
    dist = apted.compute_edit_distance()
    size_pred = _tree_size(pred_tree)
    size_gt   = _tree_size(gt_tree)
    denom = max(size_pred, size_gt)
    if denom == 0:
        return 1.0
    return round(1.0 - dist / denom, 4)


def _tree_size(node) -> int:
    if node is None:
        return 0
    return 1 + sum(_tree_size(c) for c in (node.children or []))


# ─────────────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────────────

# Models that emit HTML <table> markup and can be scored with TEDS
TEDS_MODELS = {"GLM-OCR (API)", "DeepDoctection", "YOLOv11+TATR+DocTR"}
GT_DIR = BASE / "data/gt"


def compute_teds_for_benchmark(benchmark_dir: Path) -> None:
    text_dir = benchmark_dir / "raw_text"
    csv_path = benchmark_dir / "per_doc_per_model.csv"

    if not csv_path.exists():
        print(f"ERROR: {csv_path} not found")
        return

    rows = []
    with open(csv_path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    print(f"Loaded {len(rows)} rows from {csv_path}")

    # Build GT table index per doc
    gt_tables: dict[str, list[str]] = {}
    for doc_dir in GT_DIR.iterdir():
        full_gt = doc_dir / "full_text.txt"
        if full_gt.exists():
            tables = extract_html_tables(full_gt.read_text(encoding="utf-8"))
            gt_tables[doc_dir.name] = tables
            print(f"  GT {doc_dir.name}: {len(tables)} tables found")

    # Compute TEDS per row
    teds_by_model_doc: dict[tuple, float] = {}

    for txt_file in sorted(text_dir.glob("*.txt")):
        # filename pattern: <stem>__<Model_Name>.txt
        parts = txt_file.stem.split("__", 1)
        if len(parts) != 2:
            continue
        doc_stem, model_safe = parts
        # Reverse the safe name to original model name
        model_name = model_safe.replace("_", " ").replace("-", "/")
        # Try exact match first, then partial
        matched_model = None
        for m in TEDS_MODELS:
            safe = m.replace(" ", "_").replace("/", "-").replace("(", "").replace(")", "")
            if model_safe == safe:
                matched_model = m
                break
        if matched_model is None:
            continue

        pred_text = txt_file.read_text(encoding="utf-8")
        pred_tables = extract_html_tables(pred_text)
        gt_tbls = gt_tables.get(doc_stem, [])

        if not pred_tables or not gt_tbls:
            score = "N/A"
            print(f"  {doc_stem} / {matched_model}: pred={len(pred_tables)} tables, GT={len(gt_tbls)} → N/A")
        else:
            # Pair predicted tables with GT tables (zip by order)
            pairs = list(zip(pred_tables, gt_tbls))
            scores = [teds_score(p, g) for p, g in pairs]
            score = round(sum(scores) / len(scores), 4)
            print(f"  {doc_stem} / {matched_model}: {len(pairs)} table pairs → avg TEDS={score}")

        teds_by_model_doc[(doc_stem, matched_model)] = score

    # Update rows
    updated = 0
    for row in rows:
        key = (row["document"], row["model"])
        if key in teds_by_model_doc:
            row["TEDS"] = teds_by_model_doc[key]
            updated += 1

    # Write back
    if rows:
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
        print(f"\nUpdated {updated} TEDS scores in {csv_path}")

    # Print summary table
    print("\n" + "=" * 55)
    print("TEDS SUMMARY (table-capable models)")
    print("=" * 55)
    by_model: dict[str, list] = defaultdict(list)
    for (doc, model), score in teds_by_model_doc.items():
        if score != "N/A":
            by_model[model].append(score)
    for model, scores in by_model.items():
        avg = round(sum(scores) / len(scores), 4) if scores else "N/A"
        print(f"  {model:<22}  avg TEDS = {avg}  (over {len(scores)} docs)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--benchmark", required=True, help="Path to benchmark output directory")
    args = ap.parse_args()
    compute_teds_for_benchmark(Path(args.benchmark))
