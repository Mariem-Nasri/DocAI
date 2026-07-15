"""
run_pipeline.py — 3-Phase Multi-Agent Pipeline with integrated GLM-OCR
═══════════════════════════════════════════════════════════════════════
Architecture:

  [OCR Phase — optional]   PDF → GLM-OCR (Ollama VLM) or Tesseract → text
  Phase 1: Document Map   (1 LLM call, shared across all keys)
           → Identifies WHERE each topic is + TABLE or PARAGRAPH
  Phase 2: Per-key parallel extraction (6 workers)
           type="table"  → Tables Agent → Rules Sub-Agent
           type="paragraph" → Doc-Type Sub-Agent (Terms Agent if needed)
           Always parallel: Description Agent
  Phase 3: Validator (format check first, LLM only when needed)

Usage:
  # PDF → OCR → extract (fully integrated):
  python run_pipeline.py --pdf document.pdf --keys keys.json --backend ollama

  # Pre-OCR'd text → extract:
  python run_pipeline.py --ocr full_report.txt --keys keys.json --backend ollama

  # Cloud (Groq, free tier):
  export GROQ_API_KEY='gsk_...'
  python run_pipeline.py --pdf document.pdf --keys keys.json

  # With role/doc-type (multi-role mode):
  python run_pipeline.py --pdf document.pdf --keys keys.json \\
    --doc-type loan --role banking

  # Tesseract OCR (fast, CPU):
  python run_pipeline.py --pdf document.pdf --keys keys.json \\
    --ocr-engine tesseract --ocr-workers 4
"""

import sys
import os
import re
import json
import time
import argparse
from pathlib import Path
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

# ── GLM-OCR runner (lives one level up) ─────────────────────────────────────
_RUNNER_DIR = os.path.dirname(ROOT)
if _RUNNER_DIR not in sys.path:
    sys.path.insert(0, _RUNNER_DIR)

from core.llm_client import build_agent_clients, model_summary
from utils.format_detector import detect_format
from utils.timer import StepTimer, fmt_time
from utils.display import section, result_row
from utils.text_cleaner import clean_ocr_text

import agents.agent_document_map    as doc_map_agent
import agents.agent_table_extractor as table_extractor
import agents.agent_terms_extractor as terms_agent
import agents.agent_description    as description_agent
import agents.agent_validator      as validator_agent
import agents.agent5_keyword       as keyword_agent

# ── Colors ────────────────────────────────────────────────────────────────────
GREEN  = "\033[92m"
YELLOW = "\033[93m"
RED    = "\033[91m"
BOLD   = "\033[1m"
DIM    = "\033[2m"
RESET  = "\033[0m"

# ── Config ────────────────────────────────────────────────────────────────────
SCORE_HIGH   = 0.8
SCORE_MEDIUM = 0.6
OUTPUT_DIR   = Path(__file__).parent / "outputs"

# Description agent gating — one extra LLM call per key whose output is only
# shown in JSON exports. On Ollama every call is serialized on the single GPU,
# so it adds 30-50% to per-key latency for little benefit.
#   DOCAI_DESCRIPTION_AGENT = on | off | auto   (auto: on for groq, off for ollama)
_DESC_MODE = os.environ.get("DOCAI_DESCRIPTION_AGENT", "auto").lower()


def _description_enabled(client) -> bool:
    if _DESC_MODE == "on":
        return True
    if _DESC_MODE == "off":
        return False
    return getattr(client, "backend", "groq") == "groq"


# =============================================================================
# OCR PHASE  (PDF → clean text via GLM-OCR or Tesseract)
# =============================================================================

def run_ocr_on_pdf(
    pdf_path: Path,
    ocr_engine: str = "glm",
    ocr_workers: int | None = None,
    dpi: int | None = None,
    use_cache: bool = True,
    out_dir: Path | None = None,
) -> tuple[Path, str]:
    """
    Run GLM-OCR (or Tesseract) on *pdf_path* and return
    ``(ocr_txt_path, ocr_text)`` ready to feed into the pipeline.

    The result is written next to the PDF (or into *out_dir*) as
    ``<stem>.<engine>.txt``.  Subsequent runs with the same PDF reuse
    the cached per-page results so OCR is not repeated unnecessarily.
    """
    try:
        from glmocr_runner import process_pdf, vllm_ocr_running, model_available
    except ImportError as e:
        raise ImportError(
            "glmocr_runner.py not found. Make sure it lives in the project root "
            f"({_RUNNER_DIR}).\nOriginal error: {e}"
        )

    out_dir = out_dir or pdf_path.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    ocr_txt_path = out_dir / f"{pdf_path.stem}.{ocr_engine}.txt"

    # Engine defaults
    _workers = ocr_workers if ocr_workers is not None else (4 if ocr_engine == "tesseract" else 2)
    _dpi     = dpi         if dpi         is not None else (150 if ocr_engine == "tesseract" else 200)

    if ocr_engine == "glm":
        if not vllm_ocr_running():
            raise RuntimeError(
                "vLLM OCR server not running.\n"
                "Start it with:\n"
                "  VLLM_WORKER_MULTIPROC_METHOD=spawn python3 -m vllm.entrypoints.openai.api_server "
                "--model zai-org/GLM-OCR --served-model-name glm-ocr --port 8082 "
                "--gpu-memory-utilization 0.78 --max-num-seqs 1 --enforce-eager "
                "--max-model-len 2700 --trust-remote-code"
            )

    print(f"\n{BOLD}{'═'*65}{RESET}")
    print(f"  {BOLD}OCR PHASE  [{ocr_engine.upper()}]  {pdf_path.name}{RESET}")
    print(f"{'─'*65}")
    print(f"  DPI={_dpi}  workers={_workers}  cache={'on' if use_cache else 'off'}")

    text = process_pdf(
        pdf_path     = str(pdf_path),
        out_path     = ocr_txt_path,
        dpi          = _dpi,
        use_cache    = use_cache,
        jpeg_quality = 85,
        table_format = "raw",
    )

    print(f"  {GREEN}✓ OCR complete → {ocr_txt_path}  ({len(text):,} chars){RESET}")
    return ocr_txt_path, text


def run_ocr_lighton(
    input_path: Path,
    out_dir: Path | None = None,
    dpi: int = 150,
) -> tuple[Path, str]:
    """
    Run LightOnOCR-2-1B on a PDF or image file and return
    ``(ocr_txt_path, ocr_text)`` ready to feed into the pipeline.

    When LIGHTON_OCR_URL is set (Docker), calls the HTTP service.
    Otherwise falls back to direct library import (local runs).
    """
    out_dir = out_dir or input_path.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    ocr_txt_path = out_dir / f"{input_path.stem}.lighton.txt"

    print(f"\n{BOLD}{'═'*65}{RESET}")
    print(f"  {BOLD}OCR PHASE  [LIGHTON]  {input_path.name}{RESET}")
    print(f"{'─'*65}")

    service_url = os.environ.get("LIGHTON_OCR_URL")

    if service_url:
        # ── Docker mode: call the persistent HTTP service ─────────────────
        import requests as _req
        print(f"  Calling LightOn service at {service_url} …")
        with open(input_path, "rb") as f:
            resp = _req.post(
                f"{service_url}/ocr",
                files={"file": (input_path.name, f)},
                params={"dpi": dpi},
                timeout=300,
            )
        resp.raise_for_status()
        text = resp.json()["text"]
    else:
        # ── Local mode: import library directly ───────────────────────────
        try:
            from lighton_runner import run_ocr, unload_model
        except ImportError as e:
            raise ImportError(
                "lighton_runner.py not found. Make sure it lives in the project root "
                f"({_RUNNER_DIR}).\nOriginal error: {e}"
            )
        text = run_ocr(input_path, output_dir=out_dir, dpi=dpi)
        unload_model()

    ocr_txt_path.write_text(text, encoding="utf-8")
    print(f"  {GREEN}✓ OCR complete → {ocr_txt_path}  ({len(text):,} chars){RESET}")
    return ocr_txt_path, text


def run_ocr_on_image(image_path: Path, out_dir: Path | None = None) -> tuple[Path, str]:
    """
    Run GLM-OCR on a single image file (JPG, PNG, TIFF, etc.) and return
    ``(ocr_txt_path, ocr_text)`` ready to feed into the pipeline.
    """
    try:
        from glmocr_runner import (
            vllm_ocr_running, _build_layout_detector, _process_page
        )
    except ImportError as e:
        raise ImportError(
            "glmocr_runner.py not found. Make sure it lives in the project root "
            f"({_RUNNER_DIR}).\nOriginal error: {e}"
        )

    if not vllm_ocr_running():
        raise RuntimeError(
            "vLLM OCR server not running.\n"
            "Start it with:\n"
            "  VLLM_WORKER_MULTIPROC_METHOD=spawn python3 -m vllm.entrypoints.openai.api_server "
            "--model zai-org/GLM-OCR --served-model-name glm-ocr --port 8082 "
            "--gpu-memory-utilization 0.78 --max-num-seqs 1 --enforce-eager "
            "--max-model-len 2700 --trust-remote-code"
        )

    from PIL import Image
    import requests

    out_dir = out_dir or image_path.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    ocr_txt_path = out_dir / f"{image_path.stem}.glm.txt"

    print(f"\n{BOLD}{'═'*65}{RESET}")
    print(f"  {BOLD}OCR PHASE  [GLM]  {image_path.name}{RESET}")
    print(f"{'─'*65}")

    img = Image.open(image_path).convert("RGB")
    detector = _build_layout_detector("cpu")
    session  = requests.Session()

    text, n_regions = _process_page(img, detector, session, max_model_len=2700, page_num=1)

    print(f"  {GREEN}✓ OCR complete — {n_regions} regions → {len(text):,} chars{RESET}")

    # Wrap with page marker so the pipeline can locate content by page
    page_text = f"=== Page 1 ===\n{text}\n"
    ocr_txt_path.write_text(page_text, encoding="utf-8")

    return ocr_txt_path, page_text


# =============================================================================
# INPUT LOADING
# =============================================================================

def load_inputs(ocr_path: Path, keys_path: Path) -> tuple[str, list]:
    """Load OCR text and keys JSON, validate both."""
    if not ocr_path.exists():
        raise FileNotFoundError(f"OCR file not found: {ocr_path}")
    if not keys_path.exists():
        raise FileNotFoundError(f"Keys file not found: {keys_path}")

    ocr_text  = ocr_path.read_text(encoding="utf-8")
    keys_raw  = keys_path.read_text(encoding="utf-8")
    keys_data = json.loads(keys_raw)

    if isinstance(keys_data, dict):
        keys = keys_data.get("keys", [])
    elif isinstance(keys_data, list):
        keys = keys_data
    else:
        raise ValueError("Keys must be a list or {keys: [...]}")

    if not keys:
        raise ValueError("Keys list is empty")

    # Normalize optional fields
    for key in keys:
        key.setdefault("keyNameDescription", "")
        key.setdefault("searchType", "")
        key.setdefault("expectedFormat", "")

    print(f"{GREEN}✓ Loaded {len(ocr_text):,} chars | {len(keys)} keys{RESET}")
    return ocr_text, keys


# =============================================================================
# SINGLE KEY EXTRACTION
# =============================================================================

def extract_one(key_def: dict,
                doc_map: dict,
                ocr_text: str,
                clients: dict,
                doc_type: str = "loan") -> dict:
    """
    Run the full agent pipeline for one key.

    Args:
        key_def  : {keyName, keyNameDescription, searchType, expectedFormat}
        doc_map  : output from Phase 1 Document Map
        ocr_text : full OCR text
        clients  : {doc_map, tables, rules, terms, description, validator, keyword}
        doc_type : "loan", "isda", "invoice", "compliance_report"

    Returns:
        result dict with value, score, reason, page, description, rule_context, found_in
    """
    key_name  = key_def["keyName"]
    key_desc  = key_def.get("keyNameDescription", "")
    timing    = {}
    llm_calls = 0

    # ── Keyword-only search (explicit) ────────────────────────────────────────
    if key_def.get("searchType", "").strip().lower() == "keyword":
        t0     = time.time()
        a5out  = keyword_agent.run(key_name, key_desc, ocr_text, client=None)
        timing["keyword_search"] = time.time() - t0
        return {
            "keyName":            key_name,
            "keyNameDescription": key_desc,
            "page":               ", ".join(str(m["page"]) for m in a5out["matches"]),
            "value":              a5out["value"],
            "score":              1.0 if a5out["count"] > 0 else 0.0,
            "reason":             f"Found {a5out['count']} occurrences",
            "description":        "",
            "rule_context":       None,
            "found_in":           "keyword_search",
            "_debug":             {"timing": timing, "llm_calls": 0},
        }

    # ── Determine expected format ─────────────────────────────────────────────
    rule_format     = detect_format(key_name, key_desc)
    expected_format = key_def.get("expectedFormat") or rule_format or "text"

    # ── Find relevant section from Document Map ───────────────────────────────
    section_info = doc_map_agent.find_section_for_key(key_name, key_desc, doc_map)
    relevant_pages = section_info.get("pages", [])
    content_type   = section_info.get("type", "paragraph")

    print(f"  Route: '{section_info['topic'][:40]}' p.{relevant_pages} → {content_type}")

    page_text = doc_map_agent.get_page_texts(ocr_text, relevant_pages)
    # Cap context sent to the LLM — beyond ~10 000 chars the model hits its
    # context window limit and the extra tokens just slow down inference.
    MAX_PAGE_TEXT = 10_000
    if len(page_text) > MAX_PAGE_TEXT:
        page_text = page_text[:MAX_PAGE_TEXT]

    # ── Description Agent ─────────────────────────────────────────────────────
    t_desc_start = time.time()
    def _run_description():
        return description_agent.run(
            key_name          = key_name,
            ocr_text          = ocr_text,
            definitions_pages = doc_map.get("definitions_pages", []),
            client            = clients["description"],
        )

    # ── Extraction branch ─────────────────────────────────────────────────────
    value_result   = {}
    rule_context   = None
    found_in       = "not_found"
    extraction_page = None
    table_result   = None

    # Use manual executor management so a hung Groq call in the description
    # thread doesn't block the pipeline after the 30s timeout is caught.
    run_description = _description_enabled(clients["description"])
    ex = ThreadPoolExecutor(max_workers=2)
    desc_future = ex.submit(_run_description) if run_description else None

    try:
        t0 = time.time()

        # Parse all HTML tables on the page once — used both for the table-override
        # routing check below AND for source-table attribution of scalar results.
        _has_html_table   = page_text.count("<tr>") >= 2 and page_text.count("<td>") >= 4
        _candidate_tables = table_extractor._parse_html_tables(page_text) if _has_html_table else []

        # If the page text contains an HTML table AND that table is actually relevant
        # to this key (title matches the key name), force the table path.  We match
        # on title only — headers like "VAT [%]" appear in many tables and would
        # cause scalar fields (e.g. "Tax Amount") to be wrongly classified as tables.
        if _has_html_table and content_type != "table":
            _chosen_table = table_extractor._select_table_by_key(_candidate_tables, key_name, key_desc)
            if _chosen_table:
                _key_words   = set(re.split(r'\W+', (key_name + " " + (key_desc or "")).lower())) - {""}
                _title_words = set(re.split(r'\W+', (_chosen_table.get("title") or "").lower())) - {""}
                if _key_words & _title_words:
                    content_type = "table"
                    print(f"  [pipeline] HTML table title matches '{key_name}' — overriding content_type to 'table'")

        if content_type == "table":
            # ── Table path: HTML parse + optional rule interpretation ──────────
            surrounding = doc_map_agent.get_surrounding_paragraphs(
                ocr_text, relevant_pages,
                context_pages=2,
                table_text=page_text,
            )
            table_result = table_extractor.run(
                key_name         = key_name,
                key_desc         = key_desc,
                page_texts       = page_text,
                surrounding_text = surrounding,
                client           = clients["rules"],
                doc_type         = doc_type,
                section_topic    = section_info.get("topic", ""),
            )
            timing["tables_agent"] = time.time() - t0
            if table_result.get("_rule_llm_called"):
                llm_calls += 1

            rows = table_result.get("rows")
            if rows is not None and len(rows) > 0:
                found_in = "table"
                extraction_page = table_result.get("page")
                value_result = {
                    "value":      rows,
                    "confidence": table_result.get("confidence"),
                    "page":       table_result.get("page"),
                }
                rule_context = table_result.get("rule_context")
            elif rows is not None:
                print(f"  {YELLOW}⚠ Table extractor returned 0 rows → fallback to paragraph{RESET}")
                rows = None

            if rows is None:
                print(f"  {YELLOW}⚠ Table extractor null → fallback to paragraph{RESET}")

                fallback_text = (surrounding + "\n\n" + page_text) if surrounding else page_text
                t_terms = time.time()
                value_result = terms_agent.run(
                    key_name  = key_name,
                    key_desc  = key_desc,
                    page_text = fallback_text,
                    client    = clients["terms"],
                    doc_type  = doc_type,
                )
                timing["terms_fallback"] = time.time() - t_terms
                llm_calls += 1
                found_in = value_result.get("found_in", "not_found")
                extraction_page = value_result.get("page")

        else:
            # ── Paragraph path: Doc-Type Sub-Agent (Terms Agent) ──────────────
            t_terms = time.time()
            value_result = terms_agent.run(
                key_name  = key_name,
                key_desc  = key_desc,
                page_text = page_text,
                client    = clients["terms"],
                doc_type  = doc_type,
            )
            timing["terms_agent"] = time.time() - t_terms
            llm_calls += 1
            found_in        = value_result.get("found_in", "not_found")
            extraction_page = value_result.get("page")

            # If nothing found in primary pages, extend search to nearby pages.
            # Limit to 4 extra pages — Qwen 7B degrades with too much context.
            if value_result.get("value") is None:
                all_pages = list(doc_map.get("_page_index", {}).keys())
                broader_pages = [p for p in all_pages if p not in relevant_pages][:4]
                if broader_pages:
                    print(f"  {YELLOW}⚠ Not found in p.{relevant_pages} → trying p.{broader_pages}{RESET}")
                    broader_text = doc_map_agent.get_page_texts(ocr_text, broader_pages)
                    if len(broader_text) > MAX_PAGE_TEXT:
                        broader_text = broader_text[:MAX_PAGE_TEXT]
                    t_broad = time.time()
                    broad_result = terms_agent.run(
                        key_name  = key_name,
                        key_desc  = key_desc,
                        page_text = broader_text,
                        client    = clients["terms"],
                        doc_type  = doc_type,
                    )
                    timing["terms_broader"] = time.time() - t_broad
                    llm_calls += 1
                    if broad_result.get("value") is not None:
                        value_result    = broad_result
                        found_in        = broad_result.get("found_in", "paragraph")
                        extraction_page = broad_result.get("page")

        # Wait for description agent (ran in parallel with extraction)
        if desc_future is not None:
            try:
                desc_result = desc_future.result(timeout=30)
            except Exception as e:
                print(f"  {YELLOW}⚠ Description agent failed: {e}{RESET}")
                desc_result = {"definition_text": "", "source_page": None}
            timing["description_agent"] = time.time() - t_desc_start
            llm_calls += 1
        else:
            desc_result = {"definition_text": "", "source_page": None}

    finally:
        # Don't block on a hung description thread — let it finish in the background.
        ex.shutdown(wait=False)

    # ── Phase 3: Validator ────────────────────────────────────────────────────
    extracted_value = value_result.get("value")
    raw_confidence  = _confidence_from_result(value_result)

    # Table rows are already structured — skip the text validator entirely.
    # Passing a list through format_check() would str()-ify it into a Python
    # repr string and lose all structure.
    if isinstance(extracted_value, list):
        return {
            "keyName":            key_name,
            "keyNameDescription": key_desc,
            "page":               str(extraction_page) if extraction_page else "",
            "table_title":        table_result.get("table_title") if table_result else None,
            "headers":            table_result.get("headers", []) if table_result else [],
            "rows":               extracted_value,
            "score":              raw_confidence or 0.85,
            "reason":             "Table extracted directly — validator skipped",
            "expected_format":    expected_format,
            "format_valid":       True,
            "description":        desc_result.get("definition_text", ""),
            "rule_context":       None,
            "found_in":           found_in,
            "section":            section_info.get("topic"),
            "_debug": {
                "content_type":  content_type,
                "section_pages": relevant_pages,
                "llm_calls":     llm_calls,
                "timing":        timing,
            },
        }

    # Give the validator all relevant text + a window of the full doc for rescue scans
    all_section_pages = doc_map_agent.get_page_texts(ocr_text, relevant_pages)
    # Include first 3000 chars of full OCR so metadata embedded in page headers
    # (e.g. currency in column headers on cross-page tables) is always reachable
    full_doc_prefix = clean_ocr_text(ocr_text[:3000])
    validator_context = (clean_ocr_text(all_section_pages or page_text) + "\n\n" + full_doc_prefix)[:6000]

    t0 = time.time()
    validated = validator_agent.run(
        key_name        = key_name,
        value           = extracted_value,
        expected_format = expected_format,
        definition_text = desc_result.get("definition_text", ""),
        page_text       = validator_context,
        client          = clients["validator"],
        confidence      = raw_confidence,
    )
    timing["validator"] = time.time() - t0
    if validated.get("score", 1.0) < 0.7:
        llm_calls += 1

    # ── Build result ──────────────────────────────────────────────────────────
    raw_value = validated.get("value")

    # Attach source-table context when the scalar value was found inside a table
    # cell — lets the UI display both the extracted value and the table it came from.
    _source_table = None
    if raw_value is not None and _candidate_tables:
        _source_table = _find_source_table(str(raw_value), _candidate_tables)

    return {
        "keyName":            key_name,
        "keyNameDescription": key_desc,
        "page":               str(extraction_page) if extraction_page else "",
        "value":              raw_value,
        "score":              validated.get("score"),
        "reason":             validated.get("reason"),
        "expected_format":    expected_format,
        "format_valid":       validated.get("format_valid", True),
        "description":        desc_result.get("definition_text", ""),
        "rule_context":       rule_context or value_result.get("rule_context"),
        "found_in":           found_in,
        "section":            section_info.get("topic"),
        "source_table_title":   _source_table.get("title")   if _source_table else None,
        "source_table_headers": _source_table.get("headers") if _source_table else None,
        "source_table_rows":    _source_table.get("rows")    if _source_table else None,
        "value_raw":            value_result.get("value_raw") if isinstance(value_result, dict) else None,
        "value_original":       value_result.get("value") if isinstance(value_result, dict) else None,
        "_debug": {
            "content_type":   content_type,
            "section_pages":  relevant_pages,
            "llm_calls":      llm_calls,
            "timing":         timing,
        },
    }


def _confidence_from_result(result: dict) -> float:
    """Map textual confidence to float."""
    conf_map = {"high": 0.85, "medium": 0.6, "low": 0.35}
    conf_str = result.get("confidence", "medium")
    if isinstance(conf_str, (int, float)):
        return float(conf_str)
    return conf_map.get(str(conf_str).lower(), 0.5)


def _find_source_table(value_str: str, tables: list[dict]) -> dict | None:
    """Return the parsed table that contains `value_str` in one of its cells.

    Used to attach source-table context to scalar extractions so the UI can
    show both the extracted value and the table it came from.

    When the value appears in more than one table (e.g. a "10%" VAT rate
    repeated on every line-item row AND in a totals/summary row), prefer the
    table that has an explicit "Total"/"Subtotal" row — that's the summary
    table, and matches what the terms agent was instructed to extract for
    total/aggregate-style fields.
    """
    if not value_str or not tables:
        return None

    def _norm(s: str) -> str:
        return re.sub(r'[$€£\s%,]', '', str(s)).replace(',', '.').strip()

    norm_val = _norm(value_str)
    if len(norm_val) < 3:  # skip values too short to match reliably
        return None

    matches = []
    for table in tables:
        for row in table.get("rows", []):
            for cell in row.values():
                if _norm(str(cell)) == norm_val:
                    matches.append(table)
                    break
            else:
                continue
            break

    if not matches:
        return None
    if len(matches) == 1:
        return matches[0]

    def _has_total_row(table: dict) -> bool:
        return any(
            str(row.get("", "")).strip().lower() in ("total", "subtotal", "grand total")
            for row in table.get("rows", [])
        )

    summary_matches = [t for t in matches if _has_total_row(t)]
    return summary_matches[0] if summary_matches else matches[0]


# =============================================================================
# FULL PIPELINE
# =============================================================================

def run_pipeline(ocr_path: Path, keys_path: Path,
                 out_path: Path, backend: str,
                 doc_type: str = "loan",
                 role: str = "banking",
                 max_workers: int = 6,
                 worker_delay: float = 0.3,
                 # OCR integration
                 pdf_path: Path | None = None,
                 ocr_engine: str = "glm",
                 ocr_workers: int | None = None,
                 ocr_dpi: int | None = None,
                 ocr_cache: bool = True,
                 # Phase 4 — Financial Analysis
                 financial_analysis: bool = False,
                 actuals_path: Path | None = None,
                 report_type: str = "loan_memo",
                 scenarios: list | None = None):

    timer = StepTimer(f"DocAI Extraction Pipeline — {(pdf_path or ocr_path).name}")

    # ── OCR Phase (optional) ──────────────────────────────────────────────────
    if pdf_path is not None:
        timer.start("OCR Phase")
        if ocr_engine == "lighton":
            ocr_path, ocr_text_direct = run_ocr_lighton(
                input_path = pdf_path,
                out_dir    = out_path.parent,
                dpi        = ocr_dpi or 150,
            )
        else:
            ocr_path, ocr_text_direct = run_ocr_on_pdf(
                pdf_path   = pdf_path,
                ocr_engine = ocr_engine,
                ocr_workers= ocr_workers,
                dpi        = ocr_dpi,
                use_cache  = ocr_cache,
                out_dir    = out_path.parent,
            )
        timer.end(f"{len(ocr_text_direct):,} chars")

    # ── Load inputs ───────────────────────────────────────────────────────────
    timer.start("Loading inputs")
    ocr_text, keys = load_inputs(ocr_path, keys_path)
    timer.end(f"{len(ocr_text):,} chars | {len(keys)} keys | doc_type={doc_type}")

    # ── LLM clients ───────────────────────────────────────────────────────────
    timer.start("Initialising LLM clients", f"backend={backend}")
    model_summary(backend)
    clients = build_agent_clients(backend=backend)
    timer.end("All clients ready")

    # ── Phase 1: Document Map ─────────────────────────────────────────────────
    timer.start("Phase 1 — Document Map")
    print(f"\n{BOLD}{'═'*65}{RESET}")
    print(f"  {BOLD}PHASE 1: DOCUMENT MAP{RESET}")
    print(f"{'─'*65}")
    doc_map = doc_map_agent.build_document_map(ocr_text, clients["doc_map"])
    timer.end(f"{len(doc_map.get('sections', []))} sections identified")

    # ── Phase 2: Extract all keys in parallel ─────────────────────────────────
    if backend == "groq" and max_workers > 3:
        max_workers = 3  # Groq rate limiter in llm_client.py handles per-model pacing

    timer.start("Phase 2 — Parallel key extraction")
    print(f"\n{BOLD}{'═'*65}{RESET}")
    print(f"  {BOLD}PHASE 2: EXTRACTING {len(keys)} KEYS ({max_workers} workers){RESET}")
    print(f"{'─'*65}")

    results_map     = {}
    total_llm_calls = 0
    import threading
    lock            = threading.Lock()
    processed       = 0

    def process_key(args):
        nonlocal processed
        i, key_def, delay = args
        if delay > 0:
            time.sleep(delay)
        try:
            result = extract_one(key_def, doc_map, ocr_text, clients, doc_type)
        except Exception as e:
            import traceback
            print(f"  {RED}✗ Error on key {key_def.get('keyName')}: {e}{RESET}")
            result = {
                "keyName":  key_def.get("keyName", f"key_{i}"),
                "value":    None,
                "score":    0.0,
                "reason":   f"Error: {str(e)[:100]}",
                "description": "",
                "rule_context": None,
                "found_in": "error",
                "_debug":   {"error": str(e), "traceback": traceback.format_exc()},
            }
        with lock:
            processed += 1
            print(f"  {DIM}[{processed}/{len(keys)}] {key_def['keyName'][:45]}{RESET}")
        return i, result

    tasks = [
        (i, kd, (i % max_workers) * worker_delay)
        for i, kd in enumerate(keys)
    ]

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {pool.submit(process_key, t): t[0] for t in tasks}
        for future in as_completed(futures):
            i, result = future.result()
            results_map[i] = result
            total_llm_calls += result.get("_debug", {}).get("llm_calls", 0)

    results = [results_map[i] for i in range(len(keys))]
    timer.end(f"{total_llm_calls} total LLM calls")

    # ── Save results ──────────────────────────────────────────────────────────
    timer.start("Saving results")
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    latest = out_path.parent / "results_latest.json"
    timed  = out_path.parent / f"results_{timestamp}.json"

    clean = [{k: v for k, v in r.items() if k != "_debug"} for r in results]
    latest.write_text(json.dumps(clean,   indent=2, ensure_ascii=False))
    timed.write_text( json.dumps(results, indent=2, ensure_ascii=False))
    timer.end(f"→ {latest}")

    # ── Phase 4: Financial Analysis Layer ────────────────────────────────────
    if financial_analysis:
        timer.start("Phase 4 — Financial Analysis Layer")
        print(f"\n{BOLD}{'═'*65}{RESET}")
        print(f"  {BOLD}PHASE 4: FINANCIAL ANALYSIS LAYER{RESET}")
        print(f"{'─'*65}")

        try:
            from financial_agents.role_router    import RoleRouter
            from financial_agents.cashflow_agent import CashflowAgent
            from financial_agents.covenant_agent import CovenantAgent
            from financial_agents.credit_risk_agent import CreditRiskAgent
            from financial_agents.scenario_agent import ScenarioAgent
            from financial_agents.reporting_agent import ReportingAgent
        except ImportError as e:
            print(f"  {RED}✗ financial_agents not importable: {e}{RESET}")
            return results

        try:
            router = RoleRouter()
            agents_to_run = router.get_agents()
            print(f"  Role={router.role}  doc_type={router.document_type}")
            print(f"  Agents to run: {agents_to_run}")
        except Exception as e:
            print(f"  {RED}✗ RoleRouter failed: {e}{RESET}")
            return results

        financial_results: dict = {}

        if "cashflow" in agents_to_run:
            print(f"\n  {BOLD}[4.1] Cashflow & Pricing Agent{RESET}")
            try:
                financial_results["cashflow"] = CashflowAgent(
                    clean, backend=backend
                ).run()
                status = financial_results["cashflow"].get("error", "✓")
                print(f"  {'→ ' + status if 'error' in financial_results['cashflow'] else GREEN + '✓ done' + RESET}")
            except Exception as e:
                print(f"  {RED}✗ Cashflow agent error: {e}{RESET}")
                financial_results["cashflow"] = {"agent": "cashflow", "error": str(e)}

        if "covenant" in agents_to_run:
            print(f"\n  {BOLD}[4.2] Covenant Monitoring Agent{RESET}")
            try:
                financial_results["covenant"] = CovenantAgent(
                    clean,
                    actuals_path    = actuals_path,
                    cashflow_output = financial_results.get("cashflow"),
                    backend         = backend,
                ).run()
                print(f"  {GREEN}✓ done{RESET}")
            except Exception as e:
                print(f"  {RED}✗ Covenant agent error: {e}{RESET}")
                financial_results["covenant"] = {"agent": "covenant", "error": str(e)}

        if "credit_risk" in agents_to_run:
            print(f"\n  {BOLD}[4.3] Credit Risk Agent{RESET}")
            try:
                financial_results["credit_risk"] = CreditRiskAgent(
                    clean,
                    financial_results = financial_results,
                    backend           = backend,
                ).run()
                tier = financial_results["credit_risk"].get("risk_tier", "?")
                print(f"  {GREEN}✓ done — risk tier: {tier}{RESET}")
            except Exception as e:
                print(f"  {RED}✗ Credit risk agent error: {e}{RESET}")
                financial_results["credit_risk"] = {"agent": "credit_risk", "error": str(e)}

        if "scenario" in agents_to_run:
            print(f"\n  {BOLD}[4.4] Scenario / Stress Test Agent{RESET}")
            try:
                financial_results["scenario"] = ScenarioAgent(
                    financial_results,
                    backend   = backend,
                    scenarios = scenarios,
                ).run()
                print(f"  {GREEN}✓ done{RESET}")
            except Exception as e:
                print(f"  {RED}✗ Scenario agent error: {e}{RESET}")
                financial_results["scenario"] = {"agent": "scenario", "error": str(e)}

        if "reporting" in agents_to_run:
            print(f"\n  {BOLD}[4.5] Reporting Agent{RESET}")
            try:
                financial_results["reporting"] = ReportingAgent(
                    clean,
                    financial_results,
                    backend       = backend,
                    report_type   = report_type or router.report_type,
                    output_format = router.output_format,
                ).run()
                report_path = financial_results["reporting"].get("output_path", "?")
                print(f"  {GREEN}✓ report → {report_path}{RESET}")
            except Exception as e:
                print(f"  {RED}✗ Reporting agent error: {e}{RESET}")
                financial_results["reporting"] = {"agent": "reporting", "error": str(e)}

        # Save financial results
        fin_out = out_path.parent / f"financial_analysis_{timestamp}.json"
        fin_out.write_text(
            json.dumps(financial_results, indent=2, ensure_ascii=False, default=str)
        )
        timer.end(f"→ {fin_out}")
        print(f"\n  {GREEN}Financial analysis saved → {fin_out}{RESET}")

    # ── Summary ───────────────────────────────────────────────────────────────
    print(f"\n{BOLD}{'═'*65}{RESET}")
    print(f"  {BOLD}RESULTS SUMMARY{RESET}")
    print(f"{'─'*65}")
    high   = sum(1 for r in results if (r.get("score") or 0) >= SCORE_HIGH)
    medium = sum(1 for r in results if SCORE_MEDIUM <= (r.get("score") or 0) < SCORE_HIGH)
    low    = sum(1 for r in results if (r.get("score") or 0) < SCORE_MEDIUM)
    for r in results:
        score = r.get("score") or 0
        result_row(r["keyName"], r["value"], score,
                   extra=f"fmt={r.get('expected_format','?')} found_in={r.get('found_in','?')}")
    print(f"\n  {GREEN}High  (≥{SCORE_HIGH}):{RESET} {high}/{len(results)}")
    print(f"  {YELLOW}Med   (≥{SCORE_MEDIUM}):{RESET} {medium}/{len(results)}")
    print(f"  {RED}Low   (<{SCORE_MEDIUM}):{RESET} {low}/{len(results)}")
    print(f"\n  Total LLM calls: {total_llm_calls} "
          f"(avg {total_llm_calls/max(len(keys),1):.1f}/key)")
    timer.summary()

    return results


# =============================================================================
# CLI
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="DocAI — Multi-Agent Document Extraction Pipeline (with integrated GLM-OCR)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # PDF → OCR → extract (one command, fully integrated):
  python run_pipeline.py --pdf loan.pdf --keys keys.json --backend ollama

  # Pre-OCR'd text → extract:
  python run_pipeline.py --ocr loan.txt --keys keys.json --backend ollama

  # Cloud (Groq) with PDF input:
  export GROQ_API_KEY='gsk_...'
  python run_pipeline.py --pdf loan.pdf --keys keys.json

  # Tesseract OCR (fast CPU) + Groq extraction:
  python run_pipeline.py --pdf scan.pdf --keys keys.json \\
    --ocr-engine tesseract --ocr-workers 4

  # With role and doc type:
  python run_pipeline.py --pdf isda.pdf --keys isda_keys.json \\
    --doc-type isda --role banking --backend ollama
        """
    )

    # ── Input source (mutually exclusive: PDF, image, or pre-OCR'd text) ────
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--pdf", default=None,
                     help="Path to PDF — runs GLM-OCR then extracts keys")
    src.add_argument("--image", default=None,
                     help="Path to a single image (JPG/PNG/TIFF) — runs GLM-OCR then extracts keys")
    src.add_argument("--ocr", default=None,
                     help="Path to already-OCR'd text file — skips OCR step")

    parser.add_argument("--keys",       required=True, help="Path to keys JSON file")
    parser.add_argument("--out",        default=str(OUTPUT_DIR / "results.json"))
    parser.add_argument("--backend",    default="ollama", choices=["ollama", "groq"],
                        help="LLM backend for extraction agents (default: ollama)")
    parser.add_argument("--doc-type",   default="loan",
                        choices=["loan", "isda", "invoice", "compliance_report"],
                        help="Document type — determines prompt variant (default: loan)")
    parser.add_argument("--role",       default="banking",
                        choices=["banking", "insurance", "compliance"],
                        help="User role (default: banking)")
    parser.add_argument("--workers",    type=int, default=None,
                        help="Parallel extraction workers (default: 1 for ollama, 6 for groq)")

    # ── Phase 4 — Financial Analysis ──────────────────────────────────────────
    fin_grp = parser.add_argument_group("Phase 4 — Financial Analysis (optional)")
    fin_grp.add_argument("--financial-analysis", action="store_true",
                         help="Enable Phase 4 financial analysis layer")
    fin_grp.add_argument("--actuals", default=None,
                         help="Path to borrower financial statement JSON (covenant monitoring)")
    fin_grp.add_argument("--report-type", default="loan_memo",
                         choices=["loan_memo", "stress_test", "covenant_monitoring"],
                         help="Report type for Phase 4 (default: loan_memo)")
    fin_grp.add_argument("--scenarios", default=None,
                         help="Comma-separated scenario names to run (default: all)")

    # ── OCR options (only used with --pdf) ────────────────────────────────────
    ocr_grp = parser.add_argument_group("OCR options (only with --pdf)")
    ocr_grp.add_argument("--ocr-engine",   default="lighton", choices=["glm", "tesseract", "lighton"],
                         help="OCR engine: 'glm' (quality, GPU) or 'tesseract' (fast, CPU). Default: glm")
    ocr_grp.add_argument("--ocr-workers",  type=int, default=None,
                         help="OCR concurrent workers (default: 2 for glm, 4 for tesseract)")
    ocr_grp.add_argument("--ocr-dpi",      type=int, default=None,
                         help="PDF render DPI for OCR (default: 120 for glm, 150 for tesseract)")
    ocr_grp.add_argument("--no-ocr-cache", action="store_true",
                         help="Disable per-page OCR cache (re-runs OCR on every page)")

    args = parser.parse_args()

    # Validate --pdf with ocr engine options
    if args.ocr and any([args.ocr_engine != "glm", args.ocr_workers, args.ocr_dpi, args.no_ocr_cache]):
        print(f"{YELLOW}[warn] --ocr-engine / --ocr-workers / --ocr-dpi / --no-ocr-cache "
              f"are ignored when --ocr is used instead of --pdf{RESET}")

    # Extraction worker default depends on backend
    if args.workers is None:
        args.workers = 1 if args.backend == "ollama" else 6

    # ── Image path: run OCR first, then treat result as --ocr ────────────────
    if args.image:
        image_path = Path(args.image)
        if args.ocr_engine == "lighton":
            ocr_txt, _ = run_ocr_lighton(image_path, out_dir=OUTPUT_DIR, dpi=args.ocr_dpi or 150)
        else:
            ocr_txt, _ = run_ocr_on_image(image_path, out_dir=OUTPUT_DIR)
        args.ocr = str(ocr_txt)

    pdf_path = Path(args.pdf) if args.pdf else None
    ocr_path = Path(args.ocr) if args.ocr else Path(args.out).parent / "_ocr_placeholder.txt"

    selected_scenarios = args.scenarios.split(",") if args.scenarios else None

    run_pipeline(
        ocr_path             = ocr_path,
        keys_path            = Path(args.keys),
        out_path             = Path(args.out),
        backend              = args.backend,
        doc_type             = args.doc_type,
        role                 = args.role,
        max_workers          = args.workers,
        pdf_path             = pdf_path,
        ocr_engine           = args.ocr_engine,
        ocr_workers          = args.ocr_workers,
        ocr_dpi              = args.ocr_dpi,
        ocr_cache            = not args.no_ocr_cache,
        financial_analysis   = args.financial_analysis,
        actuals_path         = Path(args.actuals) if args.actuals else None,
        report_type          = args.report_type,
        scenarios            = selected_scenarios,
    )


if __name__ == "__main__":
    main()
