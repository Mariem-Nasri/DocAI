"""
Shared page splitter — no regex.

The OCR text format produced by the pipeline is:
  ==============================
  PAGE 1
  ==============================
  ...content...
  ==============================
  PAGE 2
  ==============================
  ...content...
"""

_SEP = "=" * 30


def split_pages(ocr_text: str) -> list[tuple[int, str]]:
    """
    Split OCR text into (page_number, page_text) pairs.
    Falls back to [(1, full_text)] when no PAGE markers are found.
    """
    chunks = ocr_text.split(_SEP)
    pages = []
    i = 0
    while i < len(chunks):
        chunk = chunks[i].strip()
        if chunk.upper().startswith("PAGE "):
            try:
                page_num = int(chunk.split()[1])
                content  = chunks[i + 1].strip() if i + 1 < len(chunks) else ""
                pages.append((page_num, content))
                i += 2
                continue
            except (ValueError, IndexError):
                pass
        i += 1
    return pages if pages else [(1, ocr_text)]


def chunk_pages(pages: list[tuple[int, str]], chunk_size: int = 4) -> list[list[tuple[int, str]]]:
    return [pages[i:i + chunk_size] for i in range(0, len(pages), chunk_size)]


def chunk_pages_by_chars(pages: list[tuple[int, str]], max_chars: int = 9000) -> list[list[tuple[int, str]]]:
    """
    Group pages into chunks such that the total characters in each chunk's texts
    does not exceed max_chars. Each chunk is a list of (page_num, page_text) tuples.
    Each page is kept whole (not split).
    """
    chunks = []
    current_chunk = []
    current_chars = 0
    for page_num, text in pages:
        page_len = len(text)
        if current_chunk and current_chars + page_len > max_chars:
            chunks.append(current_chunk)
            current_chunk = [(page_num, text)]
            current_chars = page_len
        else:
            current_chunk.append((page_num, text))
            current_chars += page_len
    if current_chunk:
        chunks.append(current_chunk)
    return chunks
