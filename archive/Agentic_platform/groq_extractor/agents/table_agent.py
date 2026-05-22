"""
extractor/agents/table_agent.py
────────────────────────────────
Agent 2 — extracts values from ASCII grid tables.
Understands merged cells, ≥/≤/</>  headers, multi-line cells.
"""

import re
import json
from llm_client import OllamaClient
from chunker import get_relevant_chunks


def _build_prompt(chunk: str, key_name: str, key_desc: str, alias: str | None) -> str:
    alias_line = f'\n  Document alias: "{alias}"' if alias else ""
    return f"""You are a financial table extraction specialist parsing ASCII grid tables.

TABLE TEXT:
{chunk}

EXTRACTION TARGET:
  Key        : "{key_name}"
  Description: "{key_desc}"{alias_line}

Rules:
- Find the row whose label matches the key or alias
- Find the column header matching any threshold/qualifier in the key name (e.g. "< 25%", "≥ 90%")
- For Leverage Ratio covenants: look in financial covenants section, value is "X.XX to 1.00" not a percentage
- Extract the exact cell value at that row × column intersection
- If not found, return null

Return ONLY JSON, no explanation:
{{
  "value": "<value or null>",
  "row_label": "<row header>",
  "column_label": "<column header>",
  "raw_cell": "<exact unmodified cell text>"
}}"""


def run(
    ocr_text: str,
    key_name: str,
    key_description: str = "",
    page: int | None = None,
    section: str | None = None,
    alias: str | None = None,
    client: OllamaClient = None,
) -> dict:
    chunks = get_relevant_chunks(ocr_text, page, section)
    best   = {"value": None, "row_label": None, "column_label": None, "raw_cell": None}

    for chunk in chunks:
        prompt = _build_prompt(chunk, key_name, key_description, alias)
        result = client.chat_json(prompt, max_tokens=512)

        if not isinstance(result, dict):
            continue
        if result.get("value") not in (None, "", "null", "N/A", "n/a"):
            return result
        if result.get("raw_cell") and not best.get("raw_cell"):
            best = result

    return best
