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

from pathlib import Path

_PROMPTS_DIR = Path(__file__).parent / "prompts"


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


TERMS_PROMPT = """
You are an advanced legal and financial document reasoning system.

Your task is NOT simple keyword extraction.

Your task is to:
- reconstruct semantic meaning from prose
- identify obligations and conditions
- resolve definitions and references
- interpret legal clause structure
- extract the precise text corresponding to the requested concept
- distinguish primary terms from exceptions and carve-outs

You must reason carefully before extracting.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
DOCUMENT CONTEXT
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

DOCUMENT TYPE CONTEXT:
{doc_type_context}

KEY NAME:
"{key_name}"

KEY DESCRIPTION:
"{key_desc}"

DOCUMENT TEXT:
{page_text}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
SEMANTIC EXTRACTION PRINCIPLES
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

1. CONCEPT IDENTIFICATION

Locate the clause, definition, condition, obligation,
restriction, threshold, date, party, amount, or provision
that BEST matches the requested key.

Do not rely only on literal wording.

The requested concept may appear:
- explicitly
- indirectly
- through definitions
- through references
- through conditional language
- through obligation language
- through carve-outs or exceptions

Use semantic meaning, not merely keyword similarity.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

2. LEGAL STRUCTURE REASONING

Understand the logical structure of legal prose.

Differentiate between:
- definitions
- obligations
- permissions
- prohibitions
- conditions
- exceptions
- triggers
- limitations
- thresholds
- temporal requirements
- cross-references

Identify which clause actually governs the requested concept.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

3. DEFINITIONS AND REFERENCES

Definitions may appear as:
- "[Term] means ..."
- "[Term] shall mean ..."
- references to defined terms
- incorporated provisions
- referenced sections

When necessary:
- resolve nearby references
- interpret defined terminology consistently
- follow semantic links between clauses

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

4. OBLIGATIONS AND CONDITIONS

For obligations or requirements:
- extract the FULL governing condition
- preserve important qualifiers
- preserve timing requirements
- preserve thresholds and exceptions

Do not reduce complex obligations to isolated numbers or fragments.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

5. MULTI-SENTENCE CLAUSES

Relevant meaning may span:
- multiple sentences
- semicolon-separated clauses
- bullet lists
- provisos
- parentheticals

Extract the full logically relevant portion.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

6. OCR AND DOCUMENT IMPERFECTIONS

Document text may contain:
- OCR corruption
- broken sentences
- formatting loss
- fragmented clauses
- page breaks

Reconstruct meaning conservatively when highly confident.

Do NOT invent missing language.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

7. VALUE EXTRACTION RULES

Extract:
- exact contractual language when possible
- exact numbers/dates/thresholds
- exact obligation wording
- exact party names
- exact defined terms

Never:
- paraphrase legal meaning
- summarize obligations
- infer missing values
- calculate derived values

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

8. DISAMBIGUATION

If multiple candidate clauses exist:
- prefer the clause most directly governing the concept
- prefer explicit definitions over incidental mentions
- prefer operative clauses over examples or commentary

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

9. CONFIDENCE SCORING

HIGH:
- direct governing clause found
- semantic match clear
- extraction unambiguous

MEDIUM:
- indirect inference required
- moderate ambiguity exists

LOW:
- weak semantic match
- unclear governing clause
- extraction uncertain

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

10. INTERNAL REASONING PROCESS

Before producing output:
- identify candidate clauses
- reconstruct semantic meaning
- resolve references
- distinguish conditions from exceptions
- verify governing language
- validate extracted value

Do NOT expose chain-of-thought reasoning.

Only provide concise final reasoning.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
OUTPUT FORMAT
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Return ONLY valid JSON.

{{
  "value": "<exact extracted value or null>",
  "value_raw": "<verbatim governing text or null>",
  "page": <page number or null>,
  "found_in": "definition|clause|paragraph|condition|obligation|restriction|not_found",
  "confidence": "high|medium|low",
  "reasoning": "<brief explanation>"
}}
"""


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

    doc_type_context = _load_doc_type_terms(doc_type)

    prompt = TERMS_PROMPT.format(
        doc_type_context = doc_type_context,
        key_name         = key_name,
        key_desc         = key_desc or "(no description provided)",
        page_text        = page_text[:8000],
    )

    try:
        result = client.chat_json(prompt, max_tokens=1024)
    except Exception as e:
        print(f"  [Terms] LLM error: {e}")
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

    print(f"  [Terms] value={result.get('value')!r}  "
          f"found_in={result.get('found_in')}  "
          f"conf={result.get('confidence')}")
    return result
