"""
chunker.py
──────────
Splits long OCR text into overlapping chunks that fit inside the
model's context window.  Qwen2.5-7B has a 32k context but at 4 GB
VRAM we cap at 8192 tokens to leave headroom for the response.

Rule of thumb:  1 token ≈ 4 characters  →  8192 tokens ≈ 32 768 chars
We use 6000 tokens (24 000 chars) per chunk with a 500-token overlap
so table headers aren't lost at chunk boundaries.
"""

import re


CHARS_PER_TOKEN = 4
MAX_CHUNK_TOKENS = 6_000
OVERLAP_TOKENS   = 500

MAX_CHUNK_CHARS  = MAX_CHUNK_TOKENS * CHARS_PER_TOKEN   # 24 000
OVERLAP_CHARS    = OVERLAP_TOKENS   * CHARS_PER_TOKEN   # 2 000


def split_by_pages(ocr_text: str) -> dict[int, str]:
    """
    Split OCR text into pages using "--- Page N ---" markers.
    Returns {page_number: page_text}.
    """
    pages: dict[int, str] = {}
    pattern = re.compile(r"---\s*Page\s+(\d+)\s*---", re.IGNORECASE)
    splits  = list(pattern.finditer(ocr_text))

    if not splits:
        return {1: ocr_text}

    for i, match in enumerate(splits):
        page_num = int(match.group(1))
        start    = match.start()
        end      = splits[i + 1].start() if i + 1 < len(splits) else len(ocr_text)
        pages[page_num] = ocr_text[start:end]

    return pages


def chunk_text(text: str, max_chars: int = MAX_CHUNK_CHARS, overlap: int = OVERLAP_CHARS) -> list[str]:
    """
    Split text into overlapping chunks.  Tries to split at paragraph
    boundaries (double newlines) to avoid cutting mid-sentence.
    """
    if len(text) <= max_chars:
        return [text]

    chunks = []
    start  = 0

    while start < len(text):
        end = start + max_chars

        if end >= len(text):
            chunks.append(text[start:])
            break

        # Try to break at the nearest paragraph boundary before `end`
        break_at = text.rfind("\n\n", start, end)
        if break_at == -1 or break_at <= start:
            break_at = text.rfind("\n", start, end)
        if break_at == -1 or break_at <= start:
            break_at = end

        chunks.append(text[start: break_at])
        start = max(start + 1, break_at - overlap)

    return chunks


def get_relevant_chunks(ocr_text: str, page: int | None, section: str | None) -> list[str]:
    """
    Return the most relevant chunk(s) for a key:
      1. If page is known, return only that page (chunked if > MAX_CHUNK_CHARS).
      2. Otherwise return the full text in chunks.
    """
    if page is not None:
        pages = split_by_pages(ocr_text)
        page_text = pages.get(page, ocr_text)
    else:
        page_text = ocr_text

    # If a section title is known, try to narrow further
    if section:
        idx = page_text.lower().find(section.lower())
        if idx != -1:
            snippet = page_text[idx:]
            # Stop at the next large gap (next table / section)
            gap = re.search(r"\n{3,}", snippet)
            if gap:
                snippet = snippet[: gap.start() + 500]   # keep a bit of context
            if len(snippet) >= 200:                        # meaningful content
                return chunk_text(snippet)

    return chunk_text(page_text)
