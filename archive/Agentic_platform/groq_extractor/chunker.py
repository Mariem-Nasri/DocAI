"""
extractor/chunker.py
─────────────────────
Splits long OCR text into manageable chunks.

Groq handles up to 128k tokens but we keep chunks at ~12k tokens
(~48k chars) to stay well within limits and keep responses fast.
"""

import re

MAX_CHUNK_CHARS = 48_000
OVERLAP_CHARS   =  2_000


def split_by_pages(ocr_text: str) -> dict[int, str]:
    """Split OCR text into {page_number: page_text} using --- Page N --- markers."""
    pages   = {}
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
    """Split text into overlapping chunks, breaking at paragraph boundaries."""
    if len(text) <= max_chars:
        return [text]

    chunks = []
    start  = 0
    while start < len(text):
        end = start + max_chars
        if end >= len(text):
            chunks.append(text[start:])
            break
        # Prefer paragraph boundary
        break_at = text.rfind("\n\n", start, end)
        if break_at <= start:
            break_at = text.rfind("\n", start, end)
        if break_at <= start:
            break_at = end

        chunks.append(text[start:break_at])
        start = max(start + 1, break_at - overlap)

    return chunks


def get_relevant_chunks(ocr_text: str, page: int | None, section: str | None) -> list[str]:
    """Return the most relevant chunk(s) for a given key."""
    if page is not None:
        pages     = split_by_pages(ocr_text)
        page_text = pages.get(page, ocr_text)
    else:
        page_text = ocr_text

    # Narrow to section if known
    if section:
        idx = page_text.lower().find(section.lower())
        if idx != -1:
            snippet   = page_text[idx:]
            end_match = re.search(r"\n{3,}", snippet)
            if end_match:
                snippet = snippet[: end_match.start() + 500]
            if len(snippet) >= 200:
                return chunk_text(snippet)

    return chunk_text(page_text)
