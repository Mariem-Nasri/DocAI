"""
light_out/service.py
─────────────────────────────────────────────────────────────────────────────
FastAPI wrapper around lighton_runner — keeps the model loaded in VRAM
so every OCR request is instant (no reload per call).

Endpoints:
  POST /ocr        — upload image or PDF, returns extracted text (ASCII tables)
  GET  /health     — liveness check
  POST /unload     — manually release VRAM (optional)
"""

from __future__ import annotations

import re
import tempfile
from html.parser import HTMLParser
from pathlib import Path

from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.responses import JSONResponse

import lighton_runner

app = FastAPI(title="LightOnOCR Service", version="1.0")

_SUPPORTED = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}


# ── HTML table → ASCII converter ──────────────────────────────────────────────

class _TableParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tables: list[list[list[str]]] = []
        self._cur_table: list[list[str]] = []
        self._cur_row: list[str] = []
        self._cur_cell: str = ""
        self._in_cell = False

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self._cur_table = []
        elif tag in ("tr",):
            self._cur_row = []
        elif tag in ("td", "th"):
            self._cur_cell = ""
            self._in_cell = True

    def handle_endtag(self, tag):
        if tag in ("td", "th"):
            self._cur_row.append(self._cur_cell.strip())
            self._in_cell = False
        elif tag == "tr":
            if self._cur_row:
                self._cur_table.append(self._cur_row)
        elif tag == "table":
            if self._cur_table:
                self.tables.append(self._cur_table)

    def handle_data(self, data):
        if self._in_cell:
            self._cur_cell += data


def _table_to_ascii(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    cols = max(len(r) for r in rows)
    # Pad rows to same width
    rows = [r + [""] * (cols - len(r)) for r in rows]
    widths = [max(len(r[c]) for r in rows) for c in range(cols)]

    sep = "+-" + "-+-".join("-" * w for w in widths) + "-+"
    lines = [sep]
    for i, row in enumerate(rows):
        line = "| " + " | ".join(cell.ljust(widths[j]) for j, cell in enumerate(row)) + " |"
        lines.append(line)
        if i == 0:  # separator after header
            lines.append(sep)
    lines.append(sep)
    return "\n".join(lines)


def _html_tables_to_ascii(text: str) -> str:
    """Replace all <table>...</table> blocks with ASCII pipe tables."""
    parser = _TableParser()
    parser.feed(text)

    if not parser.tables:
        return text

    # Replace each <table> block with its ASCII equivalent
    table_pattern = re.compile(r"<table>.*?</table>", re.DOTALL | re.IGNORECASE)
    matches = list(table_pattern.finditer(text))

    result = text
    for match, ascii_table in zip(reversed(matches), reversed(parser.tables)):
        result = result[:match.start()] + _table_to_ascii(ascii_table) + result[match.end():]

    return result


# ── FastAPI endpoints ─────────────────────────────────────────────────────────

@app.on_event("startup")
async def _preload():
    """Load the model at container startup so the first request is fast."""
    lighton_runner._load_model()


@app.get("/health")
def health():
    loaded = lighton_runner._model is not None
    return {"status": "ok", "model_loaded": loaded}


@app.post("/ocr")
async def ocr(file: UploadFile = File(...), dpi: int = 150):
    suffix = Path(file.filename).suffix.lower()
    if suffix not in _SUPPORTED:
        raise HTTPException(400, f"Unsupported file type: {suffix}. Supported: {_SUPPORTED}")

    contents = await file.read()

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp) / file.filename
        tmp_path.write_bytes(contents)
        out_dir  = Path(tmp) / "out"

        text = lighton_runner.run_ocr(tmp_path, output_dir=out_dir, dpi=dpi)

    text = _html_tables_to_ascii(text)

    return JSONResponse({"text": text, "filename": file.filename})


@app.post("/unload")
def unload():
    lighton_runner.unload_model()
    return {"status": "unloaded"}
