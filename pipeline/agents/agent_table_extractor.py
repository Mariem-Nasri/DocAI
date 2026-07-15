"""
agents/agent_table_extractor.py
────────────────────────────────
Fused Table Extractor — HTML parsing + optional Rule interpretation

With GLM-4V as the OCR engine, tables are always output as clean HTML.
This agent:
  1. Parses the HTML table using BeautifulSoup (zero LLM)
  2. Selects the correct table by matching key name / title / headers
  3. If the key describes a covenant or obligation, calls the LLM to extract
     the complete rule context from the parsed rows + surrounding paragraphs

Output:
  {
    table_title, headers, rows, page, confidence, reasoning,
    rule_context, condition, consequence, exception, measurement_basis
  }
  rule_* fields are None when the key is not a covenant type.
"""

import re
from pathlib import Path

_PROMPTS_DIR = Path(__file__).parent / "prompts"


# ── Covenant detection ────────────────────────────────────────────────────────

COVENANT_INDICATORS = [
    "shall", "must", "covenant", "obligation", "condition",
    "requirement", "clause", "permitted", "restricted", "prohibited",
    "trigger", "threshold", "breach", "default", "maintenance",
]


def is_covenant_key(key_desc: str) -> bool:
    """Return True if the key description suggests a covenant or obligation."""
    lower = key_desc.lower()
    return any(w in lower for w in COVENANT_INDICATORS)


# ── HTML table parsing ────────────────────────────────────────────────────────

def _parse_html_tables(text: str) -> list[dict]:
    """
    Extract all HTML tables from OCR text using BeautifulSoup.
    Returns a list of {title, headers, rows} dicts, one per <table> found.
    """
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        return []

    tables = []
    table_pattern   = re.compile(r'<table\b[^>]*>.*?</table>', re.DOTALL | re.IGNORECASE)
    heading_pattern = re.compile(r'^#{1,3}\s*(.+?)\s*$', re.MULTILINE)
    allcaps_pattern = re.compile(r'\b([A-Z][A-Z /&-]{2,})\s*$', re.MULTILINE)

    for m in table_pattern.finditer(text):
        html = m.group(0)
        preceding = text[max(0, m.start() - 300):m.start()]
        heading_matches = list(heading_pattern.finditer(preceding))
        if heading_matches:
            raw_title = heading_matches[-1].group(1).strip()
        else:
            caps_matches = list(allcaps_pattern.finditer(preceding[-150:]))
            raw_title = caps_matches[-1].group(1).strip() if caps_matches else ""

        # Find page number from preceding [Page X] markers
        page_match = list(re.finditer(r'\[Page\s+(\d+)\]', text[:m.start()]))
        page_num = int(page_match[-1].group(1)) if page_match else None

        soup = BeautifulSoup(html, "lxml")
        trs  = soup.find_all("tr")
        if not trs:
            continue

        header_cells = trs[0].find_all(["th", "td"])
        headers = [c.get_text(separator=" ", strip=True) for c in header_cells]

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
            tables.append({"title": raw_title, "headers": headers, "rows": rows, "page": page_num})

    return tables


def _select_table_by_key(tables: list[dict], key_name: str, key_desc: str) -> dict | None:
    """Pick the best matching table for key_name without an LLM call."""
    if not tables:
        return None
    if len(tables) == 1:
        return tables[0]

    key_lower = key_name.lower().strip()

    for t in tables:
        if t["title"].lower().strip() == key_lower:
            return t

    for t in tables:
        title_lower = t["title"].lower().strip()
        if title_lower and (title_lower in key_lower or key_lower in title_lower):
            return t

    query_words = set(re.split(r'\W+', (key_name + " " + key_desc).lower()))
    query_words.discard("")

    best, best_score = None, -1
    for t in tables:
        title_words  = set(re.split(r'\W+', t["title"].lower()))
        header_words = set(re.split(r'\W+', " ".join(t["headers"]).lower()))
        score = len(query_words & title_words) * 3 + len(query_words & header_words)
        if score > best_score or (
            score == best_score and len(t["rows"]) > len(best["rows"] if best else [])
        ):
            best, best_score = t, score

    return best


def _normalize_label_column(headers: list, rows: list) -> list:
    """Move orphan label keys into the '' label column."""
    header_set = set(headers)
    for row in rows:
        orphan_keys = [k for k in row if k not in header_set and k != ""]
        for k in orphan_keys:
            if not row.get(""):
                row[""] = k
            del row[k]
    return rows


# ── Rule interpretation ───────────────────────────────────────────────────────

def _load_doc_type_rules(doc_type: str) -> str:
    rules_file = _PROMPTS_DIR / f"{doc_type}_rules.txt"
    if rules_file.exists():
        return rules_file.read_text(encoding="utf-8")
    return ""


def _serialize_table(headers: list, rows: list, max_rows: int = 15) -> str:
    if not rows:
        return "No rows extracted."
    lines = []
    if headers:
        lines.append(" | ".join(str(h) for h in headers))
        lines.append("-" * 60)
    for row in rows[:max_rows]:
        lines.append(" | ".join(f"{k}: {v}" for k, v in row.items()))
    if len(rows) > max_rows:
        lines.append(f"... ({len(rows) - max_rows} more rows)")
    return "\n".join(lines)


RULES_PROMPT = """You are a financial document rules analyst.

{doc_type_context}

You have:
  1. A FULL TABLE extracted from a data table in the document (all rows and headers)
  2. SURROUNDING PARAGRAPH TEXT — clauses and prose around or near the table

Your task: combine both sources to extract the COMPLETE RULE that governs this field.

KEY NAME: "{key_name}"
KEY DESCRIPTION: "{key_desc}"

TABLE EXTRACTION RESULT:
  Table Title : {table_title}
  Headers     : {headers}
  Confidence  : {confidence}

  Rows:
{table_summary}

SURROUNDING PARAGRAPH TEXT (clauses near the table):
{surrounding_text}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
THINKING PROCESS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Before producing output, reason through the following internally:

1. ANCHOR — read the full table and identify the thresholds/values relevant to
   the key name. If confidence is low, weight the paragraph text higher.

2. SCAN CONDITIONS — search the paragraph text for trigger phrases:
   - "if", "when", "provided that", "so long as", "at any time that"

3. SCAN CONSEQUENCES — search for outcome phrases:
   - "shall constitute an Event of Default", "shall be increased by",
     "shall not be permitted", "shall repay"

4. SCAN EXCEPTIONS — search for carve-out phrases:
   - "unless", "except", "other than", "notwithstanding"

5. SCAN MEASUREMENT — search for testing/frequency phrases:
   - "tested quarterly", "as of the last day of", "on each Reporting Date"

6. COMPOSE — combine the table thresholds + conditions + consequences + exceptions
   into a single coherent rule statement. If no clauses are found,
   summarize the table structure cleanly.

7. VERIFY — confirm that no invented conditions or values appear in your output.

Do NOT expose this reasoning in your output.
Only the final structured JSON should appear.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Return ONLY JSON, no explanation:
{{
  "rule_context": "<complete rule: condition + thresholds + consequence + exceptions, max 3 sentences>",
  "condition": "<what must be true for this table to apply, or null>",
  "consequence": "<what happens when threshold is breached, or null>",
  "exception": "<any carve-outs or exceptions, or null>",
  "measurement_basis": "<how/when this is measured, or null>",
  "page": <page number or null>,
  "confidence": "high/medium/low"
}}"""


def _run_rules_llm(key_name: str, key_desc: str,
                   table_result: dict, surrounding_text: str,
                   client, doc_type: str) -> dict:
    """Call the LLM to extract rule context from the parsed table + surrounding text."""
    print(f"  [TableExtractor] Extracting rule for '{key_name}'")

    rows        = table_result.get("rows") or []
    headers     = table_result.get("headers") or []
    table_title = table_result.get("table_title") or "Unknown Table"
    confidence  = table_result.get("confidence", "low")
    page        = table_result.get("page")

    table_summary    = _serialize_table(headers, rows)
    doc_type_context = _load_doc_type_rules(doc_type)

    prompt = RULES_PROMPT.format(
        doc_type_context = doc_type_context,
        key_name         = key_name,
        key_desc         = key_desc,
        table_title      = table_title,
        headers          = ", ".join(str(h) for h in headers) or "N/A",
        confidence       = confidence,
        table_summary    = table_summary,
        surrounding_text = surrounding_text[:3000] if surrounding_text else "No surrounding paragraph text available.",
    )

    try:
        result = client.chat_json(prompt, max_tokens=768)
    except Exception as e:
        print(f"  [TableExtractor] Rules LLM error: {e}")
        result = None

    if not isinstance(result, dict):
        return {
            "rule_context": None, "condition": None, "consequence": None,
            "exception": None, "measurement_basis": None,
            "page": page, "confidence": confidence,
        }

    if result.get("page") is None:
        result["page"] = page

    print(f"  [TableExtractor] rule={str(result.get('rule_context', ''))[:80]}")
    return result


# ── Main entry point ──────────────────────────────────────────────────────────

_EMPTY = {
    "table_title": None, "headers": [], "rows": [],
    "page": None, "confidence": "low", "reasoning": "No table text provided",
    "rule_context": None, "condition": None, "consequence": None,
    "exception": None, "measurement_basis": None,
    "_rule_llm_called": False,
}


def run(key_name: str, key_desc: str,
        page_texts: str,
        surrounding_text: str = "",
        client=None,
        doc_type: str = "loan",
        section_topic: str = "") -> dict:
    """
    Parse the HTML table for key_name and optionally extract rule context.

    Args:
        key_name         : field name to extract
        key_desc         : field description
        page_texts       : OCR output from GLM (contains HTML tables)
        surrounding_text : paragraph text around the table pages
                           (passed from orchestrator; used only for covenant keys)
        client           : LLMClient for rule interpretation (agent "rules")
                           not used when key is not a covenant type
        doc_type         : "loan", "isda", "invoice", "compliance_report"
        section_topic    : section topic from Document Map (used as title hint)

    Returns:
        {
            table_title, headers, rows, page, confidence, reasoning,
            rule_context, condition, consequence, exception, measurement_basis,
            _rule_llm_called  (bool — True when rule LLM was invoked)
        }
    """
    print(f"  [TableExtractor] Extracting '{key_name}' from {len(page_texts)} chars")

    if not page_texts.strip():
        return dict(_EMPTY)

    effective_key  = section_topic.strip() or key_name
    effective_desc = key_desc or (key_name if section_topic else "")

    # ── HTML parse (primary path with GLM) ───────────────────────────────────
    html_tables = _parse_html_tables(page_texts)
    if not html_tables:
        print(f"  [TableExtractor] No HTML tables found in page text")
        return {**dict(_EMPTY), "reasoning": "No HTML tables found in OCR output"}

    chosen = _select_table_by_key(html_tables, effective_key, effective_desc)
    if not chosen or not chosen["rows"]:
        return {**dict(_EMPTY), "reasoning": "No matching table found for key"}

    headers = chosen["headers"]
    rows    = _normalize_label_column(headers, chosen["rows"])

    print(f"  [TableExtractor] HTML parse → table='{chosen['title']}'  rows={len(rows)}  conf=high")

    table_result = {
        "table_title": chosen["title"] or key_name,
        "headers":     headers,
        "rows":        rows,
        "page":        chosen.get("page"),
        "confidence":  "high",
        "reasoning":   "Parsed directly from HTML table in OCR output",
    }

    # ── Rule interpretation (only for covenant/obligation keys) ───────────────
    rule_fields = {
        "rule_context": None, "condition": None, "consequence": None,
        "exception": None, "measurement_basis": None,
        "_rule_llm_called": False,
    }

    if is_covenant_key(key_desc) and client is not None:
        rule_out = _run_rules_llm(
            key_name         = key_name,
            key_desc         = key_desc,
            table_result     = table_result,
            surrounding_text = surrounding_text,
            client           = client,
            doc_type         = doc_type,
        )
        rule_fields = {
            "rule_context":      rule_out.get("rule_context"),
            "condition":         rule_out.get("condition"),
            "consequence":       rule_out.get("consequence"),
            "exception":         rule_out.get("exception"),
            "measurement_basis": rule_out.get("measurement_basis"),
            "_rule_llm_called":  True,
        }

    return {**table_result, **rule_fields}
