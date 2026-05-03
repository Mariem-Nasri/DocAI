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
