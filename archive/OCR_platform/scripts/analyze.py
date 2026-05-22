#!/usr/bin/env python3
"""
DeepDoctection document analysis – geometry-based table reconstruction
Usage:
    python scripts/analyze.py <input_file> [tables_only]
"""

import sys
from pathlib import Path
from datetime import datetime
import deepdoctection as dd
from PIL import Image
import numpy as np


# -------------------------------
# Geometry-based table utilities
# -------------------------------

def bbox_center(bbox):
    x1, y1, x2, y2 = bbox
    return ((x1 + x2) / 2, (y1 + y2) / 2)


def cluster_rows(cells, y_tol=10):
    rows = []
    for cell in sorted(cells, key=lambda c: c.bbox[1]):
        cy = bbox_center(cell.bbox)[1]
        placed = False
        for row in rows:
            ry = bbox_center(row[0].bbox)[1]
            if abs(cy - ry) < y_tol:
                row.append(cell)
                placed = True
                break
        if not placed:
            rows.append([cell])
    return rows


def normalize_columns(rows):
    col_centers = []
    for row in rows:
        for cell in row:
            cx = bbox_center(cell.bbox)[0]
            col_centers.append(cx)

    col_centers = sorted(col_centers)
    clusters = []

    for cx in col_centers:
        if not clusters or abs(cx - clusters[-1][0]) > 20:
            clusters.append([cx])
        else:
            clusters[-1].append(cx)

    return [int(np.mean(c)) for c in clusters]


def build_grid(table):
    cells = list(table.cells)
    if not cells:
        return []

    rows = cluster_rows(cells)
    col_centers = normalize_columns(rows)
    grid = [["" for _ in col_centers] for _ in rows]

    for r_idx, row in enumerate(rows):
        for cell in row:
            cx, _ = bbox_center(cell.bbox)
            col_idx = min(
                range(len(col_centers)),
                key=lambda i: abs(col_centers[i] - cx)
            )
            text = cell.text.strip() if cell.text else ""
            grid[r_idx][col_idx] = text

    return grid


def grid_to_ascii(grid):
    if not grid:
        return "[Empty table]"

    col_widths = [
        max(len(row[c]) for row in grid)
        for c in range(len(grid[0]))
    ]

    def hline(left, mid, right):
        return left + mid.join("─" * (w + 2) for w in col_widths) + right

    lines = [hline("┌", "┬", "┐")]

    for i, row in enumerate(grid):
        line = "│" + "│".join(
            f" {row[c]:<{col_widths[c]}} "
            for c in range(len(row))
        ) + "│"
        lines.append(line)
        if i < len(grid) - 1:
            lines.append(hline("├", "┼", "┤"))

    lines.append(hline("└", "┴", "┘"))
    return "\n".join(lines)


# -------------------------------
# Main analysis
# -------------------------------

def analyze_document(input_path, tables_only=False):
    input_path = Path(input_path)
    output_dir = Path("data/output/test00") / input_path.stem
    output_dir.mkdir(parents=True, exist_ok=True)

    print("🔧 Initializing DeepDoctection analyzer...")
    analyzer = dd.get_dd_analyzer()

    print(f"📄 Analyzing: {input_path}")
    df = analyzer.analyze(path=str(input_path))
    df.reset_state()
    page = next(iter(df))

    # Save annotated image
    image = page.viz(show_tables=True, show_layouts=not tables_only)
    Image.fromarray(image).save(output_dir / "annotated.png")

    # Save text
    if not tables_only:
        with open(output_dir / "text.txt", "w", encoding="utf-8") as f:
            f.write(page.text or "")

    # Tables
    tables_file = output_dir / "tables_ascii.txt"
    with open(tables_file, "w", encoding="utf-8") as f:
        for i, table in enumerate(page.tables, 1):
            f.write(f"\nTABLE {i}\n")
            f.write("=" * 60 + "\n\n")
            grid = build_grid(table)
            f.write(grid_to_ascii(grid))
            f.write("\n\n")

    print(f"✅ Tables saved: {tables_file}")
    print(f"🎉 Done! Output in: {output_dir}")


# -------------------------------
# Entry point
# -------------------------------

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python scripts/analyze.py <input_file> [tables_only]")
        sys.exit(1)

    analyze_document(
        sys.argv[1],
        tables_only=(len(sys.argv) > 2 and sys.argv[2] == "tables_only")
    )
