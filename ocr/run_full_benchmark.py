#!/usr/bin/env python3
"""
Full OCR benchmark — runs Tesseract, TrOCR, DocTR, DeepDoctection, GLM-OCR
on all scanned PDFs and computes CER / WER against the LightOn GT.

Prerequisites:
  - Run generate_gt_lighton.py first to produce data/gt/
  - All model packages installed in the venv

Results are saved to data/benchmark_results/full_benchmark_<timestamp>/
  per_doc_per_model.csv   — raw per-document scores
  summary.csv             — aggregated per-model averages
  summary.json            — machine-readable version
"""

from __future__ import annotations

import csv
import gc
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import torch

BASE = Path(__file__).parent.parent
sys.path.insert(0, str(BASE))
sys.path.insert(0, str(BASE / "archive"))
os.chdir(BASE)

MAX_PAGES = 20
DPI = 150

SCANNED_DOCS = [
    BASE / "data/output/scanned_Test2.pdf",
    BASE / "data/output/scanned_exhibit1.pdf",
    BASE / "data/output/scanned_exhibit4.52.pdf",
    BASE / "data/output/scanned_exhibit10.1.pdf",
    BASE / "data/output/scanned_2019-exposure-amount-derivative-contracts-3064-ae80-staff-003-03.pdf",
    # scanned_EX-10.59.pdf excluded (132p/111MB — OOMs during rendering)
]
GT_DIR = BASE / "data/gt"

# ─────────────────────────────────────────────────────────────────────────────
# Metrics
# ─────────────────────────────────────────────────────────────────────────────

def compute_metrics(hypothesis: str, reference: str) -> tuple[float, float, float]:
    """Returns (CER%, WER%, TER%). All -1.0 on failure."""
    from jiwer import cer as _cer, wer as _wer
    from sacrebleu.metrics import TER as _TER
    if not reference.strip():
        return 0.0, 0.0, 0.0
    try:
        c = round(_cer(reference, hypothesis) * 100, 2)
        w = round(_wer(reference, hypothesis) * 100, 2)
        ter_score = _TER()
        t = round(ter_score.corpus_score([hypothesis], [[reference]]).score, 2)
        return c, w, t
    except Exception:
        return -1.0, -1.0, -1.0


def load_gt(stem: str) -> str | None:
    full = GT_DIR / stem / "full_text.txt"
    if full.exists():
        return full.read_text(encoding="utf-8")
    return None


# ─────────────────────────────────────────────────────────────────────────────
# PDF → images helper (shared)
# ─────────────────────────────────────────────────────────────────────────────

def pdf_to_pil_images(pdf_path: Path, n: int) -> list:
    import pypdfium2 as pdfium
    scale = DPI / 72.0
    pdf = pdfium.PdfDocument(str(pdf_path))
    images = []
    try:
        for page in pdf:
            if len(images) >= n:
                break
            bm = page.render(scale=scale, rotation=0)
            images.append(bm.to_pil().convert("RGB"))
            page.close()
    finally:
        pdf.close()
    return images


def page_count(pdf_path: Path) -> int:
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(str(pdf_path))
    n = len(pdf)
    pdf.close()
    return n


# ─────────────────────────────────────────────────────────────────────────────
# Model runners — each returns (text, seconds)
# ─────────────────────────────────────────────────────────────────────────────

# ── Tesseract ─────────────────────────────────────────────────────────────────
def run_tesseract(pdf_path: Path, n: int) -> tuple[str, float]:
    import pytesseract
    images = pdf_to_pil_images(pdf_path, n)
    parts, t0 = [], time.time()
    sep = "=" * 30
    for i, img in enumerate(images, 1):
        text = pytesseract.image_to_string(img, lang="fra+eng",
                                           config="--oem 3 --psm 6")
        parts.append(f"{sep}\nPAGE {i}\n{sep}\n{text}")
        img.close()
    return "\n\n".join(parts), time.time() - t0


# ── TrOCR ─────────────────────────────────────────────────────────────────────
_trocr_model = None
_trocr_processor = None

def run_trocr(pdf_path: Path, n: int) -> tuple[str, float]:
    global _trocr_model, _trocr_processor
    if _trocr_model is None:
        from transformers import TrOCRProcessor, VisionEncoderDecoderModel
        print("  [TrOCR] loading model ...", flush=True)
        _trocr_processor = TrOCRProcessor.from_pretrained("microsoft/trocr-base-printed")
        _trocr_model = VisionEncoderDecoderModel.from_pretrained("microsoft/trocr-base-printed")
        device = "cuda" if torch.cuda.is_available() else "cpu"
        _trocr_model = _trocr_model.to(device)
        _trocr_model.eval()

    device = next(_trocr_model.parameters()).device
    images = pdf_to_pil_images(pdf_path, n)
    parts, t0 = [], time.time()
    sep = "=" * 30
    for i, img in enumerate(images, 1):
        pixel_values = _trocr_processor(img, return_tensors="pt").pixel_values.to(device)
        with torch.no_grad():
            generated_ids = _trocr_model.generate(pixel_values)
        text = _trocr_processor.batch_decode(generated_ids, skip_special_tokens=True)[0]
        parts.append(f"{sep}\nPAGE {i}\n{sep}\n{text}")
        img.close()
    return "\n\n".join(parts), time.time() - t0


def unload_trocr():
    global _trocr_model, _trocr_processor
    _trocr_model = _trocr_processor = None
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


# ── DocTR ──────────────────────────────────────────────────────────────────────
_doctr_model = None

def run_doctr(pdf_path: Path, n: int) -> tuple[str, float]:
    global _doctr_model
    if _doctr_model is None:
        from doctr.models import ocr_predictor
        print("  [DocTR] loading model ...", flush=True)
        _doctr_model = ocr_predictor(det_arch="db_resnet50",
                                     reco_arch="crnn_vgg16_bn",
                                     pretrained=True)
    from doctr.io import DocumentFile
    import io

    images = pdf_to_pil_images(pdf_path, n)
    t0 = time.time()
    sep = "=" * 30
    parts = []
    for i, img in enumerate(images, 1):
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        doc = DocumentFile.from_images([buf.getvalue()])
        result = _doctr_model(doc)
        lines = []
        for page in result.pages:
            for block in page.blocks:
                for line in block.lines:
                    lines.append(" ".join(w.value for w in line.words))
        parts.append(f"{sep}\nPAGE {i}\n{sep}\n" + "\n".join(lines))
        img.close()
    return "\n\n".join(parts), time.time() - t0


def unload_doctr():
    global _doctr_model
    _doctr_model = None
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


# ── DeepDoctection ────────────────────────────────────────────────────────────
_dd_analyzer = None

def run_deepdoctection(pdf_path: Path, n: int) -> tuple[str, float]:
    global _dd_analyzer
    import deepdoctection as dd
    import io

    if _dd_analyzer is None:
        print("  [DeepDoctection] loading analyzer ...", flush=True)
        _dd_analyzer = dd.get_dd_analyzer()

    images = pdf_to_pil_images(pdf_path, n)
    parts, t0 = [], time.time()
    sep = "=" * 30
    for i, img in enumerate(images, 1):
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        img_bytes = buf.getvalue()
        fake_path = f"/tmp/benchmark_page_{i:03d}.png"
        df = _dd_analyzer.analyze(path=fake_path, bytes=img_bytes)
        df.reset_state()
        page_text = ""
        for dp in df:
            page_text = dp.text or ""
            break
        parts.append(f"{sep}\nPAGE {i}\n{sep}\n{page_text}")
        img.close()
    return "\n\n".join(parts), time.time() - t0


def unload_deepdoctection():
    global _dd_analyzer
    _dd_analyzer = None
    gc.collect()
    try:
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass  # CUDA context may be in error state; ignore


# ── GLM-OCR via API key ───────────────────────────────────────────────────────
def run_glmocr(pdf_path: Path, n: int) -> tuple[str, float]:
    from glm_ocr import _pdf_to_b64_images, _ocr_page
    from concurrent.futures import ThreadPoolExecutor, as_completed

    print("  [GLM-OCR] rendering pages ...", flush=True)
    b64_pages, page_sizes = _pdf_to_b64_images(str(pdf_path), dpi=150)
    b64_pages = b64_pages[:n]
    page_sizes = page_sizes[:n]

    def _ocr_with_retry(b64, idx, size, retries=3):
        for attempt in range(retries):
            try:
                return _ocr_page(b64, idx + 1, size)
            except Exception as e:
                if attempt < retries - 1:
                    print(f"    [GLM-OCR] page {idx+1} attempt {attempt+1} failed ({e}), retrying...", flush=True)
                    time.sleep(5)
                else:
                    raise

    t0 = time.time()
    results = [None] * len(b64_pages)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = {
            pool.submit(_ocr_with_retry, b64, i, page_sizes[i]): i
            for i, b64 in enumerate(b64_pages)
        }
        for future in as_completed(futures):
            idx = futures[future]
            results[idx] = future.result()

    sep = "=" * 30
    parts = [f"{sep}\nPAGE {r.page_index}\n{sep}\n{r.text}" for r in results]
    return "\n\n".join(parts), time.time() - t0


# ─────────────────────────────────────────────────────────────────────────────
# Benchmark runner
# ─────────────────────────────────────────────────────────────────────────────

MODELS = {
    "Tesseract":       run_tesseract,
    "TrOCR":           run_trocr,
    "DocTR":           run_doctr,
    "DeepDoctection":  run_deepdoctection,
    "GLM-OCR (API)":   run_glmocr,
}

UNLOADERS = {
    "TrOCR":          unload_trocr,
    "DocTR":           unload_doctr,
    "DeepDoctection":  unload_deepdoctection,
}


def _load_existing_rows(csv_path: Path) -> tuple[list[dict], set[tuple]]:
    """Load already-completed rows and return (rows, done_keys) for resume."""
    rows, done = [], set()
    if not csv_path.exists():
        return rows, done
    with open(csv_path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            r.setdefault("TEDS", "N/A")
            rows.append(r)
            done.add((r["document"], r["model"]))
    return rows, done


def run_benchmark(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    text_dir = out_dir / "raw_text"
    text_dir.mkdir(exist_ok=True)

    csv_path = out_dir / "per_doc_per_model.csv"
    rows, done = _load_existing_rows(csv_path)
    if done:
        print(f"[RESUME] Skipping {len(done)} already-completed model×doc pairs.")

    for pdf in SCANNED_DOCS:
        if not pdf.exists():
            print(f"\n[SKIP] {pdf.name}  (not found)")
            continue

        stem = pdf.stem
        total_pages = page_count(pdf)
        n = min(total_pages, MAX_PAGES)
        gt_text = load_gt(stem)

        print(f"\n{'='*60}")
        print(f"Document: {stem}  ({total_pages}p total, testing {n}p)")
        print(f"GT available: {'yes' if gt_text else 'NO'}")
        print(f"{'='*60}")

        for model_name, runner in MODELS.items():
            if (stem, model_name) in done:
                print(f"\n  [{model_name}] SKIP (already done)")
                continue

            print(f"\n  [{model_name}]", flush=True)
            t0 = time.time()
            try:
                text, elapsed = runner(pdf, n)
                status = "success"
                error = ""
            except Exception as e:
                print(f"    ERROR: {e}")
                text, elapsed, status, error = "", time.time() - t0, "failed", str(e)[:200]

            # Save raw text for TEDS post-processing
            if text:
                safe_model = model_name.replace(" ", "_").replace("/", "-").replace("(", "").replace(")", "")
                (text_dir / f"{stem}__{safe_model}.txt").write_text(text, encoding="utf-8")

            chars = len(text.strip())
            avg_speed = round(elapsed / n, 2) if n > 0 else 0

            cer, wer, ter = (-1, -1, -1)
            if gt_text and text:
                cer, wer, ter = compute_metrics(text, gt_text)

            row = {
                "document":   stem,
                "pages":      n,
                "model":      model_name,
                "status":     status,
                "total_s":    round(elapsed, 2),
                "avg_s_page": avg_speed,
                "chars":      chars,
                "CER_%":      cer,
                "WER_%":      wer,
                "TER_%":      ter,
                "TEDS":       "N/A",
                "error":      error,
            }
            rows.append(row)
            done.add((stem, model_name))

            msg = f"    {status} | {elapsed:.1f}s total | {avg_speed}s/page | {chars} chars"
            if cer >= 0:
                msg += f" | CER={cer}%  WER={wer}%  TER={ter}%"
            print(msg)

            _write_csv(rows, csv_path)

            if model_name in UNLOADERS:
                UNLOADERS[model_name]()

    _write_csv(rows, csv_path)
    _write_summary(rows, out_dir)
    print(f"\n\nResults saved to: {out_dir}/")


FIELDNAMES = ["document","pages","model","status","total_s","avg_s_page",
              "chars","CER_%","WER_%","TER_%","TEDS","error"]

def _write_csv(rows: list[dict], path: Path) -> None:
    if not rows:
        return
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            row.setdefault("TEDS", "N/A")
            writer.writerow(row)


def _write_summary(rows: list[dict], out_dir: Path) -> None:
    from collections import defaultdict

    model_stats: dict[str, dict] = defaultdict(lambda: {
        "docs": 0, "success": 0, "total_s": 0.0,
        "total_pages": 0, "total_chars": 0,
        "cer_vals": [], "wer_vals": [], "ter_vals": [],
    })

    def _f(val):
        try: return float(val)
        except (TypeError, ValueError): return -1.0

    for r in rows:
        m = r["model"]
        model_stats[m]["docs"] += 1
        if r["status"] == "success":
            model_stats[m]["success"] += 1
        model_stats[m]["total_s"] += _f(r["total_s"])
        model_stats[m]["total_pages"] += int(r["pages"])
        model_stats[m]["total_chars"] += int(r["chars"])
        if _f(r["CER_%"]) >= 0:
            model_stats[m]["cer_vals"].append(_f(r["CER_%"]))
        if _f(r["WER_%"]) >= 0:
            model_stats[m]["wer_vals"].append(_f(r["WER_%"]))
        if _f(r["TER_%"]) >= 0:
            model_stats[m]["ter_vals"].append(_f(r["TER_%"]))

    summary_rows = []
    for model, s in model_stats.items():
        avg_speed = round(s["total_s"] / s["total_pages"], 2) if s["total_pages"] else 0
        avg_cer = round(sum(s["cer_vals"]) / len(s["cer_vals"]), 2) if s["cer_vals"] else "N/A"
        avg_wer = round(sum(s["wer_vals"]) / len(s["wer_vals"]), 2) if s["wer_vals"] else "N/A"
        avg_ter = round(sum(s["ter_vals"]) / len(s["ter_vals"]), 2) if s["ter_vals"] else "N/A"
        summary_rows.append({
            "model":          model,
            "docs_tested":    s["docs"],
            "docs_success":   s["success"],
            "avg_s_page":     avg_speed,
            "avg_CER_%":      avg_cer,
            "avg_WER_%":      avg_wer,
            "avg_TER_%":      avg_ter,
            "total_chars":    s["total_chars"],
        })

    _write_csv(summary_rows, out_dir / "summary.csv")
    (out_dir / "summary.json").write_text(
        json.dumps({"generated": datetime.now().isoformat(), "models": summary_rows}, indent=2),
        encoding="utf-8"
    )

    print("\n" + "="*72)
    print("SUMMARY")
    print("="*72)
    header = f"{'Model':<22} {'s/page':>8} {'CER%':>8} {'WER%':>8} {'TER%':>8} {'OK':>6}"
    print(header)
    print("-" * 72)
    for r in summary_rows:
        cer_s = f"{r['avg_CER_%']}" if r["avg_CER_%"] != "N/A" else "N/A"
        wer_s = f"{r['avg_WER_%']}" if r["avg_WER_%"] != "N/A" else "N/A"
        ter_s = f"{r['avg_TER_%']}" if r["avg_TER_%"] != "N/A" else "N/A"
        print(f"{r['model']:<22} {r['avg_s_page']:>8.2f} {cer_s:>8} {wer_s:>8} {ter_s:>8} "
              f"{r['docs_success']}/{r['docs_tested']:>2}")


# ─────────────────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None,
                    help="Existing benchmark dir to resume, or omit to start new")
    args = ap.parse_args()

    if args.out:
        out_dir = Path(args.out)
    else:
        # Auto-resume: pick the most recent incomplete run (no summary.csv yet)
        results_root = BASE / "data/benchmark_results"
        candidates = sorted(results_root.glob("full_benchmark_*"), reverse=True)
        out_dir = next(
            (d for d in candidates if (d / "per_doc_per_model.csv").exists()
             and not (d / "summary.csv").exists()),
            None
        )
        if out_dir:
            print(f"[RESUME] Continuing: {out_dir}")
        else:
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            out_dir = results_root / f"full_benchmark_{ts}"
            print(f"[NEW] Output: {out_dir}")

    run_benchmark(out_dir)
