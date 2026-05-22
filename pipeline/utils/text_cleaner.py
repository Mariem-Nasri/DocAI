"""
utils/text_cleaner.py
──────────────────────
Clean OCR output before feeding to LLM agents.

GLM-OCR outputs rich markdown (LaTeX math, image refs, HTML) which confuses
small models like qwen2.5:7b. This module strips that noise while preserving
the actual document text.
"""

import re


def clean_ocr_text(text: str) -> str:
    """
    Remove markdown/LaTeX/HTML noise from GLM-OCR output.

    Handles:
    - LaTeX math: $19^{\\mathrm{th}}$ → 19th
    - Image refs: ![](page=0,bbox=[...]) → (removed)
    - HTML tags:  <div align="center"> → (removed)
    - Markdown bold/italic: **text** → text
    - Escaped LaTeX: \\text{...} → text

    Preserves:
    - Page markers (===== PAGE N =====)
    - Actual document text
    - Numbers, currencies, dates
    """
    if not text:
        return text

    # Remove image references: ![alt](url) or ![](...)
    text = re.sub(r'!\[.*?\]\(.*?\)', '', text)

    # Remove non-table HTML tags (layout/formatting only)
    # Keep: <table>, <tr>, <td>, <th>, <thead>, <tbody>, <tfoot>
    text = re.sub(
        r'<(?!/?(table|tr|td|th|thead|tbody|tfoot)\b)[^>]+>',
        '',
        text,
        flags=re.IGNORECASE,
    )

    # LaTeX ordinals: $19^{\mathrm{th}}$ → 19th
    def _latex_ordinal(m):
        inner = m.group(1)
        # Extract base number and suffix
        num_m = re.search(r'(\d+)\^?\{?\\?(?:mathrm|text|rm)?\{?([a-z]{2})\}?\}?', inner)
        if num_m:
            return num_m.group(1) + num_m.group(2)
        # Generic: strip LaTeX and return inner text
        clean = re.sub(r'\\[a-zA-Z]+\{([^}]*)\}', r'\1', inner)
        clean = re.sub(r'[\\{}^_]', '', clean)
        return clean.strip()

    text = re.sub(r'\$([^$]+)\$', _latex_ordinal, text)

    # Remove remaining LaTeX commands: \textbf{x} → x
    text = re.sub(r'\\[a-zA-Z]+\{([^}]*)\}', r'\1', text)

    # Remove bare LaTeX escapes: \something
    text = re.sub(r'\\[a-zA-Z]+\b', '', text)

    # Remove markdown bold/italic markers: **text** → text, *text* → text
    text = re.sub(r'\*{1,3}([^*]+)\*{1,3}', r'\1', text)

    # Keep markdown headers (## Section Name) — they identify sections for the LLM

    # Collapse multiple blank lines
    text = re.sub(r'\n{3,}', '\n\n', text)

    return text.strip()
