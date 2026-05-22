"""
Agent 3 — Validation & Scoring
────────────────────────────────
Cross-references the extracted value against the source OCR text,
normalises formats, and assigns a confidence score 0.0 – 1.0.
"""

import re
import json
from llm_client import OllamaClient
from chunker import get_relevant_chunks


def _build_prompt(key_name: str, extracted: dict, ocr_snippet: str) -> str:
    return f"""You are a financial data validation assistant.

EXTRACTION TO VALIDATE:
  Key       : "{key_name}"
  Value     : {json.dumps(extracted.get("value"))}
  Row used  : {json.dumps(extracted.get("row_label"))}
  Column    : {json.dumps(extracted.get("column_label"))}
  Raw cell  : {json.dumps(extracted.get("raw_cell"))}

ORIGINAL OCR (source of truth):
{ocr_snippet}

Instructions:
1. Check whether raw_cell actually appears in the OCR snippet.
2. Verify row and column labels match the document structure.
3. Fix obvious OCR errors (0/O confusion, l/1 confusion, missing % sign).
4. Normalise:
   - Dates → ISO 8601 (YYYY-MM-DD)
   - Percentages → always include "%" symbol
   - Numbers → consistent decimal separator
5. Score (0.0–1.0):
   1.0 = confirmed verbatim, unambiguous
   0.8 = minor normalisation applied
   0.6 = inferred from context, row/col approximate
   0.4 = best guess, OCR quality poor
   0.0 = not found or wrong

Return ONLY a JSON object:
{{
  "value": "<final value or null>",
  "score": <0.0 to 1.0>,
  "reason": "<max 20 words>"
}}"""


def _ocr_contains(raw_cell: str | None, ocr_text: str) -> bool:
    if not raw_cell:
        return False
    return raw_cell.strip() in ocr_text


def run(
    key_name: str,
    extracted: dict,
    ocr_text: str,
    page: int | None = None,
    client: OllamaClient = None,
) -> dict:
    if extracted.get("value") in (None, "", "null", "N/A"):
        return {"value": None, "score": 0.0, "reason": "Table agent found no value."}

    # Quick win: raw_cell confirmed verbatim → minimal LLM call needed
    pre_confirmed = _ocr_contains(extracted.get("raw_cell"), ocr_text)

    # Get a narrow snippet for the LLM
    chunks = get_relevant_chunks(ocr_text, page, section=None)
    ocr_snippet = chunks[0] if chunks else ocr_text[:3000]

    prompt = _build_prompt(key_name, extracted, ocr_snippet)
    result = client.chat_json(prompt, max_tokens=256)

    if not isinstance(result, dict):
        # Fallback with a reasonable score
        score = 0.8 if pre_confirmed else 0.4
        return {
            "value": extracted.get("value"),
            "score": score,
            "reason": "Validation model did not return JSON; raw value kept."
        }

    # If pre-confirmed but model scored lower, trust the model (it may have spotted an error)
    return result
