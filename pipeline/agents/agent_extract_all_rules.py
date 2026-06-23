"""
agents/agent_extract_all_rules.py
────────────────────────────────────
Scans the full OCR text and extracts ALL financial rules, covenants,
obligations, and conditions found in the document.

A "financial rule" includes:
  - Financial covenants (leverage ratio shall not exceed 4.5x)
  - Fee structures (commitment fee, margin, spread)
  - Payment schedules and amounts
  - Interest rate conditions
  - Default triggers with financial thresholds
  - Conditions precedent that are financial in nature
  - Restrictions on financial actions

Returns: [{ rule_name, condition, threshold, category, page }]
"""

from .page_splitter import split_pages, chunk_pages


RULES_PROMPT = """You are a financial document analyst specializing in loan agreements and financial contracts.
Extract ALL financial rules, covenants, pricing grids, and conditions from the text below.

INCLUDE:
  - Financial covenants with thresholds (leverage ratio ≤ 4.5x, debt-to-GDP < 70%)
  - Pricing grids and rate tables (every row is a separate rule — see format below)
  - Fee structures (commitment fee, front-end fee, margin, spread, interest rate)
  - Payment schedules and amounts (repayment dates, instalment amounts, disbursement conditions)
  - Interest rate rules (fixed/variable rate conditions, reference rate formulas, caps/floors)
  - Default triggers with financial thresholds (missed payment > X days, ratio breach)
  - Restrictions on financial actions (cannot incur debt exceeding X, no dividends if ratio > Y)
  - DLR indicators and disbursement-linked conditions from tables

DO NOT include:
  - Contact information, addresses, or names of representatives
  - Definitions of parties (who the Borrower is, who the Bank is)
  - Administrative procedures without measurable financial content
  - General program objectives or policy commitments without thresholds

PRICING GRID TABLES — CRITICAL INSTRUCTION:
When you see a table like a Leverage Ratio Grid or Pricing Grid, extract EACH ROW as a separate rule.
Format the condition as: "When [metric] [operator] [value]: [col1] = [val1], [col2] = [val2], ..."

Example — for a Leverage Ratio Grid:
  Row "≥ 3.00x | LIBOR = 2.25% | ABR = 1.25% | Fee = 0.50%" becomes:
  {{
    "rule_name": "Leverage Ratio Pricing — ≥ 3.00x",
    "condition": "When Leverage Ratio ≥ 3.00x: LIBOR Loans = 2.25%, ABR Loans = 1.25%, Commitment Fee Rate = 0.50%",
    "threshold": "≥ 3.00x",
    "category": "pricing_grid",
    "page": <number>
  }}

DOCUMENT PAGES {page_range}:
{text}

For each rule found, extract:
- "rule_name": concise name (e.g. "Leverage Ratio Pricing — ≥ 3.00x", "Commitment Charge", "DLR 1 Prior Actions")
- "condition": full IF/THEN statement — "When [condition]: [metric1] = [val1], [metric2] = [val2]" for grids; verbatim text for covenants
- "threshold": the trigger value or range (e.g. "≥ 3.00x", "< 2.00x and ≥ 1.00x", "0.25%", "90 days") — null if none
- "category": one of "covenant", "pricing_grid", "threshold", "payment", "condition_precedent", "restriction", "fee", "other"
- "page": the page number where it appears

Return ONLY a JSON array. If no financial rules are found in this section, return [].

[
  {{"rule_name": "...", "condition": "...", "threshold": <value or null>, "category": "...", "page": <number>}},
  ...
]"""


_CATEGORY_RANK = {
    "covenant": 6, "pricing_grid": 6, "threshold": 5, "fee": 4, "payment": 3,
    "condition_precedent": 3, "restriction": 2, "other": 1,
}


def run(ocr_text: str, client, should_stop=None) -> list[dict]:
    """
    Extract all financial rules and covenants from the full document.

    Args:
        ocr_text    : full OCR text with PAGE markers
        client      : LLMClient instance
        should_stop : optional callable — if it returns True, extraction stops
                      after the current chunk finishes

    Returns:
        list of {rule_name, condition, threshold, category, page}
    """
    pages  = split_pages(ocr_text)
    chunks = chunk_pages(pages, chunk_size=8)

    seen: dict[str, dict] = {}

    for i, chunk in enumerate(chunks):
        if should_stop and should_stop():
            print("  [AllRules] Stop requested — halting after chunk", i)
            break
        page_nums  = [p for p, _ in chunk]
        text       = "\n\n".join(f"[Page {p}]\n{t}" for p, t in chunk)
        page_range = f"{page_nums[0]}–{page_nums[-1]}" if len(page_nums) > 1 else str(page_nums[0])

        prompt = RULES_PROMPT.format(page_range=page_range, text=text[:10000])

        try:
            result = client.chat_json(prompt, max_tokens=2048)
        except Exception as e:
            print(f"  [AllRules] LLM error on pages {page_range}: {e}")
            continue

        if not isinstance(result, list):
            if isinstance(result, dict):
                result = result.get("rules", result.get("items", []))
            else:
                continue

        for item in result:
            if not isinstance(item, dict):
                continue
            name      = str(item.get("rule_name", "")).strip()
            condition = str(item.get("condition", "")).strip()
            threshold = item.get("threshold")
            category  = str(item.get("category", "other")).strip()
            page      = item.get("page")

            if not name or not condition:
                continue

            key      = name.lower()
            existing = seen.get(key)
            new_rank = _CATEGORY_RANK.get(category, 1)
            old_rank = _CATEGORY_RANK.get(existing["category"], 1) if existing else 0

            if not existing or new_rank > old_rank or (
                new_rank == old_rank and len(condition) > len(existing["condition"])
            ):
                seen[key] = {
                    "rule_name": name,
                    "condition": condition,
                    "threshold": threshold,
                    "category":  category,
                    "page":      page,
                }

    return sorted(seen.values(), key=lambda x: (x.get("page") or 0, x["rule_name"]))
