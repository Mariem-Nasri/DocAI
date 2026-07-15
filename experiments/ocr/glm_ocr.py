#!/usr/bin/env python3

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

# ── Constants ──────────────────────────────────────────────────────────────────
# All values can be overridden via environment variables so start1.sh (z.ai)
# and start2.sh (local vLLM) can use the same code without modification.

_MODEL   = os.environ.get("GLM_MODEL",   "glm-ocr")
_API_URL = os.environ.get("GLM_API_URL", "https://api.z.ai/api/paas/v4/layout_parsing")
_API_KEY = os.environ.get("GLM_API_KEY", "")
# GLM_MODE=zai  → z.ai layout_parsing endpoint (structured, bbox-aware)
# GLM_MODE=vllm → local vLLM OpenAI-compatible endpoint (text-only, no bboxes)
_GLM_MODE = os.environ.get("GLM_MODE", "zai")
_COST_PER_MILLION_TOKENS = 0.03   # USD (z.ai); 0 for local vLLM
_MAX_WORKERS = int(os.environ.get("GLM_MAX_WORKERS", "1"))  # avoid 429

import requests as _requests

# ── doctr word-level bbox ──────────────────────────────────────────────────────

_DOCTR_MODEL = None

def _get_doctr_model():
    global _DOCTR_MODEL
    if _DOCTR_MODEL is None:
        from doctr.models import ocr_predictor
        _DOCTR_MODEL = ocr_predictor(pretrained=True, assume_straight_pages=True)
    return _DOCTR_MODEL


def _doctr_words(pil_img) -> list[dict]:
    """Run doctr on a PIL image and return word-level bbox entries.

    Each entry: {"content": str, "bbox": [x1, y1, x2, y2], "type": "word"}
    Coordinates are normalised to [0, 1] relative to the image size.
    """
    import tempfile, os as _os
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as f:
            pil_img.save(f, format="JPEG", quality=85)
            tmp_path = f.name
        from doctr.io import DocumentFile
        model = _get_doctr_model()
        doc   = DocumentFile.from_images([tmp_path])
        result = model(doc)
        words: list[dict] = []
        for block in result.pages[0].blocks:
            for line in block.lines:
                for word in line.words:
                    (x1, y1), (x2, y2) = word.geometry
                    words.append({
                        "content": word.value,
                        "bbox": [float(x1), float(y1), float(x2), float(y2)],
                        "type": "word",
                    })
        return words
    except Exception as e:
        print(f"[glm-ocr] doctr warning: {e}", flush=True)
        return []
    finally:
        if tmp_path:
            try:
                _os.unlink(tmp_path)
            except OSError:
                pass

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
    regions: list        # layout blocks with optional bbox coords (may be empty)


# ── PDF → image conversion ─────────────────────────────────────────────────────

_MAX_PAGE_DIM = 2048  # cap longest side to keep upload size reasonable

def _pdf_to_b64_images(pdf_path: str, dpi: int = 150) -> tuple[list[str], list[tuple[int, int]], list]:
    """Render each PDF page to a base64-encoded JPEG string.

    Returns (b64_images, page_sizes, pil_images) where:
      page_sizes[i] — (width, height) in pixels of the final resized image
      pil_images[i] — the PIL Image object (kept for doctr word-bbox extraction)
    """
    import pypdfium2 as pdfium
    from PIL import Image

    scale = dpi / 72.0
    pdf = pdfium.PdfDocument(pdf_path)
    b64_images: list[str]            = []
    page_sizes: list[tuple[int,int]] = []
    pil_images: list                 = []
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

            w, h = pil_img.size
            page_sizes.append((w, h))
            pil_images.append(pil_img)
            buf = io.BytesIO()
            pil_img.save(buf, format="JPEG", quality=85)
            b64_images.append(base64.b64encode(buf.getvalue()).decode())
            page.close()
    finally:
        pdf.close()
    return b64_images, page_sizes, pil_images


def _image_to_b64(image_path: str) -> tuple[str, tuple[int, int], object]:
    """Encode image to base64 JPEG and return (b64, (width, height), pil_img)."""
    from PIL import Image

    img = Image.open(image_path).convert("RGB")
    w, h = img.size
    if max(w, h) > _MAX_PAGE_DIM:
        ratio = _MAX_PAGE_DIM / max(w, h)
        img = img.resize((int(w * ratio), int(h * ratio)), Image.LANCZOS)
    w, h = img.size
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode(), (w, h), img


# ── Region / bbox helpers ──────────────────────────────────────────────────────

def _extract_regions(layout_details: list, img_w: int = 0, img_h: int = 0) -> list[dict]:
    """Parse z.ai layout_details blocks into normalised region dicts.

    bbox values are normalised to the 0-1 range relative to the rendered image
    so the frontend can scale them to any display size.
    """
    regions: list[dict] = []
    # layout_details is a list-of-lists: outer = pages, inner = blocks.
    # For a single image the API returns [[block, block, ...]].
    for page_blocks in layout_details:
        blocks = page_blocks if isinstance(page_blocks, list) else [page_blocks]
        for block in blocks:
            content = block.get("content") or block.get("text") or ""
            rtype   = block.get("type")  or block.get("label") or "text"
            region: dict = {"content": content, "type": rtype}

            # Try the most common bbox encodings used by layout-parsing APIs.
            bbox: list[float] | None = None

            if "bbox" in block:
                b = block["bbox"]
                if isinstance(b, (list, tuple)) and len(b) >= 4:
                    bbox = [float(b[0]), float(b[1]), float(b[2]), float(b[3])]

            elif "bounding_box" in block:
                bb = block["bounding_box"]
                if isinstance(bb, dict):
                    bbox = [
                        float(bb.get("left",   bb.get("x",  0))),
                        float(bb.get("top",    bb.get("y",  0))),
                        float(bb.get("right",  bb.get("x",  0) + bb.get("width",  1))),
                        float(bb.get("bottom", bb.get("y",  0) + bb.get("height", 1))),
                    ]

            elif "poly" in block:
                pts = block["poly"]
                if pts:
                    try:
                        xs = [float(p[0]) for p in pts]
                        ys = [float(p[1]) for p in pts]
                        bbox = [min(xs), min(ys), max(xs), max(ys)]
                    except Exception:
                        pass

            elif "position" in block:
                pos = block["position"]
                if isinstance(pos, dict):
                    x = float(pos.get("x", pos.get("left", 0)))
                    y = float(pos.get("y", pos.get("top",  0)))
                    w = float(pos.get("width",  pos.get("right",  x + 1) - x))
                    h = float(pos.get("height", pos.get("bottom", y + 1) - y))
                    bbox = [x, y, x + w, y + h]

            if bbox:
                # Normalise to 0-1 if values look like pixel coords (> 1.5)
                if img_w > 0 and img_h > 0 and (bbox[2] > 1.5 or bbox[3] > 1.5):
                    bbox = [
                        bbox[0] / img_w, bbox[1] / img_h,
                        bbox[2] / img_w, bbox[3] / img_h,
                    ]
                # Clamp to [0, 1]
                bbox = [max(0.0, min(1.0, v)) for v in bbox]
                region["bbox"] = bbox

            if content.strip():
                regions.append(region)
    return regions


# ── Single-page API call ───────────────────────────────────────────────────────

# ── Path 1 — z.ai text extraction (one page) ─────────────────────────────────

def _zai_page(b64_image: str, page_index: int, img_size: tuple[int, int] = (0, 0)) -> _PageResult:
    """Send one base64 JPEG to the z.ai layout-parsing API and return extracted text."""
    session  = _get_session()
    data_uri = f"data:image/jpeg;base64,{b64_image}"

    t0   = time.time()
    resp = session.post(_API_URL, json={"model": _MODEL, "file": data_uri}, timeout=120)
    elapsed = time.time() - t0
    resp.raise_for_status()
    body = resp.json()

    text = body.get("md_results") or ""
    if not text:
        for page_blocks in body.get("layout_details", []):
            for block in page_blocks:
                text += block.get("content", "") + "\n"

    img_w, img_h = img_size
    block_regions = _extract_regions(body.get("layout_details", []), img_w, img_h)

    usage  = body.get("usage", {})
    tokens = (usage.get("prompt_tokens") or 0) + (usage.get("completion_tokens") or 0)

    return _PageResult(page_index=page_index, text=text, elapsed=elapsed, tokens=tokens, regions=block_regions)


# ── Path 1b — vLLM OpenAI-compatible endpoint (local model, text-only) ────────

def _vllm_page(b64_image: str, page_index: int, img_size: tuple[int, int] = (0, 0)) -> _PageResult:
    """Send one page to a local vLLM server via OpenAI chat-completions API.

    Limitations vs z.ai:
    - No structured layout_details → no block-level bboxes from the API
    - Text quality depends on the local model (glm-4v-9b vs cloud glm-ocr)
    - Much slower per page (GPU inference vs cloud API)
    """
    session  = _get_session()
    data_uri = f"data:image/jpeg;base64,{b64_image}"

    payload = {
        "model": _MODEL,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": data_uri}},
                    {"type": "text",
                     "text": (
                         "Extract ALL text from this document image exactly as it appears. "
                         "Preserve layout, tables, headers and bullet points using markdown. "
                         "Do not summarise — output every word visible in the image."
                     )},
                ],
            }
        ],
        "max_tokens": 4096,
        "temperature": 0,
    }

    t0 = time.time()
    resp = session.post(_API_URL, json=payload, timeout=300)
    elapsed = time.time() - t0
    resp.raise_for_status()
    body = resp.json()

    text   = body.get("choices", [{}])[0].get("message", {}).get("content", "")
    usage  = body.get("usage", {})
    tokens = (usage.get("prompt_tokens") or 0) + (usage.get("completion_tokens") or 0)

    # vLLM returns no layout_details → no block-level bboxes; doctr still runs
    return _PageResult(page_index=page_index, text=text, elapsed=elapsed, tokens=tokens, regions=[])


def _page_ocr(b64_image: str, page_index: int, img_size: tuple[int, int] = (0, 0)) -> _PageResult:
    """Dispatch to z.ai or vLLM depending on GLM_MODE env var."""
    if _GLM_MODE == "vllm":
        return _vllm_page(b64_image, page_index, img_size)
    return _zai_page(b64_image, page_index, img_size)


# ── Path 2 — doctr bbox extraction (one page) ────────────────────────────────

def _doctr_page(pil_img, page_index: int) -> tuple[int, list[dict], float]:
    """Run doctr on one PIL image and return (page_index, word_regions, elapsed)."""
    t0 = time.time()
    words = _doctr_words(pil_img)
    return page_index, words, time.time() - t0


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
        b64_pages, page_sizes, pil_images = _pdf_to_b64_images(str(input_path), dpi=dpi)
    elif suffix in {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}:
        b64_page, img_size, pil_img = _image_to_b64(str(input_path))
        b64_pages  = [b64_page]
        page_sizes = [img_size]
        pil_images = [pil_img]
    else:
        raise ValueError(f"Unsupported file type: {suffix!r}. Pass a PDF or image.")

    n = len(b64_pages)
    t_start = time.time()
    print(
        f"[glm-ocr] Start  {datetime.now().strftime('%H:%M:%S')}"
        f"  ({n} page{'s' if n > 1 else ''}, max {_MAX_WORKERS} parallel workers)",
        flush=True,
    )

    zai_results:   list[_PageResult]      = [None] * n  # type: ignore[list-item]
    doctr_results: list[tuple[int, list]] = []

    # Pre-warm doctr model on the main thread so it doesn't eat a worker slot
    # during the concurrent phase (model loading takes ~30 s on first call,
    # ~0 s on subsequent calls within the same process — see _get_doctr_model).
    print(f"[glm-ocr] Pre-loading doctr model …", flush=True)
    _preload_start = time.time()
    _get_doctr_model()
    preload_seconds = time.time() - _preload_start

    # ── Two dedicated pools so z.ai (network I/O) and doctr (CPU) never compete
    # for the same worker.  z.ai gets _MAX_WORKERS slots; doctr gets 1 slot.
    # Both pools run concurrently — futures are submitted before either loop starts.
    with ThreadPoolExecutor(max_workers=_MAX_WORKERS) as zai_pool, \
         ThreadPoolExecutor(max_workers=1) as doctr_pool:

        zai_futures = {
            zai_pool.submit(_page_ocr, b64, i + 1, page_sizes[i] if i < len(page_sizes) else (0, 0)): i
            for i, b64 in enumerate(b64_pages)
        }
        doctr_futures = {
            doctr_pool.submit(_doctr_page, pil_images[i], i + 1): i
            for i in range(n)
        }

        # Collect results as they arrive from each pool (both pools are live now).
        for future in as_completed(zai_futures):
            idx    = zai_futures[future]
            result = future.result()
            zai_results[idx] = result
            print(
                f"[glm-ocr][z.ai]   Page {result.page_index}/{n}"
                f"  {result.elapsed:.1f}s"
                f"  ({datetime.now().strftime('%H:%M:%S')})",
                flush=True,
            )

        for future in as_completed(doctr_futures):
            page_idx, words, doctr_elapsed = future.result()
            doctr_results.append((page_idx, words, doctr_elapsed))
            print(
                f"[glm-ocr][doctr]  Page {page_idx}/{n}"
                f"  {len(words)} words"
                f"  ({datetime.now().strftime('%H:%M:%S')})",
                flush=True,
            )

    # Build per-page word-bbox lookup from doctr results
    doctr_by_page: dict[int, list] = {pg: words for pg, words, _ in doctr_results}

    total_elapsed  = time.time() - t_start
    zai_seconds    = round(sum(r.elapsed for r in zai_results), 2)
    doctr_seconds  = round(sum(elapsed for _, _, elapsed in doctr_results), 2)
    total_tokens   = sum(r.tokens for r in zai_results)
    total_cost     = (total_tokens / 1_000_000) * _COST_PER_MILLION_TOKENS

    sep = "=" * 30
    full_text = "\n\n".join(
        f"{sep}\nPAGE {r.page_index}\n{sep}\n{r.text}" for r in zai_results
    )

    out_file = output_dir / (input_path.stem + ".glm.txt")
    out_file.write_text(full_text, encoding="utf-8")

    # Merge: doctr word entries (precise bbox) first, then z.ai block entries (text content).
    # pipeline_runner._find_word_bbox searches word entries first for exact highlighting.
    regions_file = output_dir / (input_path.stem + ".glm.regions.json")
    regions_data: dict[str, list] = {
        str(r.page_index): doctr_by_page.get(r.page_index, []) + r.regions
        for r in zai_results
    }
    regions_file.write_text(json.dumps(regions_data, ensure_ascii=False), encoding="utf-8")

    # Save cost/usage metadata sidecar for billing tracking.
    meta_file = output_dir / (input_path.stem + ".glm.meta.json")
    meta_file.write_text(json.dumps({
        "tokens":          total_tokens,
        "cost_usd":        round(total_cost, 8),
        "pages":           n,
        "elapsed_seconds": round(total_elapsed, 2),
        "preload_seconds": round(preload_seconds, 2),
        "zai_seconds":     zai_seconds,
        "doctr_seconds":   doctr_seconds,
        "cost_per_million_tokens": _COST_PER_MILLION_TOKENS,
        "timestamp":       datetime.utcnow().isoformat(),
    }, indent=2), encoding="utf-8")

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


def run_doctr_only(input_path: str | Path, output_dir: str | Path, dpi: int = 150) -> bool:
    """Add/update doctr word-level bboxes in an existing regions sidecar file.

    Reads the existing `{stem}.glm.regions.json`, strips any old word entries,
    runs doctr on the PDF/image pages, and merges the fresh word entries back.
    Does NOT call z.ai — safe and free to run on already-processed documents.

    Returns True if the regions file was updated, False if not found.
    """
    input_path = Path(input_path)
    output_dir = Path(output_dir)
    regions_file = output_dir / (input_path.stem + ".glm.regions.json")

    existing: dict = json.loads(regions_file.read_text(encoding="utf-8")) if regions_file.exists() else {}

    suffix = input_path.suffix.lower()
    if suffix == ".pdf":
        _, _, pil_images = _pdf_to_b64_images(str(input_path), dpi=dpi)
    elif suffix in {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}:
        _, _, pil_img = _image_to_b64(str(input_path))
        pil_images = [pil_img]
    else:
        print(f"[doctr-only] Unsupported file type: {suffix}", flush=True)
        return False

    n = len(pil_images)
    print(f"[doctr-only] Running doctr on {n} page(s) of {input_path.name} …", flush=True)

    with ThreadPoolExecutor(max_workers=_MAX_WORKERS) as pool:
        futures = {pool.submit(_doctr_page, pil_images[i], i + 1): i for i in range(n)}
        doctr_by_page: dict[int, list] = {}
        for future in as_completed(futures):
            page_idx, words, _ = future.result()
            doctr_by_page[page_idx] = words
            print(f"[doctr-only] Page {page_idx}/{n} — {len(words)} words", flush=True)

    all_pages = set(existing.keys()) | {str(p) for p in doctr_by_page}
    updated: dict[str, list] = {}
    for page_key in sorted(all_pages, key=lambda k: int(k)):
        page_int = int(page_key)
        block_entries = [e for e in existing.get(page_key, []) if e.get("type") != "word"]
        word_entries  = doctr_by_page.get(page_int, [])
        updated[page_key] = word_entries + block_entries

    regions_file.write_text(json.dumps(updated, ensure_ascii=False), encoding="utf-8")
    total_words = sum(len(v) for v in doctr_by_page.values())
    print(f"[doctr-only] Done — {total_words} words written to {regions_file}", flush=True)
    return True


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
