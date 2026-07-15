"""
agents/agent_extract_terms_rules.py
─────────────────────────────────────
Single-pass extraction of key TERMS and financial RULES from the full
OCR text. Replaces the two sequential agents (agent_extract_all_terms +
agent_extract_all_rules) with ONE LLM call per chunk — half the calls,
and the prompt demands short plain-language facts instead of verbatim
clause dumps, which also cuts generated tokens (the dominant cost on a
local GPU) by ~3×.

Output style is banker-friendly:
  term:  "Closing Date"        → "December 31, 2025"
  rule:  "Front-end Fee"       → "Borrower pays 0.25% of the loan amount"

Returns: (terms, rules)
  terms = [{term, definition, type, page}]
  rules = [{rule_name, condition, threshold, category, page}]
"""

import re

from .page_splitter import split_pages, chunk_pages_by_chars

# One combined relevance filter — chunks with neither term-like nor
# rule-like language are skipped without an LLM call.
# Supports both English and French document terms, plus MAD currency.
_SIGNALS = re.compile(
    r"%|\bshall\b|\bmust\b|\bagrees?\s+to\b|\bcovenants?\b|\bcondition\b|"
    r"\bfee\b|\brate\b|\bratio\b|\bmargin\b|\binterest\b|\bpayment\b|"
    r"\brepay|\binstal|\bdisburse|\bthreshold\b|\bdefault\b|\bmaturity\b|"
    r"\bdeadline\b|\bdate\b|\bamount\b|\bwithdraw|\brefund|\bcancel|"
    r"\b(?:eur|usd|gbp|tnd|chf|mad)\b|\bexceed|"
    r"\b(?:devra|devront|doit|doivent|engage|covenant|frais|taux|marge|intérêt|paiement|rembourser|amortissement|seuil|défaut|échéance|montant|retrait|remboursement|annulation|dépasser|excéder)\b",
    re.IGNORECASE,
)


def _parse_int_page(val) -> int | None:
    """Safely parse LLM-returned page values into integers, returning None if invalid."""
    if val is None or val == "":
        return None
    try:
        return int(val)
    except (ValueError, TypeError):
        # Fallback to search for digits in string
        m = re.search(r'\d+', str(val))
        if m:
            return int(m.group())
    return None

COMBINED_PROMPT = """You are a financial analyst summarizing a legal/financial document for a banker.
From the text below, extract the KEY FACTS. Write everything in SIMPLE, PLAIN language — never copy long legal sentences.

Extract two kinds of items:

1. "terms" — concrete facts with a clear value:
   - Dates and deadlines (closing date, effectiveness deadline, maturity date, payment dates)
   - Amounts and currencies (loan amount, advance limits, caps)
   - Percentages and rates (interest rate, fees, spreads, installment shares)
   - Named parties and their roles
   - Durations and periods

2. "rules" — financial obligations or conditions:
   - Fees and pricing (what is paid, how much, when)
   - Repayment and disbursement conditions
   - Covenants and restrictions (what the borrower must or must not do)
   - Default triggers and their thresholds

STRICT RULES:
- "definition" and "condition" must each be ONE short sentence, maximum 25 words, rewritten in your own simple words.
  GOOD: "The Closing Date is December 31, 2025."
  GOOD: "Borrower pays a front-end fee of 0.25% of the loan amount."
  BAD:  "Notwithstanding the provisions of Part B.1(b) of this Section, if any of the DLRs under Category..."
- Always include the concrete number, date, or amount when one exists.
- If the value is NOT stated in this text, DO NOT include the item at all. Never output "not specified", "not stated", or "implied".
- SKIP: addresses, contact details, notices procedure, definitions of who parties are, section cross-references, administrative boilerplate.
- Do not invent facts. Only extract what is stated.

DOCUMENT PAGES {page_range}:
{text}

Return ONLY valid JSON, exactly this shape:
{{
  "terms": [
    {{"term": "<short name>", "definition": "<one simple sentence with the concrete value>", "type": "date|amount|rate|party|duration|other", "page": <number>}}
  ],
  "rules": [
    {{"rule_name": "<short name>", "condition": "<one simple sentence>", "threshold": "<value or null>", "category": "fee|payment|covenant|restriction|default|pricing_grid|other", "page": <number>}}
  ]
}}
If nothing relevant is in this section, return {{"terms": [], "rules": []}}."""


# Entries with no actual value are noise — the model was told not to emit
# them, but smaller models still do. Drop them outright.
_NO_VALUE = re.compile(
    r"not\s+(?:specified|stated|explicitly|directly|provided|mentioned)|"
    r"not\s+applicable|\bn/?a\b|\bunknown\b|\bimplied\b|related to other|"
    r"see\s+(?:section|schedule|above|below)",
    re.IGNORECASE,
)


def _quality(text: str) -> tuple:
    """Rank extracted statements: concrete (has digits) beats vague, then longer."""
    return (bool(re.search(r"\d", text)), len(text))


def _dedupe(items: list[dict], name_key: str, text_key: str) -> list[dict]:
    """Drop no-value noise; keep one entry per name, preferring concrete values."""
    seen: dict[str, dict] = {}
    for it in items:
        name = str(it.get(name_key, "")).strip()
        text = str(it.get(text_key, "")).strip()
        if not name or not text or _NO_VALUE.search(text):
            continue
        key = name.lower()
        if key not in seen or _quality(text) > _quality(str(seen[key].get(text_key, ""))):
            seen[key] = it
    return sorted(seen.values(), key=lambda x: (x.get("page") or 0, str(x.get(name_key, ""))))


def run(ocr_text: str, client, should_stop=None) -> tuple[list[dict], list[dict]]:
    """
    Extract key terms and financial rules in a single pass over the document.

    Args:
        ocr_text    : full OCR text with PAGE markers
        client      : LLMClient instance
        should_stop : optional callable — if it returns True, extraction stops
                      after the current chunk finishes

    Returns:
        (terms, rules) — see module docstring for shapes
    """
    pages  = split_pages(ocr_text)
    chunks = chunk_pages_by_chars(pages, max_chars=9000)

    terms: list[dict] = []
    rules: list[dict] = []
    skipped = 0

    for i, chunk in enumerate(chunks):
        if should_stop and should_stop():
            print(f"  [TermsRules] Stop requested — halting after chunk {i}")
            break
        page_nums  = [p for p, _ in chunk]
        text       = "\n\n".join(f"[Page {p}]\n{t}" for p, t in chunk)
        page_range = f"{page_nums[0]}–{page_nums[-1]}" if len(page_nums) > 1 else str(page_nums[0])

        if not _SIGNALS.search(text):
            skipped += 1
            continue

        prompt = COMBINED_PROMPT.format(page_range=page_range, text=text)

        try:
            # Log progress and call the LLM
            print(f"  [TermsRules] Calling LLM for pages {page_range} (chars={len(text)})", flush=True)
            # Concise summaries: ~10-20 items × ~30 tokens each fits easily
            result = client.chat_json(prompt, max_tokens=1500)
            print(f"  [TermsRules] LLM returned type={type(result).__name__}", flush=True)
        except Exception as e:
            print(f"  [TermsRules] LLM error on pages {page_range}: {e}", flush=True)
            continue

        if not isinstance(result, dict):
            print(f"  [TermsRules] Unexpected LLM output on pages {page_range}: {repr(result)[:200]}", flush=True)
            continue

        for item in result.get("terms", []) or []:
            if isinstance(item, dict):
                terms.append({
                    "term":       str(item.get("term", "")).strip(),
                    "definition": str(item.get("definition", "")).strip(),
                    "type":       str(item.get("type", "other")).strip(),
                    "page":       _parse_int_page(item.get("page")),
                })
        for item in result.get("rules", []) or []:
            if isinstance(item, dict):
                rules.append({
                    "rule_name": str(item.get("rule_name", "")).strip(),
                    "condition": str(item.get("condition", "")).strip(),
                    "threshold": item.get("threshold"),
                    "category":  str(item.get("category", "other")).strip(),
                    "page":      _parse_int_page(item.get("page")),
                })

        print(f"  [TermsRules] pages {page_range}: +{len(result.get('terms') or [])} terms, "
              f"+{len(result.get('rules') or [])} rules")

    if skipped:
        print(f"  [TermsRules] Skipped {skipped}/{len(chunks)} chunks with no relevant language")

    return (
        _dedupe(terms, "term", "definition"),
        _dedupe(rules, "rule_name", "condition"),
    )
