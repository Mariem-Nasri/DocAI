#!/usr/bin/env python3
"""
lighton_runner.py
─────────────────────────────────────────────────────────────────────────────
OCR inference using lightonai/LightOnOCR-2-1B via HuggingFace transformers.

No official GPTQ/AWQ quantization exists under lightonai/ (only a community
GGUF that is incompatible with transformers). The base model weighs ~2 GB at
bfloat16 and fits comfortably within 4 GB VRAM.

Prerequisites:
  pip install git+https://github.com/huggingface/transformers
  pip install torch pillow pypdfium2 accelerate

Usage (library):
  from lighton_runner import run_ocr
  text = run_ocr("invoice.pdf", output_dir="ocr_out")
  text = run_ocr("scan.png",   output_dir="ocr_out")

Usage (CLI):
  python lighton_runner.py document.pdf
  python lighton_runner.py scan.png --output-dir ocr_out --dpi 200
  python lighton_runner.py document.pdf --cache-dir /mnt/models/lighton
─────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import torch
from PIL import Image

# ── Constants ──────────────────────────────────────────────────────────────────

_MODEL_ID = "lightonai/LightOnOCR-2-1B"

# Local cache so weights are downloaded once and reused across runs.
_DEFAULT_CACHE_DIR = Path(
    os.environ.get("LIGHTON_CACHE_DIR", str(Path.home() / ".cache" / "lighton_ocr"))
)

_DEFAULT_DPI = 150
_MAX_NEW_TOKENS = 2048

# ── Lazy model singleton ───────────────────────────────────────────────────────

_model = None
_processor = None
_device: str | None = None
_dtype: torch.dtype | None = None


def _load_model(cache_dir: Path = _DEFAULT_CACHE_DIR) -> None:
    """Load model and processor once; subsequent calls are no-ops."""
    global _model, _processor, _device, _dtype

    if _model is not None:
        return

    try:
        from transformers import LightOnOcrForConditionalGeneration, LightOnOcrProcessor
    except ImportError as exc:
        raise ImportError(
            "LightOnOcrForConditionalGeneration not found. "
            "Install transformers from source:\n"
            "  pip install git+https://github.com/huggingface/transformers"
        ) from exc

    _device = "cuda" if torch.cuda.is_available() else "cpu"
    _dtype  = torch.bfloat16 if _device == "cuda" else torch.float32

    if _device == "cpu":
        print("[lighton] WARNING: CUDA not available — running on CPU (very slow).", flush=True)

    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_str = str(cache_dir)

    hf_token = os.environ.get("HF_TOKEN") or os.environ.get("HUGGING_FACE_HUB_TOKEN") or None
    if not hf_token:
        print("[lighton] HF_TOKEN not set — downloads may be rate-limited.", flush=True)

    print(f"[lighton] Loading {_MODEL_ID}  ({_dtype} on {_device}) …", flush=True)
    t0 = time.time()

    _processor = LightOnOcrProcessor.from_pretrained(_MODEL_ID, cache_dir=cache_str, token=hf_token)
    _model = (
        LightOnOcrForConditionalGeneration.from_pretrained(
            _MODEL_ID,
            torch_dtype=_dtype,
            device_map="auto",
            cache_dir=cache_str,
            token=hf_token,
        )
        .eval()
    )

    print(f"[lighton] Model ready in {time.time() - t0:.1f}s  (device={_device})", flush=True)


# ── Unload model (free VRAM after OCR is done) ────────────────────────────────

def unload_model() -> None:
    """Delete the in-process model and release GPU memory."""
    global _model, _processor, _device, _dtype
    if _model is None:
        return
    del _model
    del _processor
    _model = _processor = _device = _dtype = None
    try:
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            torch.cuda.synchronize()
    except Exception:
        pass
    print("[lighton] Model unloaded — VRAM released.", flush=True)


# ── Single-image inference ─────────────────────────────────────────────────────

def _ocr_image(img: Image.Image) -> str:
    """Run one forward pass on a PIL image and return the extracted text."""
    conversation = [
        {"role": "user", "content": [{"type": "image", "image": img}]}
    ]
    inputs = _processor.apply_chat_template(
        conversation,
        add_generation_prompt=True,
        tokenize=True,
        return_dict=True,
        return_tensors="pt",
    )
    inputs = {
        k: v.to(device=_device, dtype=_dtype) if v.is_floating_point() else v.to(_device)
        for k, v in inputs.items()
    }

    with torch.inference_mode():
        output_ids = _model.generate(
            **inputs,
            max_new_tokens=_MAX_NEW_TOKENS,
            do_sample=False,
            temperature=1.0,
            repetition_penalty=1.0,
        )

    # Decode only the newly generated tokens (strip the echoed prompt).
    new_ids = output_ids[0, inputs["input_ids"].shape[1]:]
    return _processor.decode(new_ids, skip_special_tokens=True).strip()


# ── PDF rendering ──────────────────────────────────────────────────────────────

def _pdf_to_images(pdf_path: str, dpi: int) -> list[Image.Image]:
    """Render every page of a PDF to a PIL RGB image using pypdfium2."""
    import pypdfium2 as pdfium

    scale = dpi / 72.0  # pypdfium2's default unit is 72 DPI
    pdf = pdfium.PdfDocument(pdf_path)
    images: list[Image.Image] = []
    try:
        for page in pdf:
            bitmap = page.render(scale=scale, rotation=0)
            images.append(bitmap.to_pil().convert("RGB"))
            page.close()
    finally:
        pdf.close()
    return images


# ── Public entry point ─────────────────────────────────────────────────────────

def run_ocr(
    input_path: str | Path,
    output_dir: str | Path,
    *,
    dpi: int = _DEFAULT_DPI,
    model_cache_dir: Path | None = None,
) -> str:
    """
    Run LightOnOCR-2-1B on an image or PDF file.

    Parameters
    ----------
    input_path      : Path to a PNG/JPG image or a PDF.
    output_dir      : Folder where the <stem>.lighton.txt result is written.
    dpi             : Rendering resolution for PDF pages (default 150).
    model_cache_dir : Local folder for model weights; defaults to
                      ~/.cache/lighton_ocr or $LIGHTON_CACHE_DIR.

    Returns
    -------
    str : Full extracted text.  Multi-page documents have pages separated by
          '### Page N' headers.
    """
    input_path = Path(input_path)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    cache_dir = model_cache_dir if model_cache_dir is not None else _DEFAULT_CACHE_DIR
    _load_model(cache_dir)

    suffix = input_path.suffix.lower()

    if suffix == ".pdf":
        print(f"[lighton] Rendering PDF: {input_path.name}  @ {dpi} DPI …", flush=True)
        images = _pdf_to_images(str(input_path), dpi=dpi)
    elif suffix in {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}:
        images = [Image.open(input_path).convert("RGB")]
    else:
        raise ValueError(f"Unsupported file type: {suffix!r}. Pass a PDF or image.")

    n = len(images)
    parts: list[str] = []
    t_start = time.time()
    dt_start = datetime.now()
    print(f"[lighton] Start  {dt_start.strftime('%H:%M:%S')}  ({n} page{'s' if n > 1 else ''})", flush=True)

    for i, img in enumerate(images, 1):
        dt_page = datetime.now()
        print(f"[lighton] Page {i}/{n}  started at {dt_page.strftime('%H:%M:%S')} …", flush=True)
        t0 = time.time()
        text = _ocr_image(img)
        img.close()
        elapsed = time.time() - t0
        print(f"[lighton] Page {i}/{n}  done in {elapsed:.1f}s  (finished {datetime.now().strftime('%H:%M:%S')})", flush=True)

        _sep = "=" * 30
        parts.append(f"{_sep}\nPAGE {i}\n{_sep}\n{text}")

    full_text = "\n\n".join(parts)

    out_file = output_dir / (input_path.stem + ".lighton.txt")
    out_file.write_text(full_text, encoding="utf-8")

    total = time.time() - t_start
    dt_end = datetime.now()
    print(
        f"[lighton] Done  {dt_end.strftime('%H:%M:%S')}  —  total {total:.1f}s"
        f"  ({total / n:.1f}s/page avg)  → {out_file}",
        flush=True,
    )
    return full_text


# ── CLI ────────────────────────────────────────────────────────────────────────

def _main() -> None:
    ap = argparse.ArgumentParser(
        description="LightOnOCR-2-1B — end-to-end OCR for images and PDFs"
    )
    ap.add_argument("input", help="Path to image (PNG/JPG/…) or PDF")
    ap.add_argument(
        "--output-dir", "-o", default=".",
        help="Folder to write the .txt output (default: current directory)",
    )
    ap.add_argument(
        "--dpi", type=int, default=_DEFAULT_DPI,
        help=f"PDF rendering DPI (default: {_DEFAULT_DPI})",
    )
    ap.add_argument(
        "--cache-dir", default=None,
        help=f"Local model cache folder (default: {_DEFAULT_CACHE_DIR})",
    )
    args = ap.parse_args()

    input_path = Path(args.input)
    if not input_path.exists():
        print(f"[ERROR] File not found: {input_path}", file=sys.stderr)
        sys.exit(1)

    cache_dir = Path(args.cache_dir) if args.cache_dir else None
    run_ocr(input_path, args.output_dir, dpi=args.dpi, model_cache_dir=cache_dir)


if __name__ == "__main__":
    _main()
