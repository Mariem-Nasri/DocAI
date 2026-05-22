"""
Agent 2 — Table Specialist
───────────────────────────
Parses ASCII grid tables (from rebuild_table_with_spans) to extract
the value at the row × column intersection matching the requested key.

Handles:
  • Merged-cell notation (spanning headers)
  • Inequality headers: ≥ / ≤ / < / > / to
  • Multi-line cell content
  • Chunked input for long pages
"""

import json
from llm_client import OllamaClient
from chunker import get_relevant_chunks


def _build_prompt(table_chunk: str, key_name: str, key_desc: str, alias: str | None) -> str:
    alias_line = f'\n  Document alias for this concept: "{alias}"' if alias else ""
    return f"""You are a financial table extraction specialist. You parse ASCII grid tables.

TABLE TEXT:
{table_chunk}

EXTRACTION TARGET:
  Key name   : "{key_name}"
  Description: "{key_desc}"{alias_line}

Instructions:
1. Find the row whose label best matches the key name or its alias.
2. Find the column header that matches any threshold / qualifier in the key name
   (e.g. "< 25%", "≥ 90%", "Utilization", date range, category).
3. Extract the cell value at that row × column intersection.
4. If the table doesn't contain this key, return null for value.

Return ONLY a JSON object — no markdown, no explanation:
{{
  "value": "<extracted value or null>",
  "row_label": "<exact row header text>",
  "column_label": "<exact column header text>",
  "raw_cell": "<unmodified cell text>"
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

    best_result = {"value": None, "row_label": None, "column_label": None, "raw_cell": None}

    for chunk in chunks:
        prompt = _build_prompt(chunk, key_name, key_description, alias)
        result = client.chat_json(prompt, max_tokens=512)

        if not isinstance(result, dict):
            continue

        # Accept the first chunk that gives a non-null value
        if result.get("value") not in (None, "", "null", "N/A"):
            return result

        # Keep the best partial result in case nothing is found
        if result.get("raw_cell") and not best_result.get("raw_cell"):
            best_result = result

    return best_result
