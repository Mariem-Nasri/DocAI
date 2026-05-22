"""
Convert an OCR full-report .txt file (produced by Analyse_doct_BEST.py)
into a structured .json file with pages, text blocks, and tables as
list-of-lists of cell strings.

Usage:
    python3 txt_to_json.py <path/to/report.txt>

Output: same directory, same stem, .json extension.
"""

import json
import re
import sys
from pathlib import Path


# ── Helpers ──────────────────────────────────────────────────────────────────

def _ascii_to_rows(ascii_block: str) -> list[list[str]]:
    """Parse box-drawing ASCII table into list-of-lists of cell strings."""
    rows = []
    for line in ascii_block.split("\n"):
        s = line.strip()
        if s.startswith("│") and s.endswith("│"):
            cells = [c.strip() for c in s[1:-1].split("│")]
            rows.append(cells)
    return rows


def _split_pages(text: str) -> list[tuple[int, str]]:
    """Return [(page_number, page_content_str), ...]."""
    # Pages are separated by  ==============================\nPAGE N\n==============================
    pattern = re.compile(
        r"={20,}\nPAGE\s+(\d+)\n={20,}\n",
        re.MULTILINE,
    )
    pages = []
    matches = list(pattern.finditer(text))
    for i, m in enumerate(matches):
        page_num = int(m.group(1))
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        pages.append((page_num, text[start:end]))
    return pages


def _parse_page(page_num: int, raw: str) -> dict:
    """
    Split a page's raw text into text blocks and tables.

    Tables are delimited by a label line:
        [Table N | Confidence: 0.NN]
    followed by the ASCII box.
    """
    # Pattern for table label
    table_label_re = re.compile(
        r"\[Table\s+(\d+)\s*\|\s*Confidence:\s*([\d.]+)(.*?)\]\s*\n"
        r"([\s\S]*?)(?=\n\[Table\s|\Z)",
        re.MULTILINE,
    )

    text_parts: list[str] = []
    tables: list[dict] = []

    # Find all table blocks
    table_spans = []
    for m in table_label_re.finditer(raw):
        table_spans.append((m.start(), m.end(), m))

    # Collect text between tables
    prev_end = 0
    for start, end, m in table_spans:
        chunk = raw[prev_end:start].strip()
        if chunk:
            text_parts.append(chunk)
        # Parse table
        t_idx = int(m.group(1))
        confidence = float(m.group(2))
        flags = m.group(3)
        is_continuation = "CONTINUATION" in flags.upper()
        ascii_block = m.group(4).strip()
        rows = _ascii_to_rows(ascii_block)
        tables.append({
            "index": t_idx,
            "confidence": confidence,
            "is_continuation": is_continuation,
            "rows": rows,
        })
        prev_end = end

    # Remaining text after last table
    tail = raw[prev_end:].strip()
    if tail:
        text_parts.append(tail)

    return {
        "page_number": page_num,
        "text": "\n\n".join(text_parts),
        "tables": tables,
    }


# ── Main ─────────────────────────────────────────────────────────────────────

def convert(txt_path: Path) -> Path:
    text = txt_path.read_text(encoding="utf-8")

    # Extract header metadata
    source, generated = "", ""
    for line in text.splitlines()[:3]:
        if line.startswith("====="):
            m = re.search(r"REPORT:\s*(.+?)\s*=====", line)
            if m:
                source = m.group(1)
        elif line.startswith("Generated:"):
            generated = line.replace("Generated:", "").strip()

    pages_raw = _split_pages(text)
    pages_json = [_parse_page(n, raw) for n, raw in pages_raw]

    doc = {
        "source": source,
        "generated": generated,
        "pages": pages_json,
    }

    out = txt_path.with_suffix(".json")
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"✅ JSON written: {out}")
    print(f"   {len(pages_json)} pages | "
          f"{sum(len(p['tables']) for p in pages_json)} tables")
    return out


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 txt_to_json.py <report.txt>")
        sys.exit(1)
    convert(Path(sys.argv[1]))
