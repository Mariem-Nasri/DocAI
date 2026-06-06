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


docs_processed  = Counter("docai_documents_processed_total", "Documents processed", ["status"])
pipeline_errors = Counter("docai_document_errors_total", "Document processing errors", ["stage"])
ocr_duration    = Histogram("docai_ocr_duration_seconds", "OCR processing time in seconds")
pipeline_duration = Histogram("docai_pipeline_duration_seconds", "Full pipeline duration")
pipeline_step_duration = Histogram("docai_pipeline_step_duration_seconds", "Duration of each pipeline step", ["step"])
docs_in_progress = Gauge("docai_documents_in_progress", "Documents currently processing")
ocr_cache_hits = Counter("docai_ocr_cache_hits_total", "OCR cache hits")
ocr_cache_misses = Counter("docai_ocr_cache_misses_total", "OCR cache misses")

# ── Project paths ─────────────────────────────────────────────────────────────
PROJ_ROOT      = Path(__file__).parent.parent
OCR_OUTPUT_DIR = PROJ_ROOT / "data" / "ocr_cache"
PIPELINE_ROOT  = PROJ_ROOT / "pipeline"

OCR_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

for p in [str(PROJ_ROOT), str(PIPELINE_ROOT)]:
    if p not in sys.path:
        sys.path.insert(0, p)

# ── Tuning ────────────────────────────────────────────────────────────────────
MAX_PARALLEL_KEYS  = 3     # parallel LLM calls — keep below Groq free-tier TPM ceiling
WORKER_START_DELAY = 1.0   # stagger launches to spread token consumption over time

_pipeline_fns = None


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


def _run_glm(pdf_path: str, out_path: Path) -> str:
    """Call the GLM-OCR cloud API via glm_ocr.run_ocr(), write result to out_path."""
    import sys as _sys
    ocr_root = str(PROJ_ROOT / "ocr")
    if ocr_root not in _sys.path:
        _sys.path.insert(0, ocr_root)
    from glm_ocr import run_ocr as _glm_run_ocr

    text = _glm_run_ocr(pdf_path, output_dir=str(out_path.parent))
    out_path.write_text(text, encoding="utf-8")
    return text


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
):
    docs_in_progress.inc()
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

        if not ocr_out.exists():
            ocr_cache_misses.inc()
            with ocr_duration.time():
                _run_glm(pdf_path, ocr_out)
        else:
            ocr_cache_hits.inc()

        if not ocr_out.exists():
            raise RuntimeError(f"OCR output not found: {ocr_out}")

        ocr_text    = ocr_out.read_text(encoding="utf-8")
        total_pages = ocr_text.count("\nPAGE ") + (1 if ocr_text.startswith("PAGE ") else 0)

        update_document(doc_id, {
            "ocr_path": str(ocr_out), "total_pages": total_pages,
            "pipeline_step": "ocr_done", "progress": 20,
        })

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

        with pipeline_step_duration.labels(step="document_map").time():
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

        max_workers = 1 if backend == "groq" else MAX_PARALLEL_KEYS
        if backend == "groq":
            print("  [pipeline] Groq backend: limiting parallel key workers to 1 to reduce rate-limit failures")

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
        with pipeline_step_duration.labels(step="save_results").time():
            results_file.write_text(json.dumps(clean, indent=2, ensure_ascii=False))

        scores   = [r.get("score") or 0 for r in clean]
        avg_conf = round(sum(scores) / max(len(scores), 1), 3)

        pipeline_duration.observe(time.time() - _pipeline_start)
        docs_processed.labels(status="success").inc()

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
        docs_processed.labels(status="error").inc()
        pipeline_errors.labels(stage="full_pipeline").inc()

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
    finally:
        docs_in_progress.dec()


def launch(doc_id: str, pdf_path: str, keys_path: str,
           backend: str = "groq", groq_api_key: str = "",
           doc_type: str = "loan", role: str = "banking"):
    t = threading.Thread(
        target=run_full_pipeline,
        args=(doc_id, pdf_path, keys_path, backend, groq_api_key, doc_type, role),
        daemon=True,
    )
    t.start()
    return t
