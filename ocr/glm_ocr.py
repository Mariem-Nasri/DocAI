#!/usr/bin/env python3

from __future__ import annotations

import argparse
import base64
import io
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

# ── Constants ──────────────────────────────────────────────────────────────────

_MODEL = "glm-ocr"
_API_URL = "https://api.z.ai/api/paas/v4/layout_parsing"
_API_KEY = "04875cfd3d4542ea806c264aaeca6f1f.6T1C0mB3Y6PLof4M"
_COST_PER_MILLION_TOKENS = 0.03   # USD
_MAX_WORKERS = 2                  # max parallel API calls

import requests as _requests

_SESSION: _requests.Session | None = None


def _get_session() -> _requests.Session:
    global _SESSION
    if _SESSION is None:
        _SESSION = _requests.Session()
        _SESSION.headers.update({
            "Authorization": f"Bearer {_API_KEY}",
            "Content-Type": "application/json",
        })
    return _SESSION


# ── Result type ────────────────────────────────────────────────────────────────

class _PageResult(NamedTuple):
    page_index: int      # 1-based
    text: str
    elapsed: float       # seconds
    tokens: int          # total tokens reported by the API (0 if unavailable)


# ── PDF → image conversion ─────────────────────────────────────────────────────

_MAX_PAGE_DIM = 2048  # cap longest side to keep upload size reasonable

def _pdf_to_b64_images(pdf_path: str, dpi: int = 150) -> list[str]:
    """Render each PDF page to a base64-encoded JPEG string."""
    import pypdfium2 as pdfium
    from PIL import Image

    scale = dpi / 72.0
    pdf = pdfium.PdfDocument(pdf_path)
    b64_images: list[str] = []
    try:
        for page in pdf:
            bitmap = page.render(scale=scale, rotation=0)
            pil_img = bitmap.to_pil().convert("RGB")

            # Downscale if either dimension exceeds the cap
            w, h = pil_img.size
            if max(w, h) > _MAX_PAGE_DIM:
                ratio = _MAX_PAGE_DIM / max(w, h)
                pil_img = pil_img.resize(
                    (int(w * ratio), int(h * ratio)), Image.LANCZOS
                )

            buf = io.BytesIO()
            pil_img.save(buf, format="JPEG", quality=85)
            b64_images.append(base64.b64encode(buf.getvalue()).decode())
            page.close()
    finally:
        pdf.close()
    return b64_images


def _image_to_b64(image_path: str) -> str:
    from PIL import Image

    img = Image.open(image_path).convert("RGB")
    w, h = img.size
    if max(w, h) > _MAX_PAGE_DIM:
        ratio = _MAX_PAGE_DIM / max(w, h)
        img = img.resize((int(w * ratio), int(h * ratio)), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode()


# ── Single-page API call ───────────────────────────────────────────────────────

def _ocr_page(b64_image: str, page_index: int) -> _PageResult:
    """Send one base64 PNG to the GLM-OCR API and return the result."""
    session = _get_session()
    data_uri = f"data:image/jpeg;base64,{b64_image}"

    t0 = time.time()
    resp = session.post(_API_URL, json={"model": _MODEL, "file": data_uri}, timeout=120)
    elapsed = time.time() - t0

    resp.raise_for_status()
    body = resp.json()

    # Extract markdown text from the layout_parsing response.
    text = body.get("md_results") or ""
    if not text:
        # fallback: concatenate content fields from layout_details
        for page_blocks in body.get("layout_details", []):
            for block in page_blocks:
                text += block.get("content", "") + "\n"

    # Token count for cost tracking.
    usage = body.get("usage", {})
    tokens = (usage.get("prompt_tokens") or 0) + (usage.get("completion_tokens") or 0)

    return _PageResult(page_index=page_index, text=text, elapsed=elapsed, tokens=tokens)


# ── Public entry point ─────────────────────────────────────────────────────────

def run_ocr(
    input_path: str | Path,
    output_dir: str | Path = ".",
    *,
    dpi: int = 150,
) -> str:
    """
    Run GLM-OCR on a local image or PDF file.

    Parameters
    ----------
    input_path : Path to a PNG/JPG image or a PDF.
    output_dir : Folder where the <stem>.glm.txt result is written.
    dpi        : Rendering resolution for PDF pages (default 150).

    Returns
    -------
    str : Full extracted text. Multi-page PDFs have pages separated by
          '=== PAGE N ===' headers.
    """
    input_path = Path(input_path)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    suffix = input_path.suffix.lower()

    if suffix == ".pdf":
        print(f"[glm-ocr] Rendering PDF: {input_path.name}  @ {dpi} DPI …", flush=True)
        b64_pages = _pdf_to_b64_images(str(input_path), dpi=dpi)
    elif suffix in {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}:
        b64_pages = [_image_to_b64(str(input_path))]
    else:
        raise ValueError(f"Unsupported file type: {suffix!r}. Pass a PDF or image.")

    n = len(b64_pages)
    t_start = time.time()
    print(
        f"[glm-ocr] Start  {datetime.now().strftime('%H:%M:%S')}"
        f"  ({n} page{'s' if n > 1 else ''}, max {_MAX_WORKERS} parallel workers)",
        flush=True,
    )

    results: list[_PageResult] = [None] * n  # type: ignore[list-item]

    with ThreadPoolExecutor(max_workers=_MAX_WORKERS) as pool:
        future_to_idx = {
            pool.submit(_ocr_page, b64, i + 1): i
            for i, b64 in enumerate(b64_pages)
        }
        for future in as_completed(future_to_idx):
            idx = future_to_idx[future]
            result = future.result()
            results[idx] = result
            print(
                f"[glm-ocr] Page {result.page_index}/{n}"
                f"  done in {result.elapsed:.1f}s"
                f"  (finished {datetime.now().strftime('%H:%M:%S')})",
                flush=True,
            )

    total_elapsed = time.time() - t_start
    total_tokens = sum(r.tokens for r in results)
    total_cost = (total_tokens / 1_000_000) * _COST_PER_MILLION_TOKENS

    sep = "=" * 30
    full_text = "\n\n".join(
        f"{sep}\nPAGE {r.page_index}\n{sep}\n{r.text}" for r in results
    )

    out_file = output_dir / (input_path.stem + ".glm.txt")
    out_file.write_text(full_text, encoding="utf-8")

    print(
        f"[glm-ocr] Done  {datetime.now().strftime('%H:%M:%S')}"
        f"  —  total {total_elapsed:.1f}s"
        f"  ({total_elapsed / n:.1f}s/page avg)"
        f"  |  tokens: {total_tokens}"
        f"  |  cost: ${total_cost:.6f}"
        f"  →  {out_file}",
        flush=True,
    )
    return full_text


# ── CLI ────────────────────────────────────────────────────────────────────────

def _main() -> None:
    ap = argparse.ArgumentParser(
        description="GLM-OCR — cloud OCR for images and PDFs via z.ai"
    )
    ap.add_argument("input", help="Path to image (PNG/JPG/…) or PDF")
    ap.add_argument(
        "--output-dir", "-o", default=".",
        help="Folder to write the .txt output (default: current directory)",
    )
    ap.add_argument(
        "--dpi", type=int, default=150,
        help="PDF rendering DPI (default: 150)",
    )
    args = ap.parse_args()

    input_path = Path(args.input)
    if not input_path.exists():
        print(f"[ERROR] File not found: {input_path}", file=sys.stderr)
        sys.exit(1)

    run_ocr(input_path, args.output_dir, dpi=args.dpi)


if __name__ == "__main__":
    _main()
