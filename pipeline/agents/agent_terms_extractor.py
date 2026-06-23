"""
agents/agent_terms_extractor.py
──────────────────────────────────
Terms Agent — sub-agent under Doc-Type Sub-Agent

Called when the key demands rule/term extraction from prose paragraphs
(not from a table). Handles:
  - Obligation clauses ("The Borrower shall...")
  - Fixed terms ("The Commitment Period shall be...")
  - Conditions and carve-outs
  - Cross-references between clauses

Uses doc-type specific prompt context loaded from prompts/ directory.
Uses llama-3.3-70b-versatile (Groq) or qwen2.5:7b (Ollama).
"""

import re
from pathlib import Path
import sys as _sys
_sys.path.insert(0, str(Path(__file__).parent.parent))
from utils.text_cleaner import clean_ocr_text

_PROMPTS_DIR = Path(__file__).parent / "prompts"


def _extract_relevant_windows(text: str, key_name: str,
                               window: int = 1500,
                               max_chars: int = 12000) -> str:
    """
    Find every occurrence of key_name words in text and return a merged
    context window around each hit. Handles keys appearing anywhere in the
    document — no blind prefix/tail truncation.
    """
    # Include words >= 2 chars so short but meaningful terms (Fee, Cap, IRR,
    # LTV, NPV) are not silently dropped.
    STOPWORDS = {"the", "and", "for", "with", "from", "that", "this", "of", "in", "to", "a", "an"}
    key_words = [w for w in re.split(r'\W+', key_name) if len(w) >= 2 and w.lower() not in STOPWORDS]
    if not key_words:
        return text[:max_chars]

    pattern = re.compile('|'.join(re.escape(w) for w in key_words), re.IGNORECASE)
    matches = list(pattern.finditer(text))

    if not matches:
        # Key words not found at all — fall back to document start
        return text[:max_chars]

    # Build a window around each match position
    intervals = []
    for m in matches:
        start = max(0, m.start() - window // 2)
        end   = min(len(text), m.end() + window // 2)
        intervals.append((start, end))

    # Merge overlapping windows
    merged: list[list[int]] = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])

    # Collect chunks until max_chars is reached
    parts: list[str] = []
    total = 0
    for start, end in merged:
        chunk = text[start:end]
        remaining = max_chars - total
        if remaining <= 200:
            break
        if len(chunk) > remaining:
            parts.append(chunk[:remaining])
            total += remaining
            break
        parts.append(chunk)
        total += len(chunk)

    return "\n\n[...]\n\n".join(parts)


def _load_doc_type_terms(doc_type: str) -> str:
    """Load doc-type-specific terms prompt context."""
    terms_file = _PROMPTS_DIR / f"{doc_type}_terms.txt"
    if terms_file.exists():
        return terms_file.read_text(encoding="utf-8")
    # Generic fallback
    return (
        "You are a financial document analyst extracting specific field values "
        "from legal agreements and financial documents."
    )


TERMS_PROMPT = """You are a financial and legal document analyst. Extract a specific field value from the document text below.

DOCUMENT TYPE: {doc_type_context}

FIELD TO EXTRACT: "{key_name}"
FIELD DESCRIPTION: "{key_desc}"

DOCUMENT TEXT:
{page_text}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
THINKING PROCESS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Before producing output, reason through the following internally:

1. LOCATE — scan the document text for every occurrence of the field name
   or its synonyms. Note the page and surrounding sentence.

2. CLASSIFY — determine how the value is expressed:
   - Is it a direct assignment ("X is Y", "X shall be Y", "X means Y")?
   - Is it embedded in a clause with conditions ("provided that", "unless")?
   - Is it referenced by cross-reference ("as defined in Section X")?

3. DISAMBIGUATE — if multiple occurrences exist, pick the most authoritative one:
   - Prefer the definitions section over body clauses.
   - Prefer the more specific instance over a general reference.

4. VERIFY — confirm the extracted value matches the expected type described
   in the field description. If it does not, look for an alternative passage.

5. DECIDE — if genuinely absent from the text, set value to null.
   Never invent or infer a value not present in the document.

Do NOT expose this reasoning in your output.
Only output final concise reasoning in the "reasoning" field.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

CONFIDENCE RULES:
- If value is null because the field is genuinely absent from the text
  (you scanned for it and confirmed it does not appear), set
  "found_in": "not_found" and "confidence": "high" — you are highly
  confident in the negative result.
- Otherwise, set confidence to "high"/"medium"/"low" based on how certain
  you are that the extracted value is correct.

Return ONLY valid JSON, nothing else:
{{
  "value": "<exact extracted value or null>",
  "value_raw": "<verbatim sentence containing the value, or null>",
  "page": <page number as integer or null>,
  "found_in": "definition|clause|paragraph|not_found",
  "confidence": "high|medium|low",
  "reasoning": "<one sentence explanation>"
}}"""


def _needs_terms_extraction(key_desc: str) -> bool:
    """
    Determine if this key needs the Terms Agent (paragraph-based extraction)
    vs a simple lookup. Returns True if the description suggests obligations,
    conditions, or complex terms.
    """
    if not key_desc:
        return False
    lower = key_desc.lower()
    term_indicators = [
        "shall", "must", "obligation", "covenant", "condition",
        "requirement", "clause", "agreement", "provision",
        "permitted", "restricted", "prohibited", "allowed",
        "period", "term", "duration", "trigger", "threshold",
    ]
    return any(ind in lower for ind in term_indicators)


def run(key_name: str, key_desc: str,
        page_text: str,
        client,
        doc_type: str = "loan") -> dict:
    """
    Extract terms/obligations from prose paragraphs.

    Args:
        key_name  : field name to extract
        key_desc  : field description
        page_text : concatenated text of relevant pages (paragraph content)
        client    : LLMClient (agent_terms)
        doc_type  : "loan", "isda", "invoice", "compliance_report"

    Returns:
        {value, value_raw, page, found_in, confidence, reasoning}
    """
    print(f"  [Terms] Extracting '{key_name}' from {len(page_text)} chars of paragraph text")

    if not page_text.strip():
        return {
            "value": None, "value_raw": None, "page": None,
            "found_in": "not_found", "confidence": "low",
            "reasoning": "No paragraph text provided",
        }

    # Clean OCR noise (LaTeX, HTML, image refs) before feeding to LLM
    clean_text = clean_ocr_text(page_text)

    # Dynamic extraction: find where the key actually appears in the text and
    # build context windows around those positions. Falls back to the document
    # start only when the key words are absent entirely.
    clean_text = _extract_relevant_windows(clean_text, key_name)

    doc_type_context = _load_doc_type_terms(doc_type)

    prompt = TERMS_PROMPT.format(
        doc_type_context = doc_type_context,
        key_name         = key_name,
        key_desc         = key_desc or "(no description provided)",
        page_text        = clean_text,
    )

    try:
        result = client.chat_json(prompt, max_tokens=512)
    except Exception as e:
        print(f"  [Terms] LLM error for '{key_name}': {e}")
        return {
            "value": None, "value_raw": None, "page": None,
            "found_in": "not_found", "confidence": "low",
            "reasoning": f"LLM error: {str(e)[:60]}",
        }

    if not isinstance(result, dict):
        return {
            "value": None, "value_raw": None, "page": None,
            "found_in": "not_found", "confidence": "low",
            "reasoning": "LLM returned non-dict response",
        }

    if result.get("value") is None and result.get("found_in") == "not_found":
        result["confidence"] = "high"

    print(f"  [Terms] value={result.get('value')!r}  "
          f"found_in={result.get('found_in')}  "
          f"conf={result.get('confidence')}")
    return result
