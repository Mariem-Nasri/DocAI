"""
extractor/agents/router_agent.py
─────────────────────────────────
Agent 1 — maps each key to its page and section in the OCR text.
"""

import re
import json
from llm_client import OllamaClient
from chunker import split_by_pages


def _build_prompt(ocr_summary: str, keys: list[dict]) -> str:
    key_block = "\n".join(
        f'  {i+1}. "{k["keyName"]}"'
        for i, k in enumerate(keys)
    )
    return f"""You are a financial document routing assistant.

Document pages:
{ocr_summary}

Locate these keys:
{key_block}

Return ONLY a JSON array. Short strings only (max 6 words each):
[
  {{"keyName": "...", "page": 1, "section": "...", "alias": "..."}}
]"""


def _summarize_pages(ocr_text: str) -> str:
    pages = split_by_pages(ocr_text)
    lines = []
    for num, text in sorted(pages.items()):
        preview = text.strip()[:300].replace("\n", " ")
        lines.append(f"[Page {num}] {preview}")
    return "\n\n".join(lines)


def _recover_partial(raw: str, keys: list[dict]) -> list[dict]:
    """Extract whatever complete JSON objects exist if response was truncated."""
    recovered = []
    for m in re.finditer(r'\{[^{}]+\}', raw, re.DOTALL):
        try:
            obj = json.loads(m.group())
            if "keyName" in obj:
                recovered.append(obj)
        except json.JSONDecodeError:
            continue

    found = {r["keyName"] for r in recovered}
    for k in keys:
        if k["keyName"] not in found:
            recovered.append({"keyName": k["keyName"], "page": None, "section": None, "alias": None})
    return recovered


def run(ocr_text: str, keys: list[dict], client: OllamaClient) -> list[dict]:
    summary = _summarize_pages(ocr_text)
    prompt  = _build_prompt(summary, keys)
    raw     = client.chat(prompt, max_tokens=2048)

    # Strip markdown fences
    raw = re.sub(r"^```[a-z]*\n?", "", raw, flags=re.IGNORECASE)
    raw = re.sub(r"\n?```$", "", raw).strip()

    try:
        result = json.loads(raw)
    except json.JSONDecodeError:
        print("  [router] Partial JSON — recovering...")
        result = _recover_partial(raw, keys)

    if isinstance(result, dict):
        for v in result.values():
            if isinstance(v, list):
                result = v
                break

    if not isinstance(result, list):
        return [{"keyName": k["keyName"], "page": None, "section": None, "alias": None} for k in keys]

    # Fill in missing keys
    found = {r["keyName"] for r in result}
    for k in keys:
        if k["keyName"] not in found:
            result.append({"keyName": k["keyName"], "page": None, "section": None, "alias": None})

    return result
