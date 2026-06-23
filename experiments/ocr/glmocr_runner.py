#!/usr/bin/env python3
"""
OCR Runner — PP-DocLayoutV3 layout detection + GLM-OCR per-crop via vLLM

  python glmocr_runner.py document.pdf
  python glmocr_runner.py document.pdf --pages 1-5
  python glmocr_runner.py document.pdf --save-vis
  python glmocr_runner.py document.pdf --max-model-len 6000
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

import requests
from pdf2image import convert_from_path
from PIL import Image

_PROJECT = Path(__file__).parent
for _d in (_PROJECT / "ocrs", _PROJECT / "OCR_platform" / "ocrs"):
    if _d.exists() and str(_d) not in sys.path:
        sys.path.insert(0, str(_d))

from ocr_benchmark import clean_glmocr_output, DynamicTableCorrector, markdown_tables_to_ascii

VLLM_OCR_BASE = os.environ.get("VLLM_OCR_HOST", "http://localhost:8082")
VLLM_API_KEY  = os.environ.get("VLLM_API_KEY")
MODEL         = "glm-ocr"


def _build_vllm_headers() -> dict:
    headers = {}
    if VLLM_API_KEY:
        headers["Authorization"] = f"Bearer {VLLM_API_KEY}"
    return headers

# ViT vision encoder constants (GLM-OCR / SigLIP)
_MAX_PIXELS = 14 * 14 * 4 * 1280   # 1,003,520
_PATCH_SIZE = 14

# Layout label categories (matches SDK config)
_ABANDON_LABELS = {
    "header", "footer", "number", "footnote",
    "aside_text", "reference", "footer_image", "header_image",
}
_SKIP_LABELS   = {"chart", "image"}
_TABLE_LABELS  = {"table"}
_TEXT_LABELS   = {
    "abstract", "algorithm", "content", "doc_title", "figure_title",
    "paragraph_title", "reference_content", "text", "vertical_text",
    "vision_footnote", "seal", "formula_number",
    "display_formula", "inline_formula",
}

_LAYOUT_ID2LABEL = {
    0: "abstract", 1: "algorithm", 2: "aside_text", 3: "chart",
    4: "content", 5: "display_formula", 6: "doc_title", 7: "figure_title",
    8: "footer", 9: "footer_image", 10: "footnote", 11: "formula_number",
    12: "header", 13: "header_image", 14: "image", 15: "inline_formula",
    16: "number", 17: "paragraph_title", 18: "reference",
    19: "reference_content", 20: "seal", 21: "table", 22: "text",
    23: "vertical_text", 24: "vision_footnote",
}

_LABEL_TASK_MAPPING = {
    "text": [
        "abstract", "algorithm", "content", "doc_title", "figure_title",
        "paragraph_title", "reference_content", "text", "vertical_text",
        "vision_footnote", "seal", "formula_number",
    ],
    "table":   ["table"],
    "formula": ["display_formula", "inline_formula"],
    "skip":    ["chart", "image"],
    "abandon": [
        "header", "footer", "number", "footnote", "aside_text",
        "reference", "footer_image", "header_image",
    ],
}


def vllm_ocr_running() -> bool:
    try:
        r = requests.get(f"{VLLM_OCR_BASE}/v1/models", headers=_build_vllm_headers(), timeout=5)
        return r.status_code == 200
    except Exception:
        return False


def model_available(model: str = MODEL) -> bool:
    try:
        models = requests.get(
            f"{VLLM_OCR_BASE}/v1/models",
            headers=_build_vllm_headers(),
            timeout=5,
        ).json().get("data", [])
        return any(model in m.get("id", "") for m in models)
    except Exception:
        return False


def _estimate_img_tokens(img: Image.Image) -> int:
    """Estimate ViT token count for a crop (used for dynamic max_tokens budget)."""
    w, h = img.size
    pixels = w * h
    if pixels > _MAX_PIXELS:
        scale = (_MAX_PIXELS / pixels) ** 0.5
        w = int(w * scale)
        h = int(h * scale)
    w = max(_PATCH_SIZE, (w // _PATCH_SIZE) * _PATCH_SIZE)
    h = max(_PATCH_SIZE, (h // _PATCH_SIZE) * _PATCH_SIZE)
    return (w // _PATCH_SIZE) * (h // _PATCH_SIZE)


def _crop_region(img: Image.Image, bbox_2d: list) -> Image.Image:
    """Crop a layout region from a page image. bbox_2d is normalized 0-1000."""
    W, H = img.size
    x1 = max(0, int(bbox_2d[0] * W / 1000))
    y1 = max(0, int(bbox_2d[1] * H / 1000))
    x2 = min(W, int(bbox_2d[2] * W / 1000))
    y2 = min(H, int(bbox_2d[3] * H / 1000))
    if x2 <= x1 or y2 <= y1:
        return img
    return img.crop((x1, y1, x2, y2))



_MIN_OUTPUT_TOKENS = 400   # always reserve this many tokens for text output
_PATCH_AREA        = 14 * 14  # pixels per ViT patch


# Task prefix tokens the model was trained on — these put it in raw OCR mode
_TASK_PROMPTS = {
    "text":    "Text Recognition:",
    "table":   "Table Recognition:",
    "formula": "Formula Recognition:",
}


def _call_vllm_crop(
    session: requests.Session,
    crop: Image.Image,
    max_model_len: int,
    task_type: str = "text",
) -> str:
    """Call GLM-OCR vLLM directly for a single cropped region.

    Dynamically caps max_pixels so image tokens leave at least
    _MIN_OUTPUT_TOKENS for the model's text output.
    """
    from glmocr.utils.image_utils import load_image_to_base64

    img_token_budget = max_model_len - _MIN_OUTPUT_TOKENS - 20
    # max_pixels = token_budget * patch_area (each patch = one token)
    dynamic_max_pixels = max(112 * 112, img_token_budget * _PATCH_AREA)
    dynamic_max_pixels = min(dynamic_max_pixels, _MAX_PIXELS)

    b64 = load_image_to_base64(
        crop,
        t_patch_size=2,
        max_pixels=dynamic_max_pixels,
        image_format="JPEG",
        patch_expand_factor=1,
        min_pixels=112 * 112,
    )
    # Recompute actual token count after resize
    img_tok    = _estimate_img_tokens(crop)  # approximate, good enough
    max_tokens = max(_MIN_OUTPUT_TOKENS, max_model_len - img_tok - 20)

    prompt = _TASK_PROMPTS.get(task_type, _TASK_PROMPTS["text"])
    payload = {
        "model": MODEL,
        "messages": [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
            {"type": "text", "text": prompt},
        ]}],
        "max_tokens":        max(64, max_tokens),
        "temperature":       0.0,
        "top_p":             0.00001,
        "top_k":             1,
        "repetition_penalty": 1.2,
        "stop": [
            "Third row", "Fourth row", "Second row",
            "The word ", "I will output", "I'll output",
            "I will transcribe", "I'll transcribe",
            "Looking at", "Looking closely",
            "Let's re-read", "Let me re-read",
            "In order to make", "I'll try again",
            "Okay let", "Actually looking",
            "Wait let", "Wait, let",
            "Maybe I'll", "Maybe it's",
        ],
    }
    resp = session.post(
        f"{VLLM_OCR_BASE}/v1/chat/completions",
        json=payload,
        timeout=300,
    )
    resp.raise_for_status()
    raw = resp.json()["choices"][0]["message"]["content"].strip()
    return _deloop(_dechar(raw))


def _dechar(text: str, max_char_run: int = 5, max_phrase_rep: int = 4) -> str:
    """Truncate repeating character runs and short repeating phrases.

    Catches '000000...' and ', 201, 201, 201, 201...' style loops that
    _deloop misses because they don't contain newlines.
    """
    import re
    # 1) Single character run (e.g. "0000000")
    m = re.search(r'(.)\1{' + str(max_char_run) + r',}', text)
    if m:
        text = text[:m.start() + max_char_run]
    # 2) Short repeating phrase (e.g. ", 201" × 4+)
    m2 = re.search(r'(.{3,10})\1{' + str(max_phrase_rep) + r',}', text)
    if m2:
        text = text[:m2.start() + len(m2.group(1)) * max_phrase_rep]
    return text


def _deloop(text: str, max_repeat: int = 3) -> str:
    """Drop trailing repeated lines — catches 'Third row.' × 100 style loops."""
    lines = text.splitlines()
    if len(lines) < max_repeat * 2:
        return text
    out: list[str] = []
    for line in lines:
        out.append(line)
        tail = [l.strip() for l in out[-max_repeat * 2:] if l.strip()]
        if len(tail) >= max_repeat * 2:
            half = len(tail) // 2
            if tail[:half] == tail[half:]:
                out = out[: -max_repeat]
                break
    return "\n".join(out).strip()


def _build_layout_detector(layout_device: str):
    """Instantiate and start PPDocLayoutDetector with standard config."""
    from glmocr.config import LayoutConfig
    from glmocr.layout import PPDocLayoutDetector

    cfg = LayoutConfig(
        model_dir="PaddlePaddle/PP-DocLayoutV3_safetensors",
        device=layout_device,
        batch_size=1,
        threshold=0.3,
        layout_nms=True,
        layout_unclip_ratio=[1.0, 1.0],
        layout_merge_bboxes_mode={21: "small"},
        label_task_mapping=_LABEL_TASK_MAPPING,
        id2label=_LAYOUT_ID2LABEL,
        cuda_visible_devices="0",
    )
    detector = PPDocLayoutDetector(cfg)
    detector.start()
    return detector


def _merge_text_bboxes(regions: list, gap: int = 30, max_height: int = 150) -> list[list]:
    """Merge adjacent text-type bboxes into groups (normalized 0-1000).

    Regions within *gap* units vertically are merged. A group is capped at
    *max_height* normalized units (~25% of page) to avoid huge slow crops.
    """
    if not regions:
        return []
    sorted_r = sorted(regions, key=lambda r: r["bbox_2d"][1])
    groups: list[list[int]] = []
    cur = list(sorted_r[0]["bbox_2d"])  # [x1,y1,x2,y2]
    for r in sorted_r[1:]:
        b = r["bbox_2d"]
        would_be_height = max(cur[3], b[3]) - cur[1]
        if b[1] - cur[3] <= gap and would_be_height <= max_height:
            cur[0] = min(cur[0], b[0])
            cur[1] = min(cur[1], b[1])
            cur[2] = max(cur[2], b[2])
            cur[3] = max(cur[3], b[3])
        else:
            groups.append(cur)
            cur = list(b)
    groups.append(cur)
    return groups


def _process_page(
    page_img: Image.Image,
    detector,
    session: requests.Session,
    max_model_len: int,
    page_num: int,
    save_vis_dir: Path | None = None,
) -> tuple[str, int]:
    """Layout detection → merged text crops + individual table crops → vLLM."""
    regions = detector.process([page_img])[0][0]

    if save_vis_dir is not None:
        try:
            from glmocr.utils.visualization_utils import draw_layout_boxes
            vis = draw_layout_boxes(page_img.copy(), regions)
            vis.save(str(save_vis_dir / f"page_{page_num:04d}.png"))
        except Exception as e:
            print(f"  [vis] page {page_num} failed: {e}")

    regions.sort(key=lambda r: r["bbox_2d"][1])

    valid = [r for r in regions if r.get("label", "") not in _ABANDON_LABELS | _SKIP_LABELS]
    # Drop isolated single-word crops (width < 50 normalized units) — the model
    # hallucinates chat explanations for tiny ambiguous blobs.
    valid = [r for r in valid if (r["bbox_2d"][2] - r["bbox_2d"][0]) >= 50]
    n_regions = len(valid)

    # Build task list; split tall text regions into sub-crops so the model
    # doesn't lose track on dense multi-paragraph content.
    _MAX_TEXT_HEIGHT = 60   # normalized units; ~8-10 lines of text
    tasks: list[tuple[list, bool]] = []
    for r in valid:
        bbox   = r["bbox_2d"]
        is_tbl = r.get("label", "") in _TABLE_LABELS
        h = bbox[3] - bbox[1]
        if not is_tbl and h > _MAX_TEXT_HEIGHT:
            # Split into overlapping sub-crops (10-unit overlap to avoid cut words)
            step = _MAX_TEXT_HEIGHT - 10
            y = bbox[1]
            while y < bbox[3]:
                y2 = min(bbox[3], y + _MAX_TEXT_HEIGHT)
                tasks.append(([bbox[0], y, bbox[2], y2], False))
                if y2 == bbox[3]:
                    break
                y += step
        else:
            tasks.append((bbox, is_tbl))

    parts: list[str] = []
    for bbox, is_table in tasks:
        crop = _crop_region(page_img, bbox)
        task_type = "table" if is_table else "text"
        try:
            text = _call_vllm_crop(session, crop, max_model_len, task_type)
            if text:
                parts.append(text)
        except Exception as e:
            print(f"  [page {page_num} {task_type}] ERROR: {e}")

    return "\n\n".join(parts), n_regions


def _pil_to_bytes(img: Image.Image, quality: int = 85) -> bytes:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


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


def process_pdf(
    pdf_path: str,
    out_path: Path,
    *,
    dpi: int = 200,
    jpeg_quality: int = 85,
    use_cache: bool = True,
    cache_dir: Path | None = None,
    page_range: tuple[int, int] | None = None,
    table_format: str = "ascii",
    layout_device: str = "cpu",
    save_visualization: bool = False,
    max_model_len: int = 2700,
) -> str:
    t_start = time.time()

    print(f"[runner] Rendering PDF at {dpi} DPI …")
    # Get page count without loading all pages into RAM
    from pdf2image.pdf2image import pdfinfo_from_path
    info    = pdfinfo_from_path(pdf_path)
    n_total = info["Pages"]

    if page_range:
        s = max(0, page_range[0] - 1)
        e = min(n_total, page_range[1])
        page_indices = list(range(s, e))
    else:
        page_indices = list(range(n_total))

    n = len(page_indices)
    print(f"[runner] {n_total} pages | processing {n} | max_model_len={max_model_len} | layout={layout_device}")

    if cache_dir is None:
        cache_dir = out_path.parent / ".glm_sdk_cache" / Path(pdf_path).stem
    if use_cache:
        cache_dir.mkdir(parents=True, exist_ok=True)

    results: dict[int, str] = {}
    to_run:  list[int]      = []
    for idx in page_indices:
        cached = _load_cache(cache_dir, idx) if use_cache else None
        if cached is not None:
            results[idx] = cached
        else:
            to_run.append(idx)

    if len(to_run) < n:
        print(f"[runner] {n - len(to_run)} pages from cache — {len(to_run)} remaining")

    if to_run:
        vis_dir = out_path.parent / "layout_vis" if save_visualization else None
        if vis_dir is not None:
            vis_dir.mkdir(parents=True, exist_ok=True)

        print("[runner] Loading PP-DocLayoutV3 layout detector …")
        detector = _build_layout_detector(layout_device)
        session  = requests.Session()
        session.headers.update(_build_vllm_headers())
        cumulative = 0.0

        try:
            for idx in to_run:
                t0     = time.time()
                try:
                    page_img = convert_from_path(
                        pdf_path, dpi=dpi,
                        first_page=idx + 1, last_page=idx + 1,
                    )[0]
                    text, n_regions = _process_page(
                        page_img, detector, session,
                        max_model_len, idx + 1, vis_dir,
                    )
                    del page_img  # free RAM immediately after use
                except Exception as e:
                    text      = f"[OCR ERROR: {e}]"
                    n_regions = 0
                    print(f"  [page {idx+1:>3}] ERROR: {e}")

                elapsed     = time.time() - t0
                cumulative += elapsed
                results[idx] = text
                if use_cache:
                    _save_cache(cache_dir, idx, text)
                print(f"  [page {idx+1:>3}]  {elapsed:5.1f}s  ({n_regions} regions)   cumulative: {cumulative:.1f}s")
        finally:
            try:
                detector.stop()
            except Exception:
                pass

    print("[runner] Post-processing …")
    raw_text = "\n\n".join(f"── Page {idx+1} ──\n{results[idx]}" for idx in page_indices)

    cleaned = clean_glmocr_output(raw_text)
    if table_format == "raw":
        final = cleaned
    else:
        final = markdown_tables_to_ascii(DynamicTableCorrector().correct_ocr_output(cleaned))

    out_path.write_text(final, encoding="utf-8")

    elapsed = time.time() - t_start
    mins, secs = divmod(int(elapsed), 60)
    print(f"[runner] Done in {mins}m {secs}s  ({n / elapsed * 60:.1f} pages/min) | {len(final):,} chars → {out_path}")
    if use_cache:
        print(f"[runner] Cache: {cache_dir}")
    return final


def _parse_page_range(s: str) -> tuple[int, int]:
    if "-" in s:
        a, b = s.split("-", 1)
        return int(a.strip()), int(b.strip())
    p = int(s.strip())
    return p, p


def main() -> None:
    ap = argparse.ArgumentParser(description="OCR runner — PP-DocLayoutV3 + GLM-OCR per-crop via vLLM")
    ap.add_argument("pdf")
    ap.add_argument("--out",             default=None)
    ap.add_argument("--dpi",             type=int, default=150)
    ap.add_argument("--jpeg",            type=int, default=85, dest="jpeg_quality")
    ap.add_argument("--no-cache",        action="store_true")
    ap.add_argument("--cache-dir",       default=None)
    ap.add_argument("--pages",           default=None)
    ap.add_argument("--layout-device",   default="cpu", dest="layout_device",
                    choices=["cpu", "cuda", "cuda:0"])
    ap.add_argument("--save-vis",        action="store_true", dest="save_visualization")
    ap.add_argument("--max-model-len",   type=int, default=3984, dest="max_model_len",
                    help="vLLM max_model_len (3984 for GPU-only, 6000 with --cpu-offload-gb 2)")
    args = ap.parse_args()

    pdf_path = Path(args.pdf)
    if not pdf_path.exists():
        print(f"[ERROR] PDF not found: {pdf_path}")
        sys.exit(1)

    if not vllm_ocr_running():
        print(f"[ERROR] vLLM OCR not running at {VLLM_OCR_BASE}")
        sys.exit(1)
    if not model_available(MODEL):
        print(f"[ERROR] Model '{MODEL}' not served at {VLLM_OCR_BASE}")
        sys.exit(1)

    out_path = Path(args.out) if args.out else pdf_path.with_suffix(".glm.txt")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    process_pdf(
        pdf_path          = str(pdf_path),
        out_path          = out_path,
        dpi               = args.dpi,
        jpeg_quality      = args.jpeg_quality,
        use_cache         = not args.no_cache,
        cache_dir         = Path(args.cache_dir) if args.cache_dir else None,
        page_range        = _parse_page_range(args.pages) if args.pages else None,
        layout_device     = args.layout_device,
        save_visualization= args.save_visualization,
        max_model_len     = args.max_model_len,
    )


if __name__ == "__main__":
    main()
