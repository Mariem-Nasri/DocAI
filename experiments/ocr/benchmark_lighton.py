#!/usr/bin/env python3
"""
Benchmark LightOn OCR 2.1B on the same corpus used in the full benchmark.

Because LightOn OCR was used to GENERATE the ground truth, CER/WER/TER against
its own output are trivially ~0% and are reported as reference values only.
The meaningful metrics here are:
  - Speed (s/page)       — real measured inference time
  - TEDS                 — table-structure fidelity against the stored GT HTML

Usage:
    python experiments/ocr/benchmark_lighton.py \
        --benchmark experiments/benchmark_results/full_benchmark_20260607_141118
"""

from __future__ import annotations

import csv
import io
import re
import sys
import time
from pathlib import Path

import pypdfium2

BASE      = Path(__file__).parent.parent.parent
GT_DIR    = BASE / "data" / "gt"
DATA_DIR  = BASE / "data" / "output"
MAX_PAGES = 20

sys.path.insert(0, str(BASE))
sys.path.insert(0, str(BASE / "archive"))

_TABLE_RE = re.compile(r"<table[^>]*>.*?</table>", re.DOTALL | re.IGNORECASE)

DOCS = [
    "scanned_Test2",
    "scanned_exhibit1",
    "scanned_exhibit4.52",
    "scanned_exhibit10.1",
    "scanned_2019-exposure-amount-derivative-contracts-3064-ae80-staff-003-03",
]

FIELDNAMES = [
    "document", "pages", "model", "status",
    "total_s", "avg_s_page", "chars",
    "CER_%", "WER_%", "TER_%", "TEDS", "note", "error",
]


# ─────────────────────────────────────────────────────────────────────────────
# LightOn inference
# ─────────────────────────────────────────────────────────────────────────────

def run_lighton(pdf_path: Path, n: int) -> tuple[str, float]:
    """Returns (full_text, elapsed_seconds)."""
    from lighton_runner import _load_model, _ocr_image

    _load_model()

    doc    = pypdfium2.PdfDocument(str(pdf_path))
    pages  = min(n, len(doc))
    texts  = []
    t0     = time.time()

    for i in range(pages):
        bmp = doc[i].render(scale=150 / 72)
        img = bmp.to_pil()
        text = _ocr_image(img)
        texts.append(text)
        print(f"    page {i+1}/{pages} — {len(text)} chars")

    elapsed = round(time.time() - t0, 2)
    return "\n".join(texts), elapsed


# ─────────────────────────────────────────────────────────────────────────────
# Metrics
# ─────────────────────────────────────────────────────────────────────────────

def compute_text_metrics(hypothesis: str, reference: str):
    from jiwer import cer as _cer, wer as _wer
    from sacrebleu.metrics import TER as _TER
    if not reference.strip():
        return 0.0, 0.0, 0.0
    c = round(_cer(reference, hypothesis) * 100, 2)
    w = round(_wer(reference, hypothesis) * 100, 2)
    t = round(_TER().corpus_score([hypothesis], [[reference]]).score, 2)
    return c, w, t


def html_to_tree(html: str):
    from apted.helpers import Tree
    from bs4 import BeautifulSoup

    soup  = BeautifulSoup(html, "lxml")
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
    return 0 if node is None else 1 + sum(tree_size(c) for c in (node.children or []))


def teds_score(pred_html: str, gt_html: str) -> float:
    from apted import APTED
    pt    = html_to_tree(pred_html)
    gt    = html_to_tree(gt_html)
    dist  = APTED(pt, gt).compute_edit_distance()
    denom = max(tree_size(pt), tree_size(gt))
    return round(1.0 - dist / denom, 4) if denom else 1.0


# ─────────────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────────────

def main(benchmark_dir: Path) -> None:
    raw_dir  = benchmark_dir / "raw_text"
    csv_path = benchmark_dir / "per_doc_per_model.csv"
    raw_dir.mkdir(exist_ok=True)

    # load existing CSV
    existing_rows: list[dict] = []
    if csv_path.exists():
        with open(csv_path, newline="", encoding="utf-8") as f:
            existing_rows = list(csv.DictReader(f))

    # check which docs already done
    done = {r["document"] for r in existing_rows if r.get("model") == "LightOn OCR"}

    new_rows: list[dict] = []

    for stem in DOCS:
        if stem in done:
            print(f"[{stem}]  SKIP (already benchmarked)")
            continue

        pdf_path = DATA_DIR / f"{stem}.pdf"
        if not pdf_path.exists():
            print(f"[{stem}]  SKIP — PDF not found")
            continue

        gt_full_path = GT_DIR / stem / "full_text.txt"
        gt_text = gt_full_path.read_text(encoding="utf-8") if gt_full_path.exists() else ""
        gt_tables = _TABLE_RE.findall(gt_text)

        print(f"\n[{stem}]  GT tables: {len(gt_tables)}")

        try:
            pred_text, elapsed = run_lighton(pdf_path, MAX_PAGES)
        except Exception as e:
            print(f"  ERROR: {e}")
            new_rows.append({
                "document": stem, "pages": 0, "model": "LightOn OCR",
                "status": "failed", "total_s": 0, "avg_s_page": 0,
                "chars": 0, "CER_%": "", "WER_%": "", "TER_%": "",
                "TEDS": "N/A",
                "note": "GT generator — text metrics trivially ~0",
                "error": str(e),
            })
            continue

        # save raw text
        out_file = raw_dir / f"{stem}__LightOn_OCR.txt"
        out_file.write_text(pred_text, encoding="utf-8")

        # count pages actually processed
        doc    = pypdfium2.PdfDocument(str(pdf_path))
        n_pages = min(MAX_PAGES, len(doc))
        avg_s   = round(elapsed / n_pages, 2)

        # text metrics — trivially ~0 because LightOn IS the GT generator
        cer, wer, ter = compute_text_metrics(pred_text, gt_text)

        # TEDS — compare predicted HTML tables against stored GT HTML tables
        pred_tables = _TABLE_RE.findall(pred_text)
        print(f"  elapsed: {elapsed}s  ({avg_s}s/page) | pred tables: {len(pred_tables)} | GT tables: {len(gt_tables)}")

        if pred_tables and gt_tables:
            pairs  = list(zip(pred_tables, gt_tables))
            scores = [teds_score(p, g) for p, g in pairs]
            teds   = round(sum(scores) / len(scores), 4)
            print(f"  TEDS over {len(pairs)} pairs = {teds}")
        else:
            teds = "N/A"
            print(f"  TEDS = N/A")

        new_rows.append({
            "document":   stem,
            "pages":      n_pages,
            "model":      "LightOn OCR",
            "status":     "success",
            "total_s":    elapsed,
            "avg_s_page": avg_s,
            "chars":      len(pred_text),
            "CER_%":      cer,
            "WER_%":      wer,
            "TER_%":      ter,
            "TEDS":       teds,
            "note":       "GT generator — text metrics trivially ~0",
            "error":      "",
        })

    if not new_rows:
        print("\nNothing new to write.")
        return

    # merge and write back
    all_rows = existing_rows + new_rows

    # ensure all rows have TEDS and note fields
    for r in all_rows:
        r.setdefault("TEDS", "N/A")
        r.setdefault("note", "")

    # determine fieldnames from union of all keys
    fieldnames = list(dict.fromkeys(
        list(existing_rows[0].keys()) + ["note"] if existing_rows else FIELDNAMES
    ))

    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(all_rows)

    print(f"\nWrote {len(new_rows)} new LightOn OCR rows to {csv_path}")

    print("\n── LightOn OCR Summary ─────────────────────────────────")
    print(f"{'Document':<55} {'s/p':>6}  {'TEDS':>6}  {'note'}")
    for r in new_rows:
        print(f"  {r['document']:<53} {r['avg_s_page']:>6}  {str(r['TEDS']):>6}  {r['note']}")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--benchmark", required=True)
    args = ap.parse_args()
    main(Path(args.benchmark))
