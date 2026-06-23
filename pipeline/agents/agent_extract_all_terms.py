"""
agents/agent_extract_all_terms.py
───────────────────────────────────
Scans the full OCR text and extracts ALL contractual conditions.

A "condition" includes:
  - Obligations ("the Borrower shall...", "the Lender must...")
  - Prohibitions ("the Borrower shall not...", "no distribution unless...")
  - Representations and warranties ("the Borrower represents that...")
  - Conditions precedent ("it is a condition of the first disbursement that...")
  - Events of default ("it shall be an Event of Default if...")
  - Covenants ("the Borrower undertakes to maintain...")
  - Conditional clauses ("provided that...", "subject to...", "unless...")

Returns: [{ condition_name, text, type, page }]
"""

from .page_splitter import split_pages, chunk_pages


TERMS_PROMPT = """You are a legal contract analyst. Extract ALL contractual terms and conditions from the TEXT ONLY (ignore numeric pricing tables — those are handled separately).

A "term" is any clause extracted from prose text that:
  - Imposes an OBLIGATION ("shall", "must", "agrees to", "undertakes to")
  - Imposes a PROHIBITION ("shall not", "must not", "may not", "is prohibited from")
  - States a REPRESENTATION or WARRANTY ("represents that", "warrants that", "certifies that")
  - Sets a CONDITION PRECEDENT ("it is a condition of", "prior to", "before the first disbursement")
  - Defines an EVENT OF DEFAULT ("it shall be an Event of Default if", "constitutes a default")
  - Contains a COVENANT ("covenants to", "undertakes to maintain", "agrees to preserve")
  - States a conditional clause ("provided that", "subject to", "unless", "except where")

DO NOT include:
  - Rows from pricing grids or rate tables (Leverage Ratio Grid, Pricing Grid, etc.)
  - Pure definitions ("X means Y") with no conditional or obligatory content
  - Names, addresses, or contact details
  - Table of contents entries or section headings without content

DOCUMENT PAGES {page_range}:
{text}

For each term found, extract:
- "condition_name": a concise label (e.g. "Maintenance of Legal Existence", "No Additional Debt", "Event of Default — Cross Default")
- "text": the full verbatim text of the term from the document
- "type": one of "obligation", "prohibition", "representation", "condition_precedent", "event_of_default", "covenant", "other"
- "page": the page number where it appears

Return ONLY a JSON array. If no terms are found in this section, return [].

[
  {{"condition_name": "...", "text": "...", "type": "...", "page": <number>}},
  ...
]"""


_TYPE_RANK = {
    "event_of_default": 6, "covenant": 5, "condition_precedent": 5,
    "obligation": 4, "prohibition": 4, "representation": 3, "other": 1,
}


def run(ocr_text: str, client, should_stop=None) -> list[dict]:
    """
    Extract all contractual conditions from the full document.

    Args:
        ocr_text    : full OCR text with PAGE markers
        client      : LLMClient instance
        should_stop : optional callable — if it returns True, extraction stops
                      after the current chunk finishes

    Returns:
        list of {condition_name, text, type, page}
    """
    pages  = split_pages(ocr_text)
    chunks = chunk_pages(pages, chunk_size=8)

    seen: dict[str, dict] = {}

    for i, chunk in enumerate(chunks):
        if should_stop and should_stop():
            print("  [AllTerms] Stop requested — halting after chunk", i)
            break
        page_nums  = [p for p, _ in chunk]
        text       = "\n\n".join(f"[Page {p}]\n{t}" for p, t in chunk)
        page_range = f"{page_nums[0]}–{page_nums[-1]}" if len(page_nums) > 1 else str(page_nums[0])

        prompt = TERMS_PROMPT.format(page_range=page_range, text=text[:10000])

        try:
            result = client.chat_json(prompt, max_tokens=2048)
        except Exception as e:
            print(f"  [AllTerms] LLM error on pages {page_range}: {e}")
            continue

        if not isinstance(result, list):
            if isinstance(result, dict):
                result = result.get("conditions", result.get("terms", result.get("items", [])))
            else:
                continue

        for item in result:
            if not isinstance(item, dict):
                continue
            name = str(item.get("condition_name", "")).strip()
            text = str(item.get("text", "")).strip()
            typ  = str(item.get("type", "other")).strip()
            page = item.get("page")

            if not name or not text:
                continue

            key      = name.lower()
            existing = seen.get(key)
            new_rank = _TYPE_RANK.get(typ, 1)
            old_rank = _TYPE_RANK.get(existing["type"], 1) if existing else 0

            if not existing or new_rank > old_rank or (
                new_rank == old_rank and len(text) > len(existing["text"])
            ):
                seen[key] = {
                    "condition_name": name,
                    "text":           text,
                    "type":           typ,
                    "page":           page,
                }

    return sorted(seen.values(), key=lambda x: (x.get("page") or 0, x["condition_name"]))
