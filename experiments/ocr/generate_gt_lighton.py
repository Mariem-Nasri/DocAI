#!/usr/bin/env python3
"""
Generate ground-truth with LightOnOCR-2-1B on all scanned PDFs.
Saves per-doc GT to data/gt/<stem>/  including per-page .txt files.
Run this ONCE — results are cached, already-done docs are skipped.
"""

import json
import sys
import time
from pathlib import Path

# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #

BASE = Path(__file__).parent.parent.parent
MAX_PAGES = 20   # cap large documents

SCANNED_DOCS = [
    BASE / "data/output/scanned_Test2.pdf",
    BASE / "data/output/scanned_exhibit1.pdf",
    BASE / "data/output/scanned_exhibit4.52.pdf",
    BASE / "data/output/scanned_exhibit10.1.pdf",
    BASE / "data/output/scanned_2019-exposure-amount-derivative-contracts-3064-ae80-staff-003-03.pdf",
    BASE / "data/output/scanned_EX-10.59.pdf",
]

GT_DIR = BASE / "data/gt"

# --------------------------------------------------------------------------- #
# LightOn setup (lazy singleton)
# --------------------------------------------------------------------------- #

sys.path.insert(0, str(BASE / "archive"))
from lighton_runner import _load_model, _ocr_image, _pdf_to_images  # noqa: E402

# --------------------------------------------------------------------------- #
# Per-doc GT generation
# --------------------------------------------------------------------------- #

def generate_gt_for(pdf_path: Path) -> dict:
    stem = pdf_path.stem
    out_dir = GT_DIR / stem
    done_flag = out_dir / "done.json"

    if done_flag.exists():
        print(f"[SKIP] {stem}  (already done — delete {done_flag} to redo)")
        return json.loads(done_flag.read_text())

    if not pdf_path.exists():
        print(f"[SKIP] {stem}  (file not found: {pdf_path})")
        return {"error": "not found"}

    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"\n{'='*60}")
    print(f"Processing: {stem}")
    print(f"{'='*60}")

    images = _pdf_to_images(str(pdf_path), dpi=150)
    total_pages = len(images)
    n = min(total_pages, MAX_PAGES)
    print(f"  {total_pages} pages in doc, processing {n}")

    pages_meta = []
    all_parts = []
    t_doc_start = time.time()
    sep = "=" * 30

    for i, img in enumerate(images[:n], start=1):
        page_out = out_dir / f"page_{i:03d}.txt"
        if page_out.exists():
            text = page_out.read_text(encoding="utf-8")
            print(f"  page {i}/{n}: cached ({len(text)} chars)")
        else:
            print(f"  page {i}/{n}: running LightOn ...", end="", flush=True)
            t0 = time.time()
            text = _ocr_image(img)
            elapsed = time.time() - t0
            page_out.write_text(text, encoding="utf-8")
            print(f" done in {elapsed:.1f}s  ({len(text)} chars)")

        img.close()
        all_parts.append(f"{sep}\nPAGE {i}\n{sep}\n{text}")
        pages_meta.append({"page": i, "chars": len(text)})

    full_text = "\n\n".join(all_parts)
    (out_dir / "full_text.txt").write_text(full_text, encoding="utf-8")

    doc_elapsed = time.time() - t_doc_start
    meta = {
        "stem": stem,
        "pdf": str(pdf_path),
        "pages_in_doc": total_pages,
        "pages_processed": n,
        "total_chars": sum(p["chars"] for p in pages_meta),
        "total_seconds": round(doc_elapsed, 1),
        "avg_seconds_per_page": round(doc_elapsed / n, 1),
        "pages": pages_meta,
    }
    done_flag.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"  -> GT saved: {out_dir}/  ({doc_elapsed:.1f}s total, {doc_elapsed/n:.1f}s/page avg)")
    return meta


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #

def main():
    GT_DIR.mkdir(parents=True, exist_ok=True)

    print("[lighton-gt] Loading model ...")
    _load_model()
    print("[lighton-gt] Model ready.\n")

    summary = {}
    t_total = time.time()

    for pdf in SCANNED_DOCS:
        meta = generate_gt_for(pdf)
        summary[pdf.stem] = meta

    (GT_DIR / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    elapsed = time.time() - t_total
    print(f"\n[lighton-gt] All done in {elapsed/60:.1f} min")
    print(f"[lighton-gt] GT index: {GT_DIR}/summary.json")

    print("\nSummary:")
    for stem, m in summary.items():
        if "error" in m:
            print(f"  {stem}: ERROR")
        else:
            print(f"  {stem}: {m['pages_processed']}p, {m['total_chars']} chars, {m['avg_seconds_per_page']}s/page")


if __name__ == "__main__":
    import os
    os.chdir(BASE)
    main()
