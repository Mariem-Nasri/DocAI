"""
pipeline_runner.py
──────────────────────────────────────────────────────────────────────────────
Runs the full 3-phase extraction pipeline in a background thread.

Architecture:
  1. OCR (cached by PDF hash — zero cost on re-upload)
  2. Phase 1: Document Map  (1 LLM call, shared across all keys)
  3. Phase 2: Parallel key extraction  (6 workers, staggered starts)
  4. Phase 3: Validator  (per-key, format check first)

No embedding index. No sentence-transformers. All LLM-based extraction.

For financial data security → set backend="ollama" in upload request.
  All inference runs locally with qwen2.5:7b. Nothing leaves the machine.
"""

import sys
import os
import json
import time
import hashlib
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import uuid
from database import update_document, get_document, create_notification
from email_service import notify_user_doc_complete, notify_user_doc_error
from prometheus_client import Counter, Gauge, Histogram


import re as _re

# ── TATR model cache (loaded once, reused across requests) ────────────────────
_tatr_det_proc     = None
_tatr_det_model    = None
_tatr_struct_proc  = None
_tatr_struct_model = None
_tatr_lock         = threading.Lock()

def _get_tatr_models():
    global _tatr_det_proc, _tatr_det_model, _tatr_struct_proc, _tatr_struct_model
    if _tatr_det_model is None:
        with _tatr_lock:
            if _tatr_det_model is None:
                from transformers import AutoImageProcessor, TableTransformerForObjectDetection
                _tatr_det_proc  = AutoImageProcessor.from_pretrained(
                    "microsoft/table-transformer-detection")
                _tatr_det_model = TableTransformerForObjectDetection.from_pretrained(
                    "microsoft/table-transformer-detection")
                _tatr_det_model.eval()
                _tatr_struct_proc  = AutoImageProcessor.from_pretrained(
                    "microsoft/table-transformer-structure-recognition")
                _tatr_struct_model = TableTransformerForObjectDetection.from_pretrained(
                    "microsoft/table-transformer-structure-recognition")
                _tatr_struct_model.eval()
                print("[tatr] detection + structure models loaded", flush=True)
    return _tatr_det_proc, _tatr_det_model, _tatr_struct_proc, _tatr_struct_model

docs_processed  = Counter("docai_documents_processed_total", "Documents processed", ["status"])
pipeline_errors = Counter("docai_document_errors_total", "Document processing errors", ["stage"])
ocr_duration    = Histogram("docai_ocr_duration_seconds", "OCR processing time in seconds")
pipeline_duration = Histogram("docai_pipeline_duration_seconds", "Full pipeline duration")
pipeline_step_duration = Histogram("docai_pipeline_step_duration_seconds", "Duration of each pipeline step", ["step"])
docs_in_progress = Gauge("docai_documents_in_progress", "Documents currently processing")
ocr_cache_hits   = Counter("docai_ocr_cache_hits_total", "OCR cache hits")
ocr_cache_misses = Counter("docai_ocr_cache_misses_total", "OCR cache misses")
glm_tokens_total = Gauge("docai_glm_tokens_total", "Total GLM-OCR tokens consumed (persistent)")
glm_cost_total   = Gauge("docai_glm_cost_usd_total", "Total GLM-OCR spend in USD (persistent)")


def _sync_glm_gauges():
    """Set GLM gauges from DB totals so values survive container restarts."""
    try:
        from database import get_stats
        s = get_stats(is_admin=True)
        glm_tokens_total.set(s.get("total_ocr_tokens", 0))
        glm_cost_total.set(s.get("total_ocr_cost", 0.0))
    except Exception:
        pass


# ── Project paths ─────────────────────────────────────────────────────────────
PROJ_ROOT      = Path(__file__).parent.parent
OCR_OUTPUT_DIR = PROJ_ROOT / "data" / "ocr_cache"
PIPELINE_ROOT  = PROJ_ROOT / "pipeline"

OCR_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

for p in [str(PROJ_ROOT), str(PIPELINE_ROOT)]:
    if p not in sys.path:
        sys.path.insert(0, p)

# ── Tuning ────────────────────────────────────────────────────────────────────
# Ollama server runs with OLLAMA_NUM_PARALLEL=1 (single GPU) — concurrent client
# requests just queue server-side while each one's own timeout clock keeps running,
# causing spurious "[llm:*] timeout" failures. Serialize until the server is
# configured for true multi-request parallelism.
MAX_PARALLEL_KEYS  = 1
WORKER_START_DELAY = 1.0   # stagger launches to spread token consumption over time

_pipeline_fns = None


# ── Bbox annotation helpers ────────────────────────────────────────────────────

def _parse_page_num(found_in) -> int | None:
    """Return the first integer page number from a found_in value."""
    for item in ([found_in] if isinstance(found_in, str) else (found_in or [])):
        m = _re.search(r'\d+', str(item))
        if m:
            return int(m.group())
    return None


def _merge_bboxes(bboxes: list[list]) -> list:
    """Merge multiple [x1,y1,x2,y2] boxes into one bounding box."""
    x1 = min(b[0] for b in bboxes)
    y1 = min(b[1] for b in bboxes)
    x2 = max(b[2] for b in bboxes)
    y2 = max(b[3] for b in bboxes)
    return [x1, y1, x2, y2]


def _find_word_bbox(value: str, regions: list[dict]) -> list | None:
    """Search word-level doctr regions for the value and return a merged bbox.

    Splits the value into significant tokens, finds each token in the word list,
    and merges the bboxes of all matched words into one rectangle.
    """
    if not value or not regions:
        return None
    needle = str(value).lower().strip()
    # Tokens: alphanumeric runs of length >= 3
    tokens = [t for t in _re.split(r'[^a-z0-9]+', needle) if len(t) >= 3]
    if not tokens:
        return None

    word_regions = [r for r in regions if r.get("type") == "word" and r.get("bbox")]
    if not word_regions:
        return None

    matched: list[list] = []
    for token in tokens[:6]:  # first 6 significant tokens is enough
        for r in word_regions:
            if token in r["content"].lower():
                matched.append(r["bbox"])
                break  # one match per token

    if not matched:
        return None
    return _merge_bboxes(matched)


def _match_region_index(value: str, regions: list[dict]) -> int | None:
    """Return the index of the first block-level region containing value, or None."""
    if not value or not regions:
        return None
    needle = str(value).lower().strip()
    words  = [w for w in needle.split() if len(w) >= 4]
    block_regions = [(i, r) for i, r in enumerate(regions) if r.get("type") != "word"]
    for snippet in filter(None, [needle, needle[:30], needle[:15]]):
        for i, region in block_regions:
            if snippet in region.get("content", "").lower():
                return i
    for word in words:
        for i, region in block_regions:
            if word in region.get("content", "").lower():
                return i
    return None


def _find_table_bboxes_tatr(
    pdf_path: str,
    page_num: int,
    approx_bbox: list | None = None,
    expected_rows: int = 0,
) -> list[list] | None:
    """Two-step TATR: detect exact table boundary, then get per-row bboxes.

    Step 1 — table detection on a loose crop (approx_bbox + 40% bottom padding).
              Returns precise table bbox, stopping at table edges (no SUMMARY bleed).
    Step 2 — structure recognition on the exact detected crop.
              Returns per-row normalised bboxes sorted top-to-bottom.
    """
    try:
        import torch
        from PIL import Image

        path = Path(pdf_path)
        if path.suffix.lower() in {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}:
            img = Image.open(pdf_path).convert("RGB")
        elif path.suffix.lower() == ".pdf":
            from glm_ocr import _pdf_to_b64_images
            _, _, pil_images = _pdf_to_b64_images(pdf_path, dpi=150)
            if not pil_images or page_num > len(pil_images):
                return None
            img = pil_images[page_num - 1]
        else:
            return None

        img_w, img_h = img.size
        det_proc, det_model, struct_proc, struct_model = _get_tatr_models()

        # ── Step 1: table detection on a loose region ────────────────────────
        if approx_bbox:
            pad_x = int(img_w * 0.05)
            dx1 = max(0, int(approx_bbox[0] * img_w) - pad_x)
            dy1 = max(0, int(approx_bbox[1] * img_h) - int(img_h * 0.02))
            dx2 = min(img_w, int(approx_bbox[2] * img_w) + pad_x)
            # Extend bottom generously so all rows are visible for detection
            dy2 = min(img_h, int(min(1.0, approx_bbox[3] + 0.40) * img_h))
            det_crop = img.crop((dx1, dy1, dx2, dy2))
        else:
            det_crop, dx1, dy1 = img, 0, 0

        det_inputs = det_proc(images=det_crop, return_tensors="pt")
        with torch.no_grad():
            det_outputs = det_model(**det_inputs)

        det_h, det_w = det_crop.size[1], det_crop.size[0]
        det_results = det_proc.post_process_object_detection(
            det_outputs, threshold=0.5,
            target_sizes=torch.tensor([[det_h, det_w]]),
        )[0]

        if len(det_results["boxes"]) == 0:
            print("[tatr] no table detected — skipping", flush=True)
            return None

        # When approx_bbox is given, prefer the detection that overlaps most
        # with the expected region — avoids picking up bordered title boxes
        if approx_bbox:
            # approx_bbox in full-image normalised coords → pixel coords in det_crop
            ab_x1 = max(0, int(approx_bbox[0] * img_w) - dx1)
            ab_y1 = max(0, int(approx_bbox[1] * img_h) - dy1)
            ab_x2 = min(det_w, int(approx_bbox[2] * img_w) - dx1)
            ab_y2 = min(det_h, int(approx_bbox[3] * img_h) - dy1)

            def _iou_area(box):
                bx1, by1, bx2, by2 = box.tolist()
                ix1 = max(bx1, ab_x1); iy1 = max(by1, ab_y1)
                ix2 = min(bx2, ab_x2); iy2 = min(by2, ab_y2)
                inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
                return inter

            overlaps = [_iou_area(b) for b in det_results["boxes"]]
            # Combine score with overlap: boxes with zero overlap are heavily penalised
            scores = det_results["scores"].tolist()
            combined = [s * (1.0 if ov > 0 else 0.1) for s, ov in zip(scores, overlaps)]
            best = combined.index(max(combined))
        else:
            best = det_results["scores"].argmax().item()

        tx1, ty1, tx2, ty2 = det_results["boxes"][best].tolist()
        # Convert detection-crop coords → full-image pixel coords
        tx1 += dx1;  ty1 += dy1;  tx2 += dx1;  ty2 += dy1

        # ── Step 2: structure recognition on the exact table crop ────────────
        pad = 8
        sx1 = max(0, int(tx1) - pad);  sy1 = max(0, int(ty1) - pad)
        sx2 = min(img_w, int(tx2) + pad);  sy2 = min(img_h, int(ty2) + pad)
        struct_crop = img.crop((sx1, sy1, sx2, sy2))

        struct_inputs = struct_proc(images=struct_crop, return_tensors="pt")
        with torch.no_grad():
            struct_outputs = struct_model(**struct_inputs)

        sc_h, sc_w = struct_crop.size[1], struct_crop.size[0]
        struct_results = struct_proc.post_process_object_detection(
            struct_outputs, threshold=0.3,
            target_sizes=torch.tensor([[sc_h, sc_w]]),
        )[0]

        # Table bounds from detection (normalised)
        table_x1_norm = tx1 / img_w
        table_x2_norm = tx2 / img_w
        table_y1_norm = ty1 / img_h

        id2label = struct_model.config.id2label
        data_row_bboxes: list[list] = []   # "table row" only — used for fallback count
        row_bboxes: list[list] = []        # all rows incl. column header
        for label_id, box in zip(struct_results["labels"], struct_results["boxes"]):
            label = id2label.get(label_id.item(), "")
            is_data_row   = "table row"           in label.lower()
            is_header_row = "table column header" in label.lower()
            if is_data_row or is_header_row:
                _bx1, by1, _bx2, by2 = box.tolist()
                bbox = [
                    max(0.0, min(1.0, table_x1_norm)),
                    max(0.0, min(1.0, (sy1 + by1) / img_h)),
                    max(0.0, min(1.0, table_x2_norm)),
                    max(0.0, min(1.0, (sy1 + by2) / img_h)),
                ]
                row_bboxes.append(bbox)
                if is_data_row:
                    data_row_bboxes.append(bbox)

        row_bboxes.sort(key=lambda b: b[1])

        # Fallback: compare only DATA rows against expected — TATR header doesn't count.
        # Use max(ty2, approx_bbox bottom) so the split covers rows TATR missed.
        table_y2_norm = ty2 / img_h
        if approx_bbox and approx_bbox[3] > table_y2_norm:
            table_y2_norm = min(1.0, approx_bbox[3])
        if expected_rows > 0 and len(data_row_bboxes) < expected_rows:
            n = expected_rows
            step = (table_y2_norm - table_y1_norm) / n
            row_bboxes = [
                [table_x1_norm, table_y1_norm + i * step,
                 table_x2_norm, table_y1_norm + (i + 1) * step]
                for i in range(n)
            ]

        # Synthesize header row from gap between detected table top and first data row
        if row_bboxes:
            gap = row_bboxes[0][1] - table_y1_norm
            if gap > 0.005:
                row_bboxes.insert(0, [table_x1_norm, table_y1_norm, table_x2_norm, row_bboxes[0][1]])

        # Snap adjacent row boundaries to midpoint — eliminates TATR overlap artifacts
        for i in range(len(row_bboxes) - 1):
            mid = (row_bboxes[i][3] + row_bboxes[i + 1][1]) / 2
            row_bboxes[i][3] = mid
            row_bboxes[i + 1][1] = mid
        px = 1.0 / img_h  # 1-pixel inset for crisp visual separation
        for bbox in row_bboxes:
            bbox[1] += px
            bbox[3] -= px

        print(f"[tatr] {len(row_bboxes)} rows detected for page {page_num}", flush=True)
        return row_bboxes if row_bboxes else None

    except Exception as e:
        print(f"[tatr] failed: {e}", flush=True)
        return None


def _find_table_approx_bbox(
    headers: list, rows: list, regions: list[dict], table_title: str | None = None
) -> list | None:
    """Return a single merged bbox from matched header/cell tokens — used as
    the crop hint for TATR detection.

    If table_title is provided, its position in word regions is used as an
    anchor so tokens are matched only at/below that y-position.  This lets
    the ITEMS table and the SUMMARY table (which share column names) be
    disambiguated cleanly.
    """
    word_regions = [r for r in regions if r.get("type") == "word" and r.get("bbox")]
    if not word_regions:
        return None

    # Find y-anchor from table_title (e.g. "SUMMARY" or "ITEMS")
    title_anchor_y: float | None = None
    if table_title:
        title_tokens = [t for t in _re.split(r'\W+', table_title.lower()) if len(t) >= 3]
        for tt in title_tokens:
            for r in word_regions:
                if tt in r["content"].lower():
                    title_anchor_y = r["bbox"][1]
                    break
            if title_anchor_y is not None:
                break

    all_texts = list(str(h) for h in (headers or []))
    for row in (rows or []):
        if isinstance(row, dict):
            all_texts.extend(str(v) for v in row.values() if v)
    seen: set[str] = set()
    tokens: list[str] = []
    for text in all_texts:
        for t in _re.split(r'[^a-z0-9]+', str(text).lower()):
            if len(t) >= 4 and t not in seen:
                seen.add(t); tokens.append(t)
        if len(tokens) >= 30:
            break

    if not tokens:
        # No usable tokens — fall back to title anchor alone
        if title_anchor_y is not None:
            return [0.0, title_anchor_y, 1.0, min(1.0, title_anchor_y + 0.20)]
        return None

    matched = []
    for token in tokens:
        for r in word_regions:
            if _re.search(r'\b' + _re.escape(token) + r'\b', r["content"].lower()):
                matched.append(r["bbox"]); break

    # When a title anchor exists, keep only matches at/below it
    if title_anchor_y is not None and matched:
        below = [b for b in matched if b[1] >= title_anchor_y - 0.01]
        if below:
            matched = below

    if not matched:
        if title_anchor_y is not None:
            return [0.0, title_anchor_y, 1.0, min(1.0, title_anchor_y + 0.20)]
        return None

    if len(matched) > 3:
        median_y = sorted(b[1] for b in matched)[len(matched) // 2]
        matched = [b for b in matched if abs(b[1] - median_y) < 0.40]

    merged = _merge_bboxes(matched) if matched else None
    if merged is None:
        return None

    # When anchored on a table title, expand to near-full page width so the
    # detection crop is wide enough for TATR to see the full table.
    if title_anchor_y is not None:
        merged = [
            min(merged[0], 0.02),
            title_anchor_y,
            max(merged[2], 0.98),
            max(merged[3], title_anchor_y + 0.12),
        ]
    return merged


def _annotate_with_bboxes(results: list[dict], pdf_path: str) -> None:
    """Add 'highlight' field to each result dict using the regions sidecar file.

    When z.ai returns exact bbox coordinates they are used directly.
    For scanned documents where z.ai provides no bbox, an approximate
    horizontal band is derived from the block's reading-order position.
    The 'approximate' flag lets the frontend render it with a different style.
    """
    regions_file = OCR_OUTPUT_DIR / f"{Path(pdf_path).stem}.glm.regions.json"
    if not regions_file.exists():
        return
    try:
        regions_data: dict[str, list] = json.loads(regions_file.read_text(encoding="utf-8"))
    except Exception:
        return

    for result in results:
        # 'page' field is the authoritative page number; fall back to parsing found_in
        page = result.get("page") or _parse_page_num(result.get("found_in"))
        page_int = int(page) if page else None
        page_regions = regions_data.get(str(page_int), []) if page_int else []

        # ── Table fields: TATR two-step pipeline ─────────────────────────────
        is_table = result.get("found_in") == "table" or isinstance(result.get("rows"), list)
        if is_table:
            search_page = page_int or 1
            approx = _find_table_approx_bbox(
                result.get("headers") or [],
                result.get("rows") or [],
                page_regions or regions_data.get(str(search_page), []),
                table_title=result.get("table_title"),
            )
            expected_rows = len(result.get("rows") or [])
            table_bboxes = _find_table_bboxes_tatr(pdf_path, search_page, approx, expected_rows)
            if table_bboxes:
                result["highlight"] = {"page": search_page, "bboxes": table_bboxes}
            elif approx:
                result["highlight"] = {"page": search_page, "bbox": approx}
            continue

        value = result.get("value")
        if value is None:
            continue

        if isinstance(value, list):
            try:
                value = list(value[0].values())[0]
            except Exception:
                value = None

        str_value = str(value or "")
        if not str_value:
            continue

        # When the LLM didn't return a page number, search every page's regions
        # for the value instead of guessing page 1 — the answer may live anywhere.
        candidate_pages = [page_int] if page_int else sorted(
            (int(p) for p in regions_data.keys() if p.isdigit()), key=int
        )

        for candidate in candidate_pages:
            candidate_regions = regions_data.get(str(candidate), [])
            if not candidate_regions:
                continue

            # 1. Try word-level doctr bbox with various text fallbacks
            word_bbox = None
            for query in [result.get("value_original"), str_value, result.get("value_raw")]:
                if query:
                    word_bbox = _find_word_bbox(str(query), candidate_regions)
                    if word_bbox:
                        break

            if word_bbox:
                result["highlight"] = {"page": candidate, "bbox": word_bbox}
                break

            # 2. Fall back to block-level match + content-weighted position estimate
            idx = None
            for query in [result.get("value_original"), str_value, result.get("value_raw")]:
                if query:
                    idx = _match_region_index(str(query), candidate_regions)
                    if idx is not None:
                        break

            if idx is None:
                continue

            region = candidate_regions[idx]
            if region.get("bbox"):
                result["highlight"] = {"page": candidate, "bbox": region["bbox"]}
            else:
                block_regions = [r for r in candidate_regions if r.get("type") != "word"]
                n_blocks  = max(len(block_regions), 1)
                block_idx = next((i for i, r in enumerate(block_regions) if r is region), 0)
                # Uniform spacing avoids the huge-table compression problem where a single
                # long table block dominates character counts and squashes all earlier blocks
                # into a tiny band at the top of the page.
                cum_top = block_idx / n_blocks
                cum_bot = (block_idx + 1) / n_blocks
                y_c = (cum_top + cum_bot) / 2
                pad = max(0.025, 0.4 / n_blocks)
                result["highlight"] = {
                    "page": candidate,
                    "bbox": [0.03, max(0.0, y_c - pad), 0.97, min(1.0, y_c + pad)],
                    "approximate": True,
                }
            break


# ── PDF hash cache ────────────────────────────────────────────────────────────

def _pdf_hash(pdf_path: str) -> str:
    """MD5 of first 1 MB — fast fingerprint, unique per PDF content."""
    h = hashlib.md5()
    with open(pdf_path, "rb") as f:
        h.update(f.read(1_048_576))
    return h.hexdigest()[:10]


_PIPELINE_VERSION_GLM = "v1-glm"


def _ocr_cached_path(pdf_path: str) -> Path:
    stem = Path(pdf_path).stem
    hsh  = _pdf_hash(pdf_path)
    return OCR_OUTPUT_DIR / f"{stem}_{hsh}_{_PIPELINE_VERSION_GLM}_full_report.txt"


def _run_glm(pdf_path: str, out_path: Path) -> tuple[str, int, float]:
    """Call the GLM-OCR cloud API. Returns (text, tokens, cost_usd)."""
    import sys as _sys
    ocr_root = str(PROJ_ROOT / "experiments" / "ocr")
    if ocr_root not in _sys.path:
        _sys.path.insert(0, ocr_root)
    from glm_ocr import run_ocr as _glm_run_ocr

    text = _glm_run_ocr(pdf_path, output_dir=str(out_path.parent))
    out_path.write_text(text, encoding="utf-8")

    # Read cost metadata written by run_ocr as a sidecar file.
    meta_file = out_path.parent / (Path(pdf_path).stem + ".glm.meta.json")
    tokens, cost_usd = 0, 0.0
    try:
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        tokens   = meta.get("tokens", 0)
        cost_usd = meta.get("cost_usd", 0.0)
    except Exception:
        pass

    return text, tokens, cost_usd


# ── Pipeline helpers ──────────────────────────────────────────────────────────

def _get_pipeline():
    global _pipeline_fns
    if _pipeline_fns is None:
        from core.llm_client import get_or_build_clients
        from run_pipeline    import load_inputs, extract_one
        import agents.agent_document_map as doc_map_mod
        _pipeline_fns = (get_or_build_clients, load_inputs, extract_one, doc_map_mod)
    return _pipeline_fns


# ── Main runner ───────────────────────────────────────────────────────────────

def run_full_pipeline(
    doc_id:       str,
    pdf_path:     str,
    keys_path:    str,
    backend:      str  = "groq",
    groq_api_key: str  = "",
    doc_type:     str  = "loan",
    role:         str  = "banking",
    ollama_model: str  = "",
):
    docs_in_progress.inc()
    _failed_phase = "ocr"  # tracks which phase caused the error
    _stats = {"ocr_seconds": 0.0, "document_map_seconds": 0.0, "keys": []}
    try:
        _pipeline_start = time.time()

        if groq_api_key:
            os.environ["GROQ_API_KEY"] = groq_api_key

        # ══════════════════════════════════════════════════════════════════
        # STEP 1 — OCR  (skipped when same PDF content already processed)
        # ══════════════════════════════════════════════════════════════════
        update_document(doc_id, {
            "status": "processing", "pipeline_step": "ocr_processing", "progress": 5,
        })

        ocr_out = _ocr_cached_path(pdf_path)

        ocr_tokens, ocr_cost = 0, 0.0
        _ocr_start = time.time()
        if not ocr_out.exists():
            ocr_cache_misses.inc()
            with ocr_duration.time():
                _, ocr_tokens, ocr_cost = _run_glm(pdf_path, ocr_out)
            _sync_glm_gauges()
        else:
            ocr_cache_hits.inc()
            # Read cost from existing sidecar if available
            meta_file = ocr_out.parent / (Path(pdf_path).stem + ".glm.meta.json")
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
                ocr_tokens = meta.get("tokens", 0)
                ocr_cost   = meta.get("cost_usd", 0.0)
            except Exception:
                pass

            # Cache hit means z.ai/run_ocr never ran, so the doctr regions sidecar
            # (used for highlight bboxes) may never have been generated for this
            # filename. Backfill it now — cheap, local-only, no z.ai call.
            regions_file = OCR_OUTPUT_DIR / f"{Path(pdf_path).stem}.glm.regions.json"
            if not regions_file.exists():
                try:
                    import sys as _sys
                    ocr_root = str(PROJ_ROOT / "experiments" / "ocr")
                    if ocr_root not in _sys.path:
                        _sys.path.insert(0, ocr_root)
                    from glm_ocr import run_doctr_only as _run_doctr_only
                    _run_doctr_only(pdf_path, output_dir=str(OCR_OUTPUT_DIR))
                except Exception as e:
                    print(f"  [pipeline] doctr backfill failed: {e}", flush=True)

        if not ocr_out.exists():
            raise RuntimeError(f"OCR output not found: {ocr_out}")

        _stats["ocr_seconds"] = round(time.time() - _ocr_start, 2)

        ocr_text    = ocr_out.read_text(encoding="utf-8")
        total_pages = ocr_text.count("\nPAGE ") + (1 if ocr_text.startswith("PAGE ") else 0)

        update_document(doc_id, {
            "ocr_path": str(ocr_out), "total_pages": total_pages,
            "pipeline_step": "ocr_done", "progress": 20,
            "ocr_tokens": ocr_tokens, "ocr_cost": ocr_cost,
        })
        _failed_phase = "agents"  # past OCR — any further error is an agent failure

        # ══════════════════════════════════════════════════════════════════
        # STEP 2 — LLM Clients
        # ══════════════════════════════════════════════════════════════════
        update_document(doc_id, {"pipeline_step": "initializing_agents", "progress": 25})

        get_or_build_clients, load_inputs, extract_one, doc_map_mod = _get_pipeline()

        ocr_text_clean, keys = load_inputs(Path(ocr_out), Path(keys_path))

        update_document(doc_id, {
            "total_keys": len(keys),
            "pipeline_step": "initializing_agents",
            "progress": 30,
        })

        clients = get_or_build_clients(backend=backend)

        # ══════════════════════════════════════════════════════════════════
        # STEP 3 — Phase 1: Document Map  (1 LLM call)
        # ══════════════════════════════════════════════════════════════════
        update_document(doc_id, {"pipeline_step": "building_document_map", "progress": 35})

        _docmap_start = time.time()
        with pipeline_step_duration.labels(step="document_map").time():
            doc_map = doc_map_mod.build_document_map(ocr_text_clean, clients["doc_map"])
        _stats["document_map_seconds"] = round(time.time() - _docmap_start, 2)

        update_document(doc_id, {"pipeline_step": "document_map_ready", "progress": 45})

        # ══════════════════════════════════════════════════════════════════
        # STEP 4 — Phase 2: Extract keys IN PARALLEL
        # ══════════════════════════════════════════════════════════════════
        update_document(doc_id, {"pipeline_step": "extracting_fields", "progress": 50})

        n_keys           = len(keys)
        progress_per_key = 40.0 / max(n_keys, 1)
        results_map      = {}
        processed_count  = 0
        lock             = threading.Lock()

        max_workers = 1 if backend == "groq" else MAX_PARALLEL_KEYS
        if backend == "groq":
            print("  [pipeline] Groq backend: limiting parallel key workers to 1 to reduce rate-limit failures")

        def process_key(args):
            nonlocal processed_count
            i, key_def, delay = args
            if delay > 0:
                time.sleep(delay)
            _key_start = time.time()
            try:
                result = extract_one(key_def, doc_map, ocr_text_clean, clients, doc_type)
            except Exception as e:
                result = {
                    "keyName":   key_def.get("keyName", f"key_{i}"),
                    "value":     None,
                    "score":     0.0,
                    "reason":    f"Error: {str(e)[:120]}",
                    "description": "",
                    "rule_context": None,
                    "found_in":  "error",
                    "_debug":    {"error": str(e)},
                }
            key_seconds = round(time.time() - _key_start, 2)
            with lock:
                processed_count += 1
                _stats["keys"].append({"i": i, "keyName": result.get("keyName", key_def.get("keyName", f"key_{i}")), "seconds": key_seconds})
                update_document(doc_id, {
                    "processed_keys": processed_count,
                    "progress": round(50 + processed_count * progress_per_key, 1),
                })
            return i, result

        tasks = [
            (i, kd, (i % max_workers) * WORKER_START_DELAY)
            for i, kd in enumerate(keys)
        ]

        with pipeline_step_duration.labels(step="key_extraction").time():
            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                futures = {pool.submit(process_key, t): t[0] for t in tasks}
                for future in as_completed(futures):
                    i, result = future.result()
                    results_map[i] = result

        results = [results_map[i] for i in range(n_keys)]
        _stats["keys"].sort(key=lambda k: k.pop("i"))

        # Annotate each result with bbox coordinates from the regions sidecar
        # so the frontend can draw highlight rectangles on the document viewer.
        _annotate_with_bboxes(results, pdf_path)

        # ══════════════════════════════════════════════════════════════════
        # STEP 5 — Save results
        # ══════════════════════════════════════════════════════════════════
        update_document(doc_id, {"pipeline_step": "saving_results", "progress": 95})

        results_file = Path(keys_path).parent / "results.json"
        clean = []
        for r in results:
            entry = {k: v for k, v in r.items() if k != "_debug"}
            debug = r.get("_debug") or {}
            entry["agent_used"]   = entry.get("found_in") or "llm"
            entry["llm_calls"]    = debug.get("llm_calls", 0)
            entry["section"]      = entry.get("section", "")
            # highlight field is already set by _annotate_with_bboxes (or absent)
            clean.append(entry)
        with pipeline_step_duration.labels(step="save_results").time():
            results_file.write_text(json.dumps(clean, indent=2, ensure_ascii=False))

        scores   = [r.get("score") or 0 for r in clean]
        avg_conf = round(sum(scores) / max(len(scores), 1), 3)

        pipeline_duration.observe(time.time() - _pipeline_start)
        docs_processed.labels(status="success").inc()

        _stats["total_seconds"] = round(time.time() - _pipeline_start, 2)

        update_document(doc_id, {
            "status":         "completed",
            "pipeline_step":  "completed",
            "progress":       100,
            "completed_at":   datetime.utcnow().isoformat(),
            "results_path":   str(results_file),
            "avg_confidence": avg_conf,
            "pipeline_stats": json.dumps(_stats),
        })

        # Notify user
        try:
            doc = get_document(doc_id)
            if doc and doc.get("user_email"):
                user_email = doc["user_email"]
                doc_name   = doc.get("name", doc_id)
                if doc.get("notify_email"):
                    notify_user_doc_complete(user_email, user_email.split("@")[0], doc_name, doc_id)
                create_notification({
                    "id":         str(uuid.uuid4()),
                    "user_email": user_email,
                    "title":      "Document processing complete",
                    "message":    f'"{doc_name}" has been successfully processed. View your results now.',
                    "type":       "success",
                    "created_at": datetime.utcnow().isoformat(),
                })
        except Exception:
            pass

    except Exception as exc:
        docs_processed.labels(status="error").inc()
        pipeline_errors.labels(stage="full_pipeline").inc()

        update_document(doc_id, {
            "status":        "error",
            "pipeline_step": f"error_{_failed_phase}",
            "error_msg":     f"{exc}\n\n{traceback.format_exc()}",
        })

        # Notify user of failure
        try:
            doc = get_document(doc_id)
            if doc and doc.get("user_email"):
                user_email = doc["user_email"]
                doc_name   = doc.get("name", doc_id)
                if doc.get("notify_email"):
                    notify_user_doc_error(user_email, user_email.split("@")[0], doc_name)
                create_notification({
                    "id":         str(uuid.uuid4()),
                    "user_email": user_email,
                    "title":      "Document processing failed",
                    "message":    f'"{doc_name}" could not be processed. You can retry from your Documents page.',
                    "type":       "error",
                    "created_at": datetime.utcnow().isoformat(),
                })
        except Exception:
            pass
    finally:
        docs_in_progress.dec()


def launch(doc_id: str, pdf_path: str, keys_path: str,
           backend: str = "groq", groq_api_key: str = "",
           doc_type: str = "loan", role: str = "banking",
           ollama_model: str = ""):
    t = threading.Thread(
        target=run_full_pipeline,
        args=(doc_id, pdf_path, keys_path, backend, groq_api_key, doc_type, role, ollama_model),
        daemon=True,
    )
    t.start()
    return t
