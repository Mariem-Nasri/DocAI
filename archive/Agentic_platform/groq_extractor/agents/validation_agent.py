"""
extractor/agents/validation_agent.py
──────────────────────────────────────
Agent 3 — validates extracted values and assigns confidence scores.
"""

import re
import json
from llm_client import OllamaClient
from chunker import get_relevant_chunks


def _sanity_check(key_name: str, value: str | None) -> str | None:
    """
    Catch obvious wrong-table errors before sending to LLM.
    Returns a warning string or None if all good.
    """
    if value is None:
        return None
    key_lower = key_name.lower()
    # Leverage/coverage ratios should never be a plain percentage
    if any(w in key_lower for w in ["leverage ratio", "coverage ratio", "interest expense ratio"]):
        if str(value).endswith("%"):
            return f"WARNING: '{key_name}' got a % value — likely wrong table. Ratio should be 'X.XX to 1.00'"
    return None


def _build_prompt(key_name: str, extracted: dict, snippet: str) -> str:
    return f"""You are a financial data validation assistant.

EXTRACTION:
  Key      : "{key_name}"
  Value    : {json.dumps(extracted.get("value"))}
  Row      : {json.dumps(extracted.get("row_label"))}
  Column   : {json.dumps(extracted.get("column_label"))}
  Raw cell : {json.dumps(extracted.get("raw_cell"))}

SOURCE OCR:
{snippet}

Validate:
1. Does raw_cell appear in the OCR? (exact or near-exact match)
2. Do row/column labels match the document?
3. Fix OCR errors (0/O, l/1, missing % sign)
4. Normalise: dates→ISO 8601, percentages→include %, ratios→"X.XX to 1.00"
5. Score 0.0–1.0: 1.0=confirmed verbatim, 0.8=minor fix, 0.6=inferred, 0.4=guess, 0.0=wrong

Return ONLY JSON:
{{
  "value": "<final value or null>",
  "score": <0.0–1.0>,
  "reason": "<max 15 words>"
}}"""


def run(
    key_name: str,
    extracted: dict,
    ocr_text: str,
    page: int | None = None,
    client: OllamaClient = None,
) -> dict:
    if extracted.get("value") in (None, "", "null", "N/A"):
        return {"value": None, "score": 0.0, "reason": "Table agent found no value."}

    # Sanity check before LLM call
    warning = _sanity_check(key_name, extracted.get("value"))
    if warning:
        print(f"  [validator] {warning}")

    chunks  = get_relevant_chunks(ocr_text, page, section=None)
    snippet = chunks[0][:4000] if chunks else ocr_text[:4000]

    prompt = _build_prompt(key_name, extracted, snippet)
    result = client.chat_json(prompt, max_tokens=256)

    if not isinstance(result, dict):
        return {
            "value": extracted.get("value"),
            "score": 0.4,
            "reason": "Validation failed; raw extraction returned."
        }

    return result
