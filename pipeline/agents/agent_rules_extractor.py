"""
agents/agent_rules_extractor.py
─────────────────────────────────
Rules Sub-Agent — sits under the Tables Agent

Takes:
  1. The full table extraction output from agent_tables.py (rows + headers)
  2. Surrounding paragraph text (clauses near the table)

Combines both to extract:
  - Exact rule / condition
  - Threshold values
  - Exceptions / carve-outs
  - Context that makes the table value meaningful

Called when the key type is "table" AND the key description suggests
a rule, condition, or covenant (not just a simple lookup value).

Uses gemma2-9b-it (Groq) or qwen2.5:7b (Ollama).
"""

from pathlib import Path

_PROMPTS_DIR = Path(__file__).parent / "prompts"

COVENANT_INDICATORS = [
    "shall", "must", "covenant", "obligation", "condition",
    "requirement", "clause", "permitted", "restricted", "prohibited",
    "trigger", "threshold", "breach", "default", "maintenance",
]


def is_covenant_key(key_desc: str) -> bool:
    """Return True if the key description suggests a covenant or obligation."""
    lower = key_desc.lower()
    return any(w in lower for w in COVENANT_INDICATORS)


def _load_doc_type_rules(doc_type: str) -> str:
    """Load doc-type-specific rules prompt context if available."""
    rules_file = _PROMPTS_DIR / f"{doc_type}_rules.txt"
    if rules_file.exists():
        return rules_file.read_text(encoding="utf-8")
    return ""


def _serialize_table(headers: list, rows: list, max_rows: int = 15) -> str:
    """
    Serialize the extracted table rows into a readable text block for the LLM.
    Keeps at most max_rows rows to stay within token budget.
    """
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
   - These define WHEN the table values apply.

3. SCAN CONSEQUENCES — search for outcome phrases:
   - "shall constitute an Event of Default", "shall be increased by",
     "shall not be permitted", "shall repay"
   - These define WHAT HAPPENS when a threshold is breached.

4. SCAN EXCEPTIONS — search for carve-out phrases:
   - "unless", "except", "other than", "notwithstanding"
   - These define situations where the rule does NOT apply.

5. SCAN MEASUREMENT — search for testing/frequency phrases:
   - "tested quarterly", "as of the last day of", "on each Reporting Date"
   - These define HOW and WHEN compliance is measured.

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


def run(key_name: str, key_desc: str,
        table_result: dict,
        surrounding_text: str,
        client,
        doc_type: str = "loan") -> dict:
    """
    Combine full table output + surrounding paragraph context to extract the complete rule.

    Args:
        key_name         : field name
        key_desc         : field description
        table_result     : output from agent_tables.run() — {headers, rows, table_title, confidence, page}
        surrounding_text : paragraph text from pages around the table
        client           : LLMClient (agent_rules)
        doc_type         : "loan", "isda", "invoice", "compliance_report"

    Returns:
        {rule_context, condition, consequence, exception, measurement_basis, page, confidence}
    """
    print(f"  [Rules] Extracting rule for '{key_name}'")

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
        print(f"  [Rules] LLM error: {e}")
        result = None

    if not isinstance(result, dict):
        return {
            "rule_context":      None,
            "condition":         None,
            "consequence":       None,
            "exception":         None,
            "measurement_basis": None,
            "page":              page,
            "confidence":        confidence,
        }

    if result.get("page") is None:
        result["page"] = page

    print(f"  [Rules] rule={str(result.get('rule_context', ''))[:80]}")
    return result
