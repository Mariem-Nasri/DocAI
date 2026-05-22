"""
Agent 1 — Contextual Router
────────────────────────────
Analyzes the OCR text to map each requested key to its page and section.
Uses a single LLM call (all keys batched together to save GPU time).
"""

import json
import re
from llm_client import OllamaClient
from chunker import split_by_pages


def _build_prompt(ocr_summary: str, keys: list[dict]) -> str:
    key_block = "\n".join(
        f'  {i+1}. keyName="{k["keyName"]}"'
        for i, k in enumerate(keys)
    )
    return f"""You are a financial document routing assistant.

Document pages summary:
{ocr_summary}

Keys to locate:
{key_block}

Return ONLY a JSON array. Keep all strings short (under 8 words). No explanation:
[
  {{"keyName": "...", "page": 1, "section": "...", "alias": "..."}},
  {{"keyName": "...", "page": 1, "section": "...", "alias": "..."}}
]"""


def _summarize_pages(ocr_text: str) -> str:
    """Build a short page-by-page summary to feed to the router."""
    pages = split_by_pages(ocr_text)
    lines = []
    for num, text in sorted(pages.items()):
        preview = text.strip()[:200].replace("\n", " ")
        lines.append(f"[Page {num}] {preview}")
    return "\n\n".join(lines)


def _try_recover_partial_json(raw: str, keys: list[dict]) -> list[dict]:
    """
    If the JSON was truncated, extract whatever complete objects exist
    and fill in the rest as unrouted.
    """
    recovered = []
    for match_str in re.finditer(r'\{[^{}]+\}', raw, re.DOTALL):
        try:
            obj = json.loads(match_str.group())
            if "keyName" in obj:
                recovered.append(obj)
        except json.JSONDecodeError:
            continue

    # Fill in any missing keys
    found = {r["keyName"] for r in recovered}
    for k in keys:
        if k["keyName"] not in found:
            recovered.append({
                "keyName": k["keyName"],
                "page": None,
                "section": None,
                "alias": None
            })

    return recovered


def run(ocr_text: str, keys: list[dict], client: OllamaClient) -> list[dict]:
    summary = _summarize_pages(ocr_text)
    prompt  = _build_prompt(summary, keys)

    raw = client.chat(prompt, max_tokens=2048)
    raw = re.sub(r"^```[a-z]*\n?", "", raw, flags=re.IGNORECASE)
    raw = re.sub(r"\n?```$", "", raw)
    raw = raw.strip()

    # Try direct parse first
    try:
        result = json.loads(raw)
    except json.JSONDecodeError:
        print("  [router] JSON truncated — recovering partial results...")
        result = _try_recover_partial_json(raw, keys)

    # Normalise — model may return a dict with a wrapper key
    if isinstance(result, dict):
        for v in result.values():
            if isinstance(v, list):
                result = v
                break

    if not isinstance(result, list):
        return [
            {"keyName": k["keyName"], "page": None, "section": None, "alias": None}
            for k in keys
        ]

    # Fill in any missing keys the model skipped
    found = {r["keyName"] for r in result}
    for k in keys:
        if k["keyName"] not in found:
            result.append({
                "keyName": k["keyName"],
                "page": None,
                "section": None,
                "alias": None
            })

    return result