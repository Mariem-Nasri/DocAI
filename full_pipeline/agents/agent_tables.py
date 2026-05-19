"""
agents/agent_tables.py
───────────────────────
Tables Agent — Full table row extraction

Reads ASCII tables from OCR text and returns ALL rows as structured JSON.
Supports:
  • Multi-row headers (combined into full column names)
  • Merged cells (value propagated to all rows in span)
  • Cross-page tables
  • │ pipe and +---------+ style tables

Output shape:
  {table_title, headers, rows, page, confidence, reasoning}

Uses qwen2.5:7b (Ollama) or llama-3.3-70b-versatile (Groq).
Called when Document Map routes a key to a "table" type section.
"""

from pathlib import Path

_PROMPTS_DIR = Path(__file__).parent / "prompts"

def _build_prompt(key_name: str, key_desc: str, page_texts: str) -> str:
    return f"""
You are an expert financial-document reconstruction engine.

Your task is NOT merely to read text.

Your task is to:
• reconstruct the original logical table structure
• reason through OCR corruption
• infer merged cells
• preserve semantic meaning
• recover cross-page continuity
• rebuild fragmented rows
• normalize multi-line headers
• distinguish true rows from formatting artifacts

You must think carefully and structurally before producing output.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
DOCUMENT CONTEXT
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

KEY NAME:
{key_name}

KEY DESCRIPTION:
{key_desc}

OCR DOCUMENT PAGES:
{page_texts[:12000]}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
DEEP TABLE RECONSTRUCTION RULES
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

1. TABLE IDENTIFICATION
- Find the table whose semantic meaning best matches the key name and description.
- Do NOT choose based only on string similarity.
- Prefer structurally complete tables over partial matches.

2. STRUCTURAL RECONSTRUCTION
You must mentally reconstruct the original rendered table.

This includes:
- broken OCR lines
- wrapped rows
- merged cells
- split headers
- missing borders
- cross-page continuation
- indentation-based continuation rows

3. MULTI-ROW HEADERS
If headers span multiple rows:
- combine them into a single semantic column name
- preserve hierarchy ordering

Example:
  LIBOR
  Loans

becomes:
  LIBOR Loans

4. MERGED / CONTINUATION CELLS
Continuation lines belong to the previous logical row when:
- adjacent columns are blank
- indentation implies continuation
- row structure is incomplete
- text alignment indicates carry-forward

Example:
  Commitment Fee
  (all tranches)

becomes:
  Commitment Fee (all tranches)

5. CROSS-PAGE TABLES
If:
- page N ends mid-table
- page N+1 continues rows
- headers disappear on next page

Then:
- reuse the previous header structure
- continue accumulating rows

6. OCR ERROR RECOVERY
Correct obvious OCR structural issues ONLY when highly certain.

Examples:
- broken percentages
- split currency values
- accidental column shifts
- duplicated border characters

Do NOT invent values.

7. ROW VALIDATION
Every extracted row must:
- align to the reconstructed schema
- contain semantically consistent values
- preserve original ordering

Discard:
- decorative separators
- repeated headers
- page footers
- noise artifacts

8. CONFIDENCE SCORING
HIGH:
- table structure is clear
- headers are reliable
- row mapping is unambiguous

MEDIUM:
- some OCR ambiguity exists
- minor reconstruction required

LOW:
- table unclear or incomplete
- major ambiguity exists
- matching table uncertain

9. THINKING PROCESS
Before output:
- identify candidate tables
- reconstruct structure internally
- resolve ambiguities
- verify row consistency
- ensure headers align with all rows

Do NOT expose chain-of-thought.
Only output final concise reasoning.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
OUTPUT REQUIREMENTS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Return ONLY valid JSON.

Schema:

{{
  "table_title": "<best table title>",
  "headers": ["<column1>", "<column2>"],
  "rows": [
    {{
      "<column1>": "<value>",
      "<column2>": "<value>"
    }}
  ],
  "page": <starting page number or null>,
  "confidence": "high|medium|low",
  "reasoning": "<brief structural explanation>"
}}

IMPORTANT:
- Extract ALL rows.
- Never summarize.
- Never omit rows.
- Never output markdown.
- Never explain outside JSON.
"""


def run(key_name: str, key_desc: str, page_texts: str, client) -> dict:
    """
    Extract all rows from the relevant ASCII table on the given pages.

    Args:
        key_name   : field to extract (e.g. "Leverage Ratio Grid")
        key_desc   : description of the field
        page_texts : concatenated OCR text of relevant pages
        client     : LLMClient (agent_tables)

    Returns:
        {table_title, headers, rows, page, confidence, reasoning}
    """
    print(f"  [Tables] Extracting all rows for '{key_name}' from {len(page_texts)} chars")

    empty = {
        "table_title": None, "headers": [], "rows": [],
        "page": None, "confidence": "low", "reasoning": "No table text provided",
    }

    if not page_texts.strip():
        return empty

    prompt = _build_prompt(key_name, key_desc, page_texts)

    try:
        result = client.chat_json(prompt, max_tokens=2048)
    except Exception as e:
        print(f"  [Tables] LLM error: {e}")
        return {**empty, "reasoning": f"LLM error: {str(e)[:60]}"}

    if not isinstance(result, dict):
        return {**empty, "reasoning": "LLM returned non-dict"}

    rows = result.get("rows", [])
    print(f"  [Tables] table='{result.get('table_title')}'  "
          f"rows={len(rows)}  conf={result.get('confidence')}")
    return result
