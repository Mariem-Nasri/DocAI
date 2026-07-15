"""
routers/documents.py
──────────────────────────────────────────────────────────────────────────────
All document-related endpoints.

POST   /documents/upload          — upload PDF + select doc type (no JSON file needed)
POST   /documents/{id}/analyze    — trigger pipeline
POST   /documents/{id}/reanalyze  — retry failed doc
GET    /documents                 — list documents
GET    /documents/{id}            — detail
GET    /documents/{id}/status     — pipeline progress (polling)
GET    /documents/{id}/results    — extraction results
GET    /documents/{id}/export     — download JSON or CSV
DELETE /documents/{id}            — delete
GET    /stats                     — dashboard statistics
GET    /templates                 — list allowed doc types for current user's role
"""

import io
import csv
import json
import uuid
import os
from datetime import datetime
from pathlib import Path
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Request
from fastapi.responses import StreamingResponse, FileResponse
from fastapi.security import OAuth2PasswordBearer
from pydantic import BaseModel

import database as db
import pipeline_runner
from auth import oauth2_scheme, get_current_user
from template_registry import (
    load_template, merge_with_extra_keys, get_subtypes_for_role
)

router = APIRouter()

UPLOAD_DIR = Path(__file__).parent.parent / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)

GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")


# ── Auth helper ───────────────────────────────────────────────────────────────

def _require_auth(token: str = Depends(oauth2_scheme)) -> dict:
    return get_current_user(token)


def _require_pdf_auth(request: Request, _t: str = None) -> dict:
    """Auth dependency for the PDF endpoint.

    Accepts the JWT from either:
      1. The standard Authorization header (PDF.js httpHeaders)
      2. The ?_t= query parameter (fallback for range sub-requests)
    """
    # Try Authorization header first
    auth_header = request.headers.get("authorization", "")
    if auth_header.startswith("Bearer "):
        return get_current_user(auth_header[7:])
    # Fall back to ?_t= query token
    if _t:
        return get_current_user(_t)
    raise HTTPException(
        status_code=401,
        detail="Token invalide ou expiré",
        headers={"WWW-Authenticate": "Bearer"},
    )


def _doc_or_404(doc_id: str, user: dict | None = None) -> dict:
    doc = db.get_document(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document introuvable")
    if user and user.get("role") != "admin":
        if doc.get("user_email", "") and doc["user_email"] != user.get("email", ""):
            raise HTTPException(status_code=404, detail="Document introuvable")
    return doc


# ── Pipeline settings helpers ─────────────────────────────────────────────────

@router.get("/pipeline/groq-status")
async def groq_status(test: bool = False, _user: dict = Depends(_require_auth)):
    """Report whether a Groq API key is configured on the server (backend/.env).

    The key itself never leaves the server. With ?test=true, performs a live
    connectivity check against the Groq API server-side.
    """
    import time as _time
    import requests as _rq
    key = os.environ.get("GROQ_API_KEY", "") or GROQ_API_KEY
    if not key:
        return {"configured": False, "ok": False}
    if not test:
        return {"configured": True}
    try:
        t0 = _time.time()
        resp = _rq.get(
            "https://api.groq.com/openai/v1/models",
            headers={"Authorization": f"Bearer {key}"},
            timeout=8,
        )
        return {
            "configured": True,
            "ok": resp.status_code == 200,
            "latency_ms": int((_time.time() - t0) * 1000),
        }
    except Exception:
        return {"configured": True, "ok": False}


@router.get("/pipeline/ollama-models")
async def list_ollama_models(_user: dict = Depends(_require_auth)):
    """Return the models actually installed in the local Ollama instance,
    so the Settings dropdown offers real choices instead of a hardcoded list."""
    import requests as _rq
    base_url = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
    default  = os.environ.get("OLLAMA_MODEL", "qwen2.5:7b-instruct-q4_K_M")
    try:
        resp = _rq.get(f"{base_url}/api/tags", timeout=3)
        models = [
            {
                "name":    m.get("name", ""),
                "size_gb": round(m.get("size", 0) / 1e9, 1),
            }
            for m in resp.json().get("models", [])
        ]
        return {"running": True, "models": models, "default": default}
    except Exception:
        return {"running": False, "models": [], "default": default}


# ── Templates (role-aware) ────────────────────────────────────────────────────

@router.get("/templates")
async def list_templates(_user: dict = Depends(_require_auth)):
    """Return allowed document subtypes for the current user's role."""
    role     = _user.get("role", "banking")
    subtypes = get_subtypes_for_role(role)
    return {
        "role":     role,
        "subtypes": [
            {"subtype": s["subtype"], "display_name": s["display_name"]}
            for s in subtypes
        ],
    }


# ── Template fields (for UI suggestions) ─────────────────────────────────────

@router.get("/templates/{subtype}/fields")
async def get_template_fields(subtype: str, _user: dict = Depends(_require_auth)):
    """Return the full key list for a given subtype (for the field picker UI)."""
    role = _user.get("role", "banking")
    try:
        template = load_template(role, subtype)
    except (ValueError, FileNotFoundError):
        # admin or mismatch — try all roles
        from template_registry import ROLE_TEMPLATES
        template = None
        for role_entries in ROLE_TEMPLATES.values():
            entry = next((e for e in role_entries if e["subtype"] == subtype), None)
            if entry:
                from template_registry import TEMPLATES_DIR
                import json as _json
                path = TEMPLATES_DIR / entry["template_file"]
                if path.exists():
                    template = _json.loads(path.read_text(encoding="utf-8"))
                    break
        if not template:
            raise HTTPException(status_code=404, detail=f"No template for subtype '{subtype}'")
    return {"subtype": subtype, "fields": template["keys"]}


# ── Upload (new: doc_subtype + extra_keys, no JSON file needed) ───────────────

class ExtraKey(BaseModel):
    keyName: str
    keyNameDescription: str = ""
    expectedFormat: str = "text"
    searchType: str = ""


@router.post("/documents/upload")
async def upload_document(
    pdf_file:        UploadFile = File(...),
    doc_subtype:     str        = Form("loan"),          # "loan","isda","invoice","compliance_report"
    extra_keys:      str        = Form("[]"),             # JSON array of extra fields
    pipeline_config: str        = Form("{}"),             # {backend, groq_api_key}
    _user: dict = Depends(_require_auth),
):
    """
    Upload a PDF and select doc type from the role-based template.
    No JSON keys file needed — template is loaded automatically.
    Extra fields can be added on top of the template.

    Body (multipart):
      pdf_file        — PDF to extract from
      doc_subtype     — "loan" | "isda" | "invoice" | "compliance_report"
      extra_keys      — JSON array: [{"keyName": "X", "keyNameDescription": "..."}]
      pipeline_config — JSON: {"backend": "ollama"|"groq", "groq_api_key": "..."}
    """
    role = _user.get("role", "banking")

    # ── Parse pipeline config ─────────────────────────────────────────────────
    try:
        cfg = json.loads(pipeline_config) if pipeline_config else {}
    except Exception:
        cfg = {}

    backend      = cfg.get("backend", "ollama")
    ollama_model = cfg.get("ollama_model", "")
    # SECURITY: the Groq API key is server-side only (backend/.env). Client
    # payloads are ignored and nothing is persisted in the documents table.

    # ── Parse extra keys ──────────────────────────────────────────────────────
    try:
        extra_keys_list = json.loads(extra_keys) if extra_keys else []
        if not isinstance(extra_keys_list, list):
            extra_keys_list = []
    except Exception:
        extra_keys_list = []

    # ── Option B: if user provided keys, use ONLY those — skip template ──────
    if extra_keys_list:
        merged_keys = extra_keys_list
    else:
        try:
            template = load_template(role, doc_subtype)
        except ValueError as e:
            raise HTTPException(status_code=403, detail=str(e))
        except FileNotFoundError as e:
            raise HTTPException(status_code=500, detail=str(e))
        merged_keys = template["keys"]

    # ── Save files ────────────────────────────────────────────────────────────
    doc_id  = str(uuid.uuid4())
    doc_dir = UPLOAD_DIR / doc_id
    doc_dir.mkdir(parents=True)

    pdf_path  = doc_dir / pdf_file.filename
    keys_path = doc_dir / "keys.json"

    pdf_path.write_bytes(await pdf_file.read())
    keys_path.write_text(
        json.dumps({"keys": merged_keys}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    now = datetime.utcnow().isoformat() + 'Z'
    db.insert_document({
        "id":            doc_id,
        "name":          pdf_file.filename,
        "document_type": f"{role}/{doc_subtype}",
        "status":        "pending",
        "pipeline_step": "",
        "progress":      0,
        "created_at":    now,
        "pdf_path":      str(pdf_path),
        "keys_path":     str(keys_path),
        "backend":       backend,
        "groq_api_key":  "",
        "ollama_model":  ollama_model,
        "doc_subtype":   doc_subtype,
        "user_role":     role,
        "user_email":    _user.get("email", ""),
        "ocr_quality":   "glm",
    })

    return {
        "id":          doc_id,
        "name":        pdf_file.filename,
        "status":      "pending",
        "created_at":  now,
        "doc_subtype": doc_subtype,
        "total_keys":  len(merged_keys),
    }


# ── Analyze / Re-analyze ──────────────────────────────────────────────────────

class AnalyzeRequest(BaseModel):
    notify_email: bool = False


@router.post("/documents/{doc_id}/analyze")
async def analyze_document(doc_id: str, body: AnalyzeRequest = AnalyzeRequest(), _user: dict = Depends(_require_auth)):
    doc = _doc_or_404(doc_id, _user)
    if doc["status"] == "processing":
        raise HTTPException(status_code=409, detail="Pipeline déjà en cours")

    db.update_document(doc_id, {"status": "processing", "pipeline_step": "queued", "progress": 0, "notify_email": body.notify_email})
    pipeline_runner.launch(
        doc_id       = doc_id,
        pdf_path     = doc["pdf_path"],
        keys_path    = doc["keys_path"],
        backend      = doc.get("backend", "groq"),
        groq_api_key = GROQ_API_KEY,  # server-side env only — DB value ignored
        doc_type     = doc.get("doc_subtype", "loan"),
        role         = doc.get("user_role", "banking"),
        ollama_model = doc.get("ollama_model", "") or "",
    )
    return {"status": "processing"}


@router.post("/documents/{doc_id}/reanalyze")
async def reanalyze_document(doc_id: str, _user: dict = Depends(_require_auth)):
    doc = _doc_or_404(doc_id, _user)
    db.update_document(doc_id, {
        "status": "processing", "pipeline_step": "queued",
        "progress": 0, "error_msg": None,
    })
    pipeline_runner.launch(
        doc_id       = doc_id,
        pdf_path     = doc["pdf_path"],
        keys_path    = doc["keys_path"],
        backend      = doc.get("backend", "groq"),
        groq_api_key = GROQ_API_KEY,  # server-side env only — DB value ignored
        doc_type     = doc.get("doc_subtype", "loan"),
        role         = doc.get("user_role", "banking"),
        ollama_model = doc.get("ollama_model", "") or "",
    )
    return {"status": "processing"}


class ReprocessRequest(BaseModel):
    doc_subtype:  Optional[str]  = None     # falls back to the document's current subtype
    extra_keys:   Optional[list] = None     # raw key list — used as-is instead of the template, like upload
    backend:      Optional[str]  = None     # "groq" | "ollama" — switch LLM backend for this run onward
    notify_email: bool           = False


@router.post("/documents/{doc_id}/reprocess")
async def reprocess_document(doc_id: str, body: ReprocessRequest = ReprocessRequest(), _user: dict = Depends(_require_auth)):
    """Re-run extraction on an already-OCR'd document with a different key set.

    Reuses the cached OCR text (pipeline_runner hashes the PDF and skips OCR
    on a cache hit) — only Phase 1/2/3 (document map + extraction + validation)
    re-run.
    """
    doc = _doc_or_404(doc_id, _user)
    if doc["status"] == "processing":
        raise HTTPException(status_code=409, detail="Pipeline déjà en cours")

    role        = doc.get("user_role", "banking")
    doc_subtype = body.doc_subtype or doc.get("doc_subtype", "loan")

    # Backend switch: a reprocess may move the document between groq/ollama.
    backend = body.backend if body.backend in ("groq", "ollama") else doc.get("backend", "groq")

    if body.extra_keys:
        new_keys = body.extra_keys
    else:
        try:
            template = load_template(role, doc_subtype)
        except ValueError as e:
            raise HTTPException(status_code=403, detail=str(e))
        except FileNotFoundError as e:
            raise HTTPException(status_code=500, detail=str(e))
        new_keys = template["keys"]

    # Merge with the document's existing keys so a reprocess adds new fields
    # alongside the ones already extracted, instead of discarding them.
    keys_path = Path(doc["keys_path"])
    try:
        existing_data = json.loads(keys_path.read_text(encoding="utf-8"))
        existing_keys = existing_data.get("keys", []) if isinstance(existing_data, dict) else existing_data
    except Exception:
        existing_keys = []

    by_name = {k.get("keyName", "").strip().lower(): k for k in existing_keys if k.get("keyName")}
    for k in new_keys:
        name = k.get("keyName", "").strip().lower()
        if name:
            by_name[name] = k  # new definition wins if the field already existed
    merged_keys = list(by_name.values())

    keys_path.write_text(
        json.dumps({"keys": merged_keys}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    db.update_document(doc_id, {
        "status":         "processing",
        "pipeline_step":  "queued",
        "progress":       0,
        "error_msg":      None,
        "doc_subtype":    doc_subtype,
        "document_type":  f"{role}/{doc_subtype}",
        "total_keys":     len(merged_keys),
        "processed_keys": 0,
        "notify_email":   body.notify_email,
        "backend":        backend,
    })
    pipeline_runner.launch(
        doc_id       = doc_id,
        pdf_path     = doc["pdf_path"],
        keys_path    = str(keys_path),
        backend      = backend,
        groq_api_key = GROQ_API_KEY,  # server-side env only — DB value ignored
        doc_type     = doc_subtype,
        role         = role,
        ollama_model = doc.get("ollama_model", "") or "",
    )
    return {"status": "processing"}


# ── List ──────────────────────────────────────────────────────────────────────

@router.get("/documents")
async def list_documents(
    search: str = "",
    filter: str = "",
    limit:  int = 100,
    _user: dict = Depends(_require_auth),
):
    docs = db.list_documents(
        search=search,
        status_filter=filter,
        limit=limit,
        user_email=_user.get("email", ""),
        is_admin=_user.get("role") == "admin",
    )
    return {"documents": docs}


# ── Detail ────────────────────────────────────────────────────────────────────

@router.get("/documents/{doc_id}")
async def get_document(doc_id: str, _user: dict = Depends(_require_auth)):
    return _doc_or_404(doc_id, _user)


# ── Status ────────────────────────────────────────────────────────────────────

STEP_LABELS = {
    "":                      "En attente",
    "queued":                "En file d'attente",
    "ocr_processing":        "OCR en cours…",
    "ocr_done":              "OCR terminé",
    "initializing_agents":   "Initialisation des agents…",
    "building_document_map": "Construction de la carte du document…",
    "document_map_ready":    "Carte du document prête",
    "extracting_fields":     "Extraction des champs…",
    "saving_results":        "Sauvegarde des résultats…",
    "completed":             "Terminé",
    "error":                 "Erreur",
}

@router.get("/documents/{doc_id}/status")
async def get_document_status(doc_id: str, _user: dict = Depends(_require_auth)):
    doc  = _doc_or_404(doc_id, _user)
    step = doc.get("pipeline_step", "")
    return {
        "status":         doc["status"],
        "pipeline_step":  step,
        "step_label":     STEP_LABELS.get(step, step),
        "progress":       doc.get("progress", 0),
        "total_keys":     doc.get("total_keys", 0),
        "processed_keys": doc.get("processed_keys", 0),
        "error_msg":      doc.get("error_msg"),
    }


# ── Results ───────────────────────────────────────────────────────────────────

@router.get("/documents/{doc_id}/results")
async def get_document_results(doc_id: str, _user: dict = Depends(_require_auth)):
    doc = _doc_or_404(doc_id, _user)
    if doc["status"] != "completed":
        return {
            "id":             doc_id,
            "name":           doc.get("name"),
            "document_type":  doc.get("document_type"),
            "doc_subtype":    doc.get("doc_subtype"),
            "status":         doc.get("status"),
            "pipeline_step":  doc.get("pipeline_step"),
            "created_at":     doc.get("created_at"),
            "progress":       doc.get("progress", 0),
            "error_msg":      doc.get("error_msg"),
            "fields":         [],
            "ocr_text":       "",
            "avg_confidence": 0,
            "total_pages":    0,
            "total_keys":     0,
        }

    results_path = doc.get("results_path")
    if not results_path or not Path(results_path).exists():
        raise HTTPException(status_code=404, detail="Fichier de résultats introuvable")

    fields   = json.loads(Path(results_path).read_text())

    # Retroactively annotate old results that were saved before highlight
    # support. Trigger ONLY when the key is missing entirely — a null
    # highlight means annotation already ran and found nothing, so re-running
    # TATR on every page load (the old behaviour) is pure wasted seconds.
    if any("highlight" not in f for f in fields) and doc.get("pdf_path"):
        try:
            from pipeline_runner import _annotate_with_bboxes
            _annotate_with_bboxes(fields, doc["pdf_path"])
            # Persist, including nulls, so annotation never re-runs for this doc
            Path(results_path).write_text(
                json.dumps(fields, indent=2, ensure_ascii=False)
            )
        except Exception as _ann_err:
            print(f"[highlight] retroactive annotation failed: {_ann_err}", flush=True)

    ocr_text = ""
    if doc.get("ocr_path") and Path(doc["ocr_path"]).exists():
        ocr_text = Path(doc["ocr_path"]).read_text(encoding="utf-8")

    return {
        "id":              doc_id,
        "name":            doc.get("name"),
        "document_type":   doc.get("document_type"),
        "doc_subtype":     doc.get("doc_subtype"),
        "status":          doc.get("status"),
        "pipeline_step":   doc.get("pipeline_step"),
        "created_at":      doc.get("created_at"),
        "avg_confidence":  doc.get("avg_confidence", 0),
        "total_pages":     doc.get("total_pages", 0),
        "total_keys":      len(fields),
        "fields":          fields,
        "ocr_text":        ocr_text,
        "pipeline_stats":  json.loads(doc.get("pipeline_stats") or "{}"),
        "backend":         doc.get("backend", "ollama"),
    }


# ── Export ────────────────────────────────────────────────────────────────────

@router.get("/documents/{doc_id}/export")
async def export_results(
    doc_id: str, format: str = "json",
    _user: dict = Depends(_require_auth),
):
    doc = _doc_or_404(doc_id, _user)
    if doc["status"] != "completed":
        raise HTTPException(status_code=425, detail="Résultats non disponibles")

    results_path = doc.get("results_path")
    if not results_path or not Path(results_path).exists():
        raise HTTPException(status_code=404, detail="Fichier de résultats introuvable")

    fields    = json.loads(Path(results_path).read_text())
    name_stem = Path(doc["name"]).stem

    if format == "csv":
        output = io.StringIO()
        writer = csv.DictWriter(
            output,
            fieldnames=["keyName", "value", "score", "page", "expected_format",
                        "format_valid", "reason", "found_in", "rule_context"],
            extrasaction="ignore",
        )
        writer.writeheader()
        writer.writerows(fields)
        content = output.getvalue().encode("utf-8")
        return StreamingResponse(
            io.BytesIO(content),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{name_stem}_results.csv"'},
        )

    content = json.dumps(fields, indent=2, ensure_ascii=False).encode("utf-8")
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{name_stem}_results.json"'},
    )


# ── Serve PDF (range-request aware) ──────────────────────────────────────────

@router.head("/documents/{doc_id}/pdf")
@router.get("/documents/{doc_id}/pdf")
async def get_document_pdf(
    request: Request,
    doc_id: str,
    token: str = None,    # legacy — kept for backward compat
    _t:    str = None,    # JWT passed as query param by PDF.js range requests
    _user: dict = Depends(_require_pdf_auth),
):
    """Serve the document file with byte-range support.

    Range requests are required for large PDFs (e.g. 20-page scanned loan
    agreements) so that PDF.js and browser-native viewers can fetch individual
    pages on demand rather than downloading the whole file before displaying.
    Without this, a large PDF stalls or times out the loader.
    """
    import mimetypes
    doc = _doc_or_404(doc_id, _user)
    range_header = request.headers.get("range", None)
    pdf_path = doc.get("pdf_path")
    if not pdf_path or not Path(pdf_path).exists():
        raise HTTPException(status_code=404, detail="PDF file not found")

    mime, _ = mimetypes.guess_type(pdf_path)
    media_type = mime or "application/octet-stream"

    file_size = Path(pdf_path).stat().st_size
    filename  = doc.get("name", "document.pdf")

    # ── No Range header → stream the whole file ────────────────────────────
    if not range_header:
        def _iter_file():
            CHUNK = 64 * 1024  # 64 KB
            with open(pdf_path, "rb") as f:
                while True:
                    chunk = f.read(CHUNK)
                    if not chunk:
                        break
                    yield chunk

        return StreamingResponse(
            _iter_file(),
            media_type=media_type,
            headers={
                "Content-Disposition": f'inline; filename="{filename}"',
                "Content-Length":       str(file_size),
                "Accept-Ranges":        "bytes",
                "Cache-Control":        "no-cache",
            },
        )

    # ── Range header present → partial content (206) ───────────────────────
    try:
        # Parse "bytes=start-end"
        unit, rng = range_header.split("=", 1)
        if unit.strip() != "bytes":
            raise ValueError("Only bytes ranges are supported")
        start_str, end_str = rng.split("-", 1)
        start = int(start_str)
        end   = int(end_str) if end_str.strip() else file_size - 1
    except Exception:
        raise HTTPException(status_code=416, detail="Invalid Range header")

    if start > end or end >= file_size:
        raise HTTPException(
            status_code=416,
            detail="Requested range not satisfiable",
            headers={"Content-Range": f"bytes */{file_size}"},
        )

    chunk_length = end - start + 1

    def _iter_range():
        CHUNK = 64 * 1024
        remaining = chunk_length
        with open(pdf_path, "rb") as f:
            f.seek(start)
            while remaining > 0:
                data = f.read(min(CHUNK, remaining))
                if not data:
                    break
                remaining -= len(data)
                yield data

    return StreamingResponse(
        _iter_range(),
        status_code=206,
        media_type=media_type,
        headers={
            "Content-Disposition": f'inline; filename="{filename}"',
            "Content-Range":       f"bytes {start}-{end}/{file_size}",
            "Content-Length":      str(chunk_length),
            "Accept-Ranges":       "bytes",
            "Cache-Control":       "no-cache",
        },
    )


# ── Update results (manual edits) ────────────────────────────────────────────

class UpdateResultsBody(BaseModel):
    fields: list

@router.patch("/documents/{doc_id}/results")
async def update_results(doc_id: str, body: UpdateResultsBody, _user: dict = Depends(_require_auth)):
    doc = _doc_or_404(doc_id, _user)
    results_path = doc.get("results_path")
    if not results_path or not Path(results_path).exists():
        raise HTTPException(status_code=404, detail="Results file not found")
    Path(results_path).write_text(json.dumps(body.fields, indent=2, ensure_ascii=False))
    return {"ok": True}


# ── Delete ────────────────────────────────────────────────────────────────────

@router.delete("/documents/{doc_id}")
async def delete_document(doc_id: str, _user: dict = Depends(_require_auth)):
    import shutil
    doc = _doc_or_404(doc_id, _user)

    # Delete uploaded files / results directory
    doc_dir = UPLOAD_DIR / doc_id
    if doc_dir.exists():
        shutil.rmtree(doc_dir, ignore_errors=True)

    # Delete OCR cache files (text + regions sidecar) so re-uploading re-runs OCR
    ocr_path = doc.get("ocr_path")
    if ocr_path:
        p = Path(ocr_path)
        p.unlink(missing_ok=True)
        # Remove the regions sidecar: <stem>.glm.regions.json lives next to the txt
        stem = p.stem.replace(".glm", "")  # strip .glm suffix from cached filename
        (p.parent / f"{stem}.glm.regions.json").unlink(missing_ok=True)

    db.delete_document(doc_id)
    return {"deleted": True, "id": doc_id}


@router.post("/documents/{doc_id}/upgrade-bboxes")
async def upgrade_document_bboxes(doc_id: str, _user: dict = Depends(_require_auth)):
    """Re-run doctr word-bbox extraction on an already-OCR'd document.

    Updates the regions sidecar without calling z.ai (free, no API cost).
    Useful for documents processed before doctr was integrated.
    """
    import threading
    doc = _doc_or_404(doc_id, _user)

    pdf_path = doc.get("pdf_path")
    ocr_path = doc.get("ocr_path")
    if not pdf_path or not Path(pdf_path).exists():
        raise HTTPException(status_code=404, detail="PDF not found for this document")
    if not ocr_path or not Path(ocr_path).exists():
        raise HTTPException(status_code=425, detail="Document has not been OCR'd yet")

    output_dir = str(Path(ocr_path).parent)

    def _run():
        try:
            import sys, os
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/../ocr")
            from glm_ocr import run_doctr_only
            run_doctr_only(pdf_path, output_dir)
        except Exception as e:
            print(f"[upgrade-bboxes] {doc_id}: {e}", flush=True)

    threading.Thread(target=_run, daemon=True).start()
    return {"status": "started", "doc_id": doc_id}


# ── Terms & Rules (full-document extraction) ──────────────────────────────────

@router.get("/documents/{doc_id}/terms-rules")
async def get_terms_rules(doc_id: str, refresh: bool = False, _user: dict = Depends(_require_auth)):
    """
    Extract ALL terms and rules from a completed document.
    Results are cached in terms_rules.json next to results.json.
    Pass ?refresh=true to force re-extraction.
    """
    import threading
    doc = _doc_or_404(doc_id, _user)
    if doc["status"] != "completed":
        raise HTTPException(status_code=425, detail="Document not yet processed")

    cache_path      = Path(doc["keys_path"]).parent / "terms_rules.json"
    processing_path = cache_path.with_suffix(".processing")
    cancel_path     = cache_path.with_suffix(".cancel")

    # Return cached result immediately
    if cache_path.exists() and not refresh:
        return json.loads(cache_path.read_text(encoding="utf-8"))

    # Cancelled — clear the flag so the user can re-launch
    if cancel_path.exists() and not refresh:
        cancel_path.unlink(missing_ok=True)
        return {"status": "cancelled", "doc_id": doc_id, "terms": [], "rules": [], "total_terms": 0, "total_rules": 0}

    # Background extraction already running — don't spawn a second thread
    if processing_path.exists() and not refresh:
        return {"status": "processing", "doc_id": doc_id, "terms": [], "rules": [], "total_terms": 0, "total_rules": 0}

    ocr_path = doc.get("ocr_path")
    if not ocr_path or not Path(ocr_path).exists():
        raise HTTPException(status_code=404, detail="OCR text not found for this document")

    ocr_text = Path(ocr_path).read_text(encoding="utf-8")
    backend  = doc.get("backend", "groq")

    # Import pipeline modules (path setup done once; imports are cached by Python)
    import sys
    PROJ_ROOT     = Path(__file__).parent.parent.parent
    PIPELINE_ROOT = PROJ_ROOT / "pipeline"
    for p in [str(PROJ_ROOT), str(PIPELINE_ROOT)]:
        if p not in sys.path:
            sys.path.insert(0, p)

    from core.llm_client import get_or_build_clients, is_ollama_running
    import agents.agent_extract_terms_rules as terms_rules_agent

    # Terms/rules always prefers OLLAMA regardless of the document's backend:
    # long documents mean many full-chunk calls, which burn through cloud rate
    # limits — locally they just take GPU time. Falls back to the document's
    # backend only when Ollama isn't running.
    tr_backend = "ollama" if is_ollama_running() else backend
    if tr_backend != backend:
        print(f"[terms-rules] doc backend={backend} → using {tr_backend}", flush=True)

    # Clients are built once and reused across all subsequent requests.
    # Full-chunk extraction calls run long on a local GPU — the default 90s
    # timeout kills calls that would have succeeded, then pays for a retry.
    tr_timeout = 240 if tr_backend == "ollama" else 60
    clients = get_or_build_clients(backend=tr_backend, model=doc.get("ollama_model") or None,
                                   timeout=tr_timeout)

    def _should_stop():
        return cancel_path.exists()

    cancel_path.unlink(missing_ok=True)   # clear any leftover cancel flag before starting
    processing_path.touch()

    def _run_and_cache():
        # Single-pass combined agent: one LLM call per chunk extracts both
        # terms and rules — half the calls of the old two-agent design, and
        # the concise-output prompt cuts generated tokens further.
        errors = []
        terms_result, rules_result = [], []
        try:
            terms_result, rules_result = terms_rules_agent.run(
                ocr_text, clients["all_terms"], should_stop=_should_stop,
            )
        except Exception as e:
            errors.append(f"Terms/rules agent: {e}")

        if _should_stop():
            # Leave cancel_path intact so the next GET poll returns "cancelled"
            # instead of re-spawning a new extraction thread.
            processing_path.unlink(missing_ok=True)
            return

        result = {
            "doc_id":      doc_id,
            "name":        doc.get("name"),
            "terms":       terms_result,
            "rules":       rules_result,
            "errors":      errors,
            "total_terms": len(terms_result),
            "total_rules": len(rules_result),
            "status":      "error" if errors and not terms_result and not rules_result else "completed",
        }
        cache_path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        if processing_path.exists():
            processing_path.unlink()

    threading.Thread(target=_run_and_cache, daemon=True).start()
    return {"status": "processing", "doc_id": doc_id, "terms": [], "rules": [], "total_terms": 0, "total_rules": 0}


@router.delete("/documents/{doc_id}/terms-rules")
async def cancel_terms_rules(doc_id: str, _user: dict = Depends(_require_auth)):
    """Signal a running terms/rules extraction to stop after its current LLM call."""
    doc = _doc_or_404(doc_id, _user)
    cache_path      = Path(doc["keys_path"]).parent / "terms_rules.json"
    processing_path = cache_path.with_suffix(".processing")
    cancel_path     = cache_path.with_suffix(".cancel")

    if not processing_path.exists():
        raise HTTPException(status_code=409, detail="No extraction is currently running for this document")

    cancel_path.touch()
    return {"status": "cancelled", "doc_id": doc_id}


# ── Stats ─────────────────────────────────────────────────────────────────────

@router.get("/stats")
async def get_stats(_user: dict = Depends(_require_auth)):
    return db.get_stats(
        user_email=_user.get("email", ""),
        is_admin=_user.get("role") == "admin",
    )
