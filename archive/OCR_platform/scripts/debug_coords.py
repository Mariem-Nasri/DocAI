#!/usr/bin/env python3
"""
debug_coords.py — prints TATR cell bboxes vs DocTR word positions for ALL table pages.
Run: python scripts/debug_coords.py data/input/Test2.pdf
"""
import sys
from pathlib import Path
import deepdoctection as dd

pdf_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("OCR_platform/data/input/Test2.pdf")

def _get_bbox(obj, page_w, page_h):
    for candidate in [obj] + list(vars(obj).values() if hasattr(obj,"__dict__") else []):
        try:
            d = object.__getattribute__(candidate, "__dict__")
        except Exception:
            continue
        for k in ("_bbox","bounding_box","bbox","_bounding_box"):
            if k not in d or d[k] is None: continue
            bb = d[k]
            ulx = getattr(bb,"ulx",None) or getattr(bb,"x1",None)
            uly = getattr(bb,"uly",None) or getattr(bb,"y1",None)
            lrx = getattr(bb,"lrx",None) or getattr(bb,"x2",None)
            lry = getattr(bb,"lry",None) or getattr(bb,"y2",None)
            if None in (ulx,uly,lrx,lry): continue
            ulx,uly,lrx,lry = float(ulx),float(uly),float(lrx),float(lry)
            if getattr(bb,"absolute_coords",False) or lrx>1.5 or lry>1.5:
                if page_w>1: ulx/=page_w; lrx/=page_w
                if page_h>1: uly/=page_h; lry/=page_h
            return ulx,uly,lrx,lry
    return None

def _doctr_words(pdf_path, page_idx):
    from doctr.io import DocumentFile
    from doctr.models import ocr_predictor
    pages = DocumentFile.from_pdf(str(pdf_path))
    pred  = ocr_predictor(pretrained=True)
    result = pred([pages[page_idx]])
    words = []
    for pg in result.pages:
        for block in pg.blocks:
            for line in block.lines:
                for w in line.words:
                    (x1,y1),(x2,y2) = w.geometry
                    words.append({"text":w.value,"x_mid":(x1+x2)/2,"y_mid":(y1+y2)/2})
    return words

print("Loading analyzer WITH USE_TABLE_REFINEMENT=True ...")
analyzer = dd.get_dd_analyzer(config_overwrite=["USE_TABLE_REFINEMENT=True"])
df = analyzer.analyze(path=str(pdf_path))
df.reset_state()

doctr_cache = {}

for page_idx, page in enumerate(df):
    tables = list(page.tables) if hasattr(page,"tables") else []
    if not tables:
        continue

    page_w = float(page.width)
    page_h = float(page.height)
    table  = tables[0]
    n_rows = table.number_of_rows
    n_cols = table.number_of_columns

    tb = _get_bbox(table, page_w, page_h)
    if not tb: continue
    tx1,ty1,tx2,ty2 = tb
    tw,th = tx2-tx1, ty2-ty1
    table_h_px = th * page_h

    print(f"\n{'='*60}")
    print(f"Page {page_idx+1}  |  {n_rows}r x {n_cols}c  table_height={table_h_px:.0f}px ({th:.4f} of page)")
    print(f"  TABLE bbox: x=[{tx1:.4f},{tx2:.4f}]  y=[{ty1:.4f},{ty2:.4f}]")

    # cell bbox summary
    cells = list(table.cells)
    print(f"  {len(cells)} cells detected")

    # show unique Y ranges to see if rows are properly separated
    row_y = {}
    for cell in cells:
        r = getattr(cell,"row_number","?")
        raw = _get_bbox(cell, page_w, page_h)
        if not raw: continue
        cx1,cy1,cx2,cy2 = raw
        if cx2<=1.05 and tw>0.01:
            cy1_p = ty1+cy1*th; cy2_p = ty1+cy2*th
        else:
            cy1_p,cy2_p = cy1,cy2
        if r not in row_y:
            row_y[r] = (cy1_p, cy2_p)

    print(f"  Row Y boundaries (page-relative):")
    for r in sorted(row_y):
        y1r,y2r = row_y[r]
        print(f"    row {r}: y=[{y1r:.4f},{y2r:.4f}]  height={( y2r-y1r)*page_h:.1f}px")

    # DocTR words
    if page_idx not in doctr_cache:
        doctr_cache[page_idx] = _doctr_words(pdf_path, page_idx)
    words = doctr_cache[page_idx]
    table_words = [w for w in words if ty1-0.005 <= w["y_mid"] <= ty2+0.005]
    print(f"  DocTR words in table Y range: {len(table_words)}")

    # overlap check
    matched = 0
    for cell in cells:
        r = getattr(cell,"row_number","?")
        c = getattr(cell,"column_number","?")
        raw = _get_bbox(cell, page_w, page_h)
        if not raw: continue
        cx1,cy1,cx2,cy2 = raw
        if cx2<=1.05 and tw>0.01:
            cx1=tx1+cx1*tw; cy1=ty1+cy1*th
            cx2=tx1+cx2*tw; cy2=ty1+cy2*th
        hits = [w for w in table_words if cx1<=w["x_mid"]<=cx2 and cy1<=w["y_mid"]<=cy2]
        matched += len(hits)
    pct = 100*matched/len(table_words) if table_words else 0
    print(f"  Words matched to cells: {matched}/{len(table_words)} ({pct:.0f}%)")
    if pct < 80:
        print(f"  *** LOW MATCH — coordinate mismatch likely ***")
