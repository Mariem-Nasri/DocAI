#!/usr/bin/env python3
"""
lighton_runner.py
─────────────────────────────────────────────────────────────────────────────
OCR runner using LightOnOCR-2-1B via Ollama.

Setup:
  ollama pull Maternion/LightOnOCR-2

Speed vs GLM-OCR:
  - 1B params (similar to GLM-OCR 891M)
  - Higher recommended DPI (150 vs 60) → larger images → slightly slower per page
  - But reportedly better on dense/scanned documents
─────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import base64
import io
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import json

import re

import requests
from pdf2image import convert_from_path
from PIL import Image
from tqdm import tqdm


# ── HTML table → ASCII pipe table converter ───────────────────────────────────

_HTML_ENTITIES = {
    "&lt;": "<", "&gt;": ">", "&amp;": "&", "&nbsp;": " ",
    "&quot;": '"', "&#39;": "'", "&le;": "≤", "&ge;": "≥",
    "&#60;": "<", "&#62;": ">",
}

def _decode_entities(text: str) -> str:
    for entity, char in _HTML_ENTITIES.items():
        text = text.replace(entity, char)
    return text

def _cell_text(html: str) -> str:
    """Extract clean text from a table cell's inner HTML."""
    html = re.sub(r"<br\s*/?>", " / ", html, flags=re.IGNORECASE)  # <br> → separator
    html = re.sub(r"<[^>]+>", " ", html)
    html = _decode_entities(html)
    return re.sub(r"\s+", " ", html).strip()

def _html_table_to_ascii(match: re.Match) -> str:
    """Convert a single <table>…</table> block to a markdown pipe table."""
    html = match.group(0)
    rows = []
    for row_m in re.finditer(r"<tr[^>]*>(.*?)</tr>", html, re.DOTALL | re.IGNORECASE):
        cells = re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row_m.group(1), re.DOTALL | re.IGNORECASE)
        rows.append([_cell_text(c) for c in cells])
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    lines = []
    for i, row in enumerate(rows):
        lines.append("| " + " | ".join(row) + " |")
        if i == 0:
            lines.append("|" + "|".join(["---"] * width) + "|")
    return "\n".join(lines)


def clean_ocr_text(text: str) -> str:
    """Convert HTML tables to ASCII pipes, decode entities, strip remaining tags."""
    text = re.sub(r"<table[^>]*>.*?</table>", _html_table_to_ascii, text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = _decode_entities(text)
    return text.strip()


# ── Page cache helpers (self-contained, no glmocr_runner dependency) ──────────

def _cache_file(cache_dir: Path, page_idx: int) -> Path:
    return cache_dir / f"page_{page_idx:04d}.json"

def _load_cache(cache_dir: Path, page_idx: int) -> str | None:
    f = _cache_file(cache_dir, page_idx)
    if f.exists():
        try:
            return json.loads(f.read_text(encoding="utf-8"))["text"]
        except Exception:
            return None
    return None

def _save_cache(cache_dir: Path, page_idx: int, text: str) -> None:
    _cache_file(cache_dir, page_idx).write_text(
        json.dumps({"text": text}, ensure_ascii=False), encoding="utf-8"
    )

# ── Config ────────────────────────────────────────────────────────────────────

OLLAMA_BASE = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
LIGHTON_MODEL = "Maternion/LightOnOCR-2:latest"

# LightOnOCR is designed to receive an image and output plain text — minimal prompt
PROMPT = (
    "Extract all text from this document page exactly as it appears. "
    "Output tables as ASCII pipe tables: | col | col |. "
    "Do NOT output HTML tags, markdown headers, explanations, notes, or any text that is not part of the document. "
    "Stop immediately after the last word of the document. No notes. No commentary. No 'Note:' lines."
)

_OCR_OPTIONS = {"temperature": 0.0, "top_p": 1.0, "repeat_penalty": 1.2, "repeat_last_n": 128, "num_predict": 32000}


# ── Image helpers ─────────────────────────────────────────────────────────────

def pil_to_jpeg_b64(img: Image.Image, quality: int = 75, max_dim: int = 640) -> str:
    w, h = img.size
    if max(w, h) > max_dim:
        scale = max_dim / max(w, h)
        img = img.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=quality)
    return base64.b64encode(buf.getvalue()).decode()


# ── Single page OCR ───────────────────────────────────────────────────────────

def ocr_page(img: Image.Image, jpeg_quality: int = 85, timeout: int = 600) -> str:
    base = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
    payload = {
        "model":   LIGHTON_MODEL,
        "prompt":  PROMPT,
        "images":  [pil_to_jpeg_b64(img, jpeg_quality)],
        "stream":  False,
        "options": _OCR_OPTIONS,
    }
    try:
        r = requests.post(f"{base}/api/generate", json=payload, timeout=timeout)
        r.raise_for_status()
        return r.json().get("response", "").strip()
    except Exception as e:
        return f"[OCR ERROR: {e}]"


# ── Main entry point ──────────────────────────────────────────────────────────

def _get_page_count(pdf_path: str) -> int:
    """Return number of pages without loading images into memory."""
    from pdf2image.pdf2image import pdfinfo_from_path
    info = pdfinfo_from_path(pdf_path)
    return int(info["Pages"])


def process_pdf(
    pdf_path: str,
    out_path: Path,
    *,
    dpi: int = 150,
    workers: int = 1,
    jpeg_quality: int = 85,
    use_cache: bool = True,
    cache_dir: Path | None = None,
    max_pages: int | None = None,
) -> str:
    """
    Run LightOnOCR on pdf_path, write result to out_path, return text.

    Renders one page at a time to avoid OOM on large documents.
    max_pages caps processing to the first N pages (useful for quick quality checks).
    """
    t_start = time.time()

    total = _get_page_count(pdf_path)
    n = min(total, max_pages) if max_pages else total
    print(f"[lighton] {n}/{total} pages | dpi={dpi} | model={LIGHTON_MODEL}", flush=True)

    if cache_dir is None:
        cache_dir = out_path.parent / ".lighton_cache" / Path(pdf_path).stem
    if use_cache:
        cache_dir.mkdir(parents=True, exist_ok=True)

    results: dict[int, str] = {}
    to_run: list[int] = []
    for idx in range(n):
        cached = _load_cache(cache_dir, idx) if use_cache else None
        if cached is not None:
            results[idx] = cached
        else:
            to_run.append(idx)

    if len(to_run) < n:
        print(f"[lighton] {n - len(to_run)} pages from cache — {len(to_run)} remaining", flush=True)

    # Warm up the model before parallel workers start to avoid cold-load on first page
    if to_run:
        print("[lighton] warming up model …", flush=True)
        base = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
        try:
            requests.post(f"{base}/api/generate", json={
                "model": LIGHTON_MODEL, "prompt": "", "keep_alive": "10m", "stream": False,
            }, timeout=300)
        except Exception:
            pass
        print("[lighton] model warm — starting OCR", flush=True)

    _t0 = time.time()
    _completed = [0]

    def _run_page(idx: int) -> tuple[int, str]:
        t_page = time.time()
        pages = convert_from_path(pdf_path, dpi=dpi, first_page=idx + 1, last_page=idx + 1)
        img = pages[0]
        text = clean_ocr_text(ocr_page(img, jpeg_quality=jpeg_quality))
        img.close()
        if use_cache:
            _save_cache(cache_dir, idx, text)
        elapsed = time.time() - t_page
        _completed[0] += 1
        avg = (time.time() - _t0) / _completed[0]
        print(f"[lighton] page {idx+1}/{n} done in {elapsed:.1f}s | avg {avg:.1f}s/page", flush=True)
        return idx, text

    if to_run:
        pbar = tqdm(total=len(to_run), desc="LightOnOCR", unit="page")
        if workers == 1:
            for idx in to_run:
                i, t = _run_page(idx)
                results[i] = t
                pbar.update(1)
        else:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = {pool.submit(_run_page, idx): idx for idx in to_run}
                for fut in as_completed(futures):
                    i, t = fut.result()
                    results[i] = t
                    pbar.update(1)
        pbar.close()

    pages_text = [
        f"── Page {idx + 1} ──\n{clean_ocr_text(results.get(idx, ''))}"
        for idx in range(n)
    ]
    full_text = "\n\n".join(pages_text)
    out_path.write_text(full_text, encoding="utf-8")

    elapsed = time.time() - t_start
    print(f"[lighton] Done in {elapsed:.1f}s ({elapsed / max(n, 1):.1f}s/page) → {out_path}", flush=True)
    return full_text
