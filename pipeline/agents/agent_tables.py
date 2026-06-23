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

import re
from pathlib import Path

_PROMPTS_DIR = Path(__file__).parent / "prompts"


# ── HTML table parsing (zero-loss extraction when OCR outputs HTML) ───────────

def _parse_html_tables(text: str) -> list[dict]:
    """
    Extract all HTML tables from OCR text using BeautifulSoup.
    Returns a list of {title, headers, rows} dicts, one per <table> found.
    Preserves every cell including empty-header label columns and aggregate rows.
    """
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        return []

    tables = []
    table_pattern = re.compile(r'<table\b[^>]*>.*?</table>', re.DOTALL | re.IGNORECASE)
    heading_pattern = re.compile(r'^#{1,3}\s*(.+?)\s*$', re.MULTILINE)

    allcaps_pattern = re.compile(r'\b([A-Z][A-Z /&-]{2,})\s*$', re.MULTILINE)

    for m in table_pattern.finditer(text):
        html = m.group(0)
        # Look back up to 300 chars for the nearest preceding heading
        preceding = text[max(0, m.start() - 300):m.start()]
        heading_matches = list(heading_pattern.finditer(preceding))
        if heading_matches:
            raw_title = heading_matches[-1].group(1).strip()
        else:
            # Fall back to the last ALLCAPS label in the preceding text
            caps_matches = list(allcaps_pattern.finditer(preceding[-150:]))
            raw_title = caps_matches[-1].group(1).strip() if caps_matches else ""

        soup = BeautifulSoup(html, "lxml")
        trs = soup.find_all("tr")
        if not trs:
            continue

        # First <tr> = headers
        header_cells = trs[0].find_all(["th", "td"])
        headers = [c.get_text(separator=" ", strip=True) for c in header_cells]

        # Remaining rows = data
        rows = []
        for tr in trs[1:]:
            cells = tr.find_all(["th", "td"])
            if not cells:
                continue
            row = {}
            for i, cell in enumerate(cells):
                key = headers[i] if i < len(headers) else f"col_{i}"
                row[key] = cell.get_text(separator=" ", strip=True)
            rows.append(row)

        if rows:
            tables.append({
                "title":   raw_title,
                "headers": headers,
                "rows":    rows,
            })

    return tables


def _select_table_by_key(tables: list[dict], key_name: str, key_desc: str) -> dict | None:
    """
    Pick the best matching table for key_name without an LLM call.
    Priority: exact title match > title contains key > word overlap > largest table.
    """
    if not tables:
        return None
    if len(tables) == 1:
        return tables[0]

    key_lower = key_name.lower().strip()

    # Priority 1: exact title match (case-insensitive)
    for t in tables:
        if t["title"].lower().strip() == key_lower:
            return t

    # Priority 2: title contains key name or key name contains title
    for t in tables:
        title_lower = t["title"].lower().strip()
        if title_lower and (title_lower in key_lower or key_lower in title_lower):
            return t

    # Priority 3: word overlap between key name/description and table title + headers
    query_words = set(re.split(r'\W+', (key_name + " " + key_desc).lower()))
    query_words.discard("")

    best, best_score = None, -1
    for t in tables:
        title_words = set(re.split(r'\W+', t["title"].lower()))
        header_words = set(re.split(r'\W+', " ".join(t["headers"]).lower()))
        # Title match is worth more than header match
        title_overlap = len(query_words & title_words)
        header_overlap = len(query_words & header_words)
        score = title_overlap * 3 + header_overlap
        # Tie-break: prefer larger tables only when score is equal
        if score > best_score or (score == best_score and len(t["rows"]) > len(best["rows"] if best else [])):
            best, best_score = t, score

    return best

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
- The KEY NAME is the primary identifier for which table to extract.
- If a table in the document has a title that matches or closely resembles the key name, extract ONLY that table.
- Do NOT combine multiple tables.
- Do NOT choose a different table just because it has more rows.
- If the key name is "summary" or "SUMMARY", extract the SUMMARY table (totals/aggregates), not the items/details table.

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
- noise artifacts

8a. ROW LABEL COLUMN
If the first column contains text descriptors but has no explicit header:
- Treat it as a label column with an empty string "" as its header
- Map each cell in that column to the "" key — never drop it or shift it into
  an adjacent column

8b. AGGREGATE ROWS
Any row whose values are aggregations of the other rows (sums, totals, subtotals)
is a data row and must be kept, not discarded as a footer.
If such a row has a label in the first column, preserve it using the "" header rule above.

8b. CONFIDENCE SCORING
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

9. DEDUPLICATION
If two rows carry the same underlying numeric values with only formatting differences
(currency symbols, spacing, punctuation), keep only one — the one with the most
complete label and formatting.

10. THINKING PROCESS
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


def _normalize_label_column(headers: list, rows: list) -> list:
    """
    Move orphan label keys (e.g. {"Total": "", ...}) into the "" label column.
    Happens when the LLM or HTML parser uses the cell text as a key instead of a value.
    """
    header_set = set(headers)
    for row in rows:
        orphan_keys = [k for k in row if k not in header_set and k != ""]
        for k in orphan_keys:
            if not row.get(""):  # "" slot is empty — this orphan is the label
                row[""] = k
            del row[k]
    return rows


def run(key_name: str, key_desc: str, page_texts: str, client,
        section_topic: str = "") -> dict:
    """
    Extract all rows from the relevant ASCII table on the given pages.

    Args:
        key_name      : field to extract (e.g. "Leverage Ratio Grid")
        key_desc      : description of the field
        page_texts    : concatenated OCR text of relevant pages
        client        : LLMClient (agent_tables)
        section_topic : document-map section topic — used as table title hint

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

    # Build effective key for table selection: prefer section topic when more specific
    effective_key = section_topic.strip() or key_name
    effective_desc = key_desc or (key_name if section_topic else "")

    # ── HTML-first path: parse directly when OCR outputs HTML tables ──────────
    html_tables = _parse_html_tables(page_texts)
    if html_tables:
        chosen = _select_table_by_key(html_tables, effective_key, effective_desc)
        if chosen and chosen["rows"]:
            hdrs = chosen["headers"]
            rows = _normalize_label_column(hdrs, chosen["rows"])
            print(f"  [Tables] HTML parse → table='{chosen['title']}'  "
                  f"rows={len(rows)}  conf=high")
            return {
                "table_title": chosen["title"] or key_name,
                "headers":     hdrs,
                "rows":        rows,
                "page":        None,
                "confidence":  "high",
                "reasoning":   "Parsed directly from HTML table in OCR output",
            }

    prompt = _build_prompt(effective_key, effective_desc, page_texts)

    try:
        result = client.chat_json(prompt, max_tokens=2048)
    except Exception as e:
        print(f"  [Tables] LLM error: {e}")
        return {**empty, "reasoning": f"LLM error: {str(e)[:60]}"}

    if not isinstance(result, dict):
        return {**empty, "reasoning": "LLM returned non-dict"}

    rows = result.get("rows", [])
    headers = result.get("headers", [])
    if rows and headers:
        result["rows"] = _normalize_label_column(headers, rows)
    print(f"  [Tables] table='{result.get('table_title')}'  "
          f"rows={len(rows)}  conf={result.get('confidence')}")
    return result
