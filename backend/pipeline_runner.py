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

# ── Project paths ─────────────────────────────────────────────────────────────
PROJ_ROOT      = Path(__file__).parent.parent
OCR_OUTPUT_DIR = PROJ_ROOT / "OCR_platform" / "data" / "input" / "output"
PIPELINE_ROOT  = PROJ_ROOT / "full_pipeline"

OCR_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

for p in [str(PROJ_ROOT), str(PIPELINE_ROOT)]:
    if p not in sys.path:
        sys.path.insert(0, p)

# ── Tuning ────────────────────────────────────────────────────────────────────
MAX_PARALLEL_KEYS  = 3     # parallel LLM calls — keep below Groq free-tier TPM ceiling
WORKER_START_DELAY = 1.0   # stagger launches to spread token consumption over time

_pipeline_fns = None


# ── GLM-OCR ───────────────────────────────────────────────────────────────────

def _run_glmocr(pdf_path: str, out_path: Path, table_format: str = "ascii") -> str:
    """Run GLM-OCR (Ollama VLM) on pdf_path, write result to out_path, return text."""
    _backend_dir  = str(Path(__file__).parent)
    _project_dir  = "/project"                        # Docker mount of project root
    _ocrs_dir     = str(PROJ_ROOT / "OCR_platform" / "ocrs")
    _ocrs_dir2    = "/OCR_platform/ocrs"              # explicit Docker path
    for _p in [_backend_dir, _project_dir, _ocrs_dir, _ocrs_dir2]:
        if _p not in sys.path:
            sys.path.insert(0, _p)

    from glmocr_runner import (
        process_pdf, ocr_page, ollama_running, model_available, MODEL,
        clean_glmocr_output, DynamicTableCorrector, markdown_tables_to_ascii,
    )

    if not ollama_running():
        raise RuntimeError(
            "Ollama is not running. Start it with: ollama serve\n"
            "Then pull the model: ollama pull glm-ocr:q8_0"
        )
    if not model_available("glm-ocr:q8_0"):
        raise RuntimeError(
            "Model 'glm-ocr:q8_0' not found. Pull it with: ollama pull glm-ocr:q8_0"
        )

    # Image files — single-pass OCR
    if Path(pdf_path).suffix.lower() in {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif", ".webp"}:
        from PIL import Image
        img      = Image.open(pdf_path).convert("RGB")
        raw_text = ocr_page(img, model=MODEL, jpeg_quality=85)
        # DEBUG: save raw model output before any post-processing
        raw_debug_path = out_path.with_suffix(".raw.txt")
        raw_debug_path.write_text(raw_text, encoding="utf-8")
        cleaned = clean_glmocr_output(raw_text)
        if table_format == "raw":
            processed = cleaned
        else:
            corrected = DynamicTableCorrector().correct_ocr_output(cleaned)
            processed = markdown_tables_to_ascii(corrected)
        final = f"{'='*30}\nPAGE 1\n{'='*30}\n{processed}"
        out_path.write_text(final, encoding="utf-8")
        return final

    return process_pdf(
        pdf_path     = str(pdf_path),
        out_path     = out_path,
        engine       = "glm",
        dpi          = 150,
        workers      = 1,
        use_cache    = True,
        batch_size   = 1,
        jpeg_quality = 85,
        table_format = table_format,
    )


# ── PDF hash cache ────────────────────────────────────────────────────────────

def _pdf_hash(pdf_path: str) -> str:
    """MD5 of first 1 MB — fast fingerprint, unique per PDF content."""
    h = hashlib.md5()
    with open(pdf_path, "rb") as f:
        h.update(f.read(1_048_576))
    return h.hexdigest()[:10]


_PIPELINE_VERSION        = "v4-glm"    # GLM-OCR cache version
_PIPELINE_VERSION_LIGHTON = "v1-lighton"  # LightOnOCR cache version


def _ocr_cached_path(pdf_path: str, ocr_quality: str = "high") -> Path:
    stem = Path(pdf_path).stem
    hsh  = _pdf_hash(pdf_path)
    if ocr_quality == "fast":
        return OCR_OUTPUT_DIR / f"{stem}_{hsh}_{_PIPELINE_VERSION}_fast_full_report.txt"
    if ocr_quality == "lighton":
        return OCR_OUTPUT_DIR / f"{stem}_{hsh}_{_PIPELINE_VERSION_LIGHTON}_lighton_full_report.txt"
    return OCR_OUTPUT_DIR / f"{stem}_{hsh}_{_PIPELINE_VERSION}_high_full_report.txt"


def _run_tesseract(pdf_path: str, out_path: Path) -> None:
    from pdf2image import convert_from_path
    import pytesseract

    print("[tesseract] Rendering PDF…")
    images = convert_from_path(pdf_path, dpi=150, thread_count=4)
    n = len(images)
    print(f"[tesseract] {n} pages — running in parallel (4 workers)…")

    results: dict[int, str] = {}

    def _tess(idx: int) -> tuple[int, str]:
        return idx, pytesseract.image_to_string(
            images[idx], config="--psm 6 --oem 1", lang="eng"
        ).strip()

    _PAGE_SEP = "=" * 30
    with ThreadPoolExecutor(max_workers=min(4, n)) as pool:
        for idx, text in pool.map(_tess, range(n)):
            results[idx] = text

    parts = [
        f"{_PAGE_SEP}\nPAGE {i + 1}\n{_PAGE_SEP}\n{results.get(i, '')}"
        for i in range(n)
    ]
    out_path.write_text("\n\n".join(parts), encoding="utf-8")


def _run_lighton(pdf_path: str, out_path: Path) -> str:
    """Run LightOnOCR-2-1B via Ollama on pdf_path, write result to out_path."""
    import requests as _req

    _backend_dir = str(Path(__file__).parent)
    _project_dir = "/project"
    for _p in [_backend_dir, _project_dir]:
        if _p not in sys.path:
            sys.path.insert(0, _p)

    from lighton_runner import process_pdf, LIGHTON_MODEL

    # Check Ollama directly using the env var (avoids module-level cache issue)
    _ollama_url = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
    try:
        resp = _req.get(f"{_ollama_url}/api/tags", timeout=5)
        if resp.status_code != 200:
            raise RuntimeError("Ollama is not responding correctly.")
        _models = [m.get("name", "") for m in resp.json().get("models", [])]
        if not any(LIGHTON_MODEL in m for m in _models):
            raise RuntimeError(
                f"Model '{LIGHTON_MODEL}' not found. Pull it with: "
                f"ollama pull Maternion/LightOnOCR-2"
            )
    except _req.exceptions.ConnectionError:
        raise RuntimeError(f"Ollama is not reachable at {_ollama_url}.")

    return process_pdf(
        pdf_path=str(pdf_path),
        out_path=out_path,
        dpi=80,
        workers=2,
        use_cache=True,
        jpeg_quality=85,
        max_pages=None,
    )


# ── Pipeline helpers ──────────────────────────────────────────────────────────

def _get_pipeline():
    global _pipeline_fns
    if _pipeline_fns is None:
        from core.llm_client import build_agent_clients
        from run_pipeline    import load_inputs, extract_one
        import agents.agent_document_map as doc_map_mod
        _pipeline_fns = (build_agent_clients, load_inputs, extract_one, doc_map_mod)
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
    ocr_quality:  str  = "high",
    table_format: str  = "ascii",
):
    try:
        if groq_api_key:
            os.environ["GROQ_API_KEY"] = groq_api_key

        # ══════════════════════════════════════════════════════════════════
        # STEP 1 — OCR  (skipped when same PDF content already processed)
        # ══════════════════════════════════════════════════════════════════
        update_document(doc_id, {
            "status": "processing", "pipeline_step": "ocr_processing", "progress": 5,
        })

        ocr_out = _ocr_cached_path(pdf_path, ocr_quality)

        if not ocr_out.exists():
            if ocr_quality == "fast":
                _run_tesseract(pdf_path, ocr_out)
            elif ocr_quality == "lighton":
                _run_lighton(pdf_path, ocr_out)
            else:
                _run_glmocr(pdf_path, ocr_out, table_format=table_format)

        if not ocr_out.exists():
            raise RuntimeError(f"OCR output not found: {ocr_out}")

        ocr_text    = ocr_out.read_text(encoding="utf-8")
        total_pages = ocr_text.count("\nPAGE ") + (1 if ocr_text.startswith("PAGE ") else 0)

        # Detect failed OCR: if most content is error strings, delete cache and abort
        ocr_lines       = [l for l in ocr_text.splitlines() if l.strip()]
        error_lines     = [l for l in ocr_lines if "[OCR ERROR" in l]
        error_ratio     = len(error_lines) / max(len(ocr_lines), 1)
        if error_ratio > 0.4:
            ocr_out.unlink(missing_ok=True)
            # also wipe per-page cache so next attempt re-runs OCR from scratch
            page_cache = ocr_out.parent / ".glm_cache" / Path(pdf_path).stem
            if page_cache.exists():
                import shutil; shutil.rmtree(page_cache, ignore_errors=True)
            raise RuntimeError(
                f"OCR failed: {len(error_lines)}/{len(ocr_lines)} pages returned errors. "
                f"The document may be a scanned image — try Fast OCR (Tesseract) instead, "
                f"or ensure the Ollama glm-ocr model is running correctly."
            )

        update_document(doc_id, {
            "ocr_path": str(ocr_out), "total_pages": total_pages,
            "pipeline_step": "ocr_done", "progress": 20,
        })

        # ══════════════════════════════════════════════════════════════════
        # STEP 2 — LLM Clients
        # ══════════════════════════════════════════════════════════════════
        update_document(doc_id, {"pipeline_step": "initializing_agents", "progress": 25})

        build_agent_clients, load_inputs, extract_one, doc_map_mod = _get_pipeline()

        ocr_text_clean, keys = load_inputs(Path(ocr_out), Path(keys_path))

        update_document(doc_id, {
            "total_keys": len(keys),
            "pipeline_step": "initializing_agents",
            "progress": 30,
        })

        clients = build_agent_clients(backend=backend)

        # ══════════════════════════════════════════════════════════════════
        # STEP 3 — Phase 1: Document Map  (1 LLM call)
        # ══════════════════════════════════════════════════════════════════
        update_document(doc_id, {"pipeline_step": "building_document_map", "progress": 35})

        doc_map = doc_map_mod.build_document_map(ocr_text_clean, clients["doc_map"])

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

        def process_key(args):
            nonlocal processed_count
            i, key_def, delay = args
            if delay > 0:
                time.sleep(delay)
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
            with lock:
                processed_count += 1
                update_document(doc_id, {
                    "processed_keys": processed_count,
                    "progress": round(50 + processed_count * progress_per_key, 1),
                })
            return i, result

        tasks = [
            (i, kd, (i % MAX_PARALLEL_KEYS) * WORKER_START_DELAY)
            for i, kd in enumerate(keys)
        ]

        with ThreadPoolExecutor(max_workers=MAX_PARALLEL_KEYS) as pool:
            futures = {pool.submit(process_key, t): t[0] for t in tasks}
            for future in as_completed(futures):
                i, result = future.result()
                results_map[i] = result

        results = [results_map[i] for i in range(n_keys)]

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
            clean.append(entry)
        results_file.write_text(json.dumps(clean, indent=2, ensure_ascii=False))

        scores   = [r.get("score") or 0 for r in clean]
        avg_conf = round(sum(scores) / max(len(scores), 1), 3)

        update_document(doc_id, {
            "status":         "completed",
            "pipeline_step":  "completed",
            "progress":       100,
            "completed_at":   datetime.utcnow().isoformat(),
            "results_path":   str(results_file),
            "avg_confidence": avg_conf,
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
        update_document(doc_id, {
            "status":        "error",
            "pipeline_step": "error",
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


def launch(doc_id: str, pdf_path: str, keys_path: str,
           backend: str = "groq", groq_api_key: str = "",
           doc_type: str = "loan", role: str = "banking",
           ocr_quality: str = "high", table_format: str = "ascii"):
    t = threading.Thread(
        target=run_full_pipeline,
        args=(doc_id, pdf_path, keys_path, backend, groq_api_key, doc_type, role, ocr_quality, table_format),
        daemon=True,
    )
    t.start()
    return t
