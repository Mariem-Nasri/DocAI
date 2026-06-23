# ============================================================
# TESSERACT OUTPUT INSPECTOR
# Run this to see what Tesseract actually produced
# ============================================================

import os
import re
import pytesseract
from PIL import Image
from pdf2image import convert_from_path

# ------------------------------------------------------------
# CONFIGURATION
# ------------------------------------------------------------
PDF_PATH          = "/home/mariem/deepdoctection_project/data/output/scanned_Test2.pdf"
GROUND_TRUTH_PATH = "/home/mariem/deepdoctection_project/data/benchmark_results/lighton/scanned_test2.txt"

TESSERACT_LANG    = "fra+eng"
TESSERACT_CONFIG  = "--oem 3 --psm 6"
DPI               = 150
PAGES_TO_INSPECT  = 20 # how many pages to show

pytesseract.pytesseract.tesseract_cmd = "tesseract"

Image.MAX_IMAGE_PIXELS = None

# ------------------------------------------------------------
# HELPERS
# ------------------------------------------------------------

def strip_html(text: str) -> str:
    text = re.sub(r'<[^>]+>', ' ', text)
    text = re.sub(r'\s+', ' ', text)
    return text.strip()


def pdf_to_images(pdf_path, dpi=150):
    return convert_from_path(pdf_path, dpi=dpi)


def extract_text_tesseract(image):
    return pytesseract.image_to_string(
        image,
        lang=TESSERACT_LANG,
        config=TESSERACT_CONFIG
    ).strip()

# ------------------------------------------------------------
# INSPECT
# ------------------------------------------------------------

def inspect(pdf_path, gt_path, pages_to_show=3):

    # load ground truth
    with open(gt_path, "r", encoding="utf-8") as f:
        ground_truth = f.read().strip()

    gt_clean = strip_html(ground_truth)

    # convert PDF
    print(f"Converting first {pages_to_show} pages...")
    pages = pdf_to_images(pdf_path, dpi=DPI)
    pages = pages[:pages_to_show]

    for page_idx, page_img in enumerate(pages):

        print("\n" + "="*70)
        print(f"PAGE {page_idx + 1}")
        print("="*70)

        # run tesseract
        predicted = extract_text_tesseract(page_img)

        # ground truth for this page (approximate split by page)
        gt_lines   = gt_clean.split("\n")
        lines_per_page = max(1, len(gt_lines) // len(pages))
        start = page_idx * lines_per_page
        end   = start + lines_per_page
        gt_page = "\n".join(gt_lines[start:end])

        print("\n--- TESSERACT OUTPUT ---")
        print(predicted[:600] if predicted else "[EMPTY]")

        print("\n--- GROUND TRUTH (approx) ---")
        print(gt_page[:600] if gt_page else "[EMPTY]")

        print("\n--- OBSERVATIONS ---")
        # auto detect obvious failures
        if not predicted.strip():
            print("⚠ EMPTY OUTPUT — Tesseract produced nothing")
        elif len(predicted) < 50:
            print("⚠ VERY SHORT OUTPUT — likely failed to read the page")
        else:
            print(f"✓ Output length : {len(predicted)} chars")

        # check if numbers/percentages survived
        import re
        pred_numbers = re.findall(r'\d+\.?\d*\s*%?', predicted)
        gt_numbers   = re.findall(r'\d+\.?\d*\s*%?', gt_page)
        print(f"  Numbers in output      : {len(pred_numbers)}")
        print(f"  Numbers in ground truth: {len(gt_numbers)}")

        # check for table-like content
        if any(c in predicted for c in ['|', '\t']):
            print("  Table separators found : yes (|  or tab)")
        else:
            print("  Table separators found : no — tables likely lost")

        # check for French characters
        french_chars = set('àâäéèêëîïôùûüçœæ')
        pred_french  = any(c in predicted.lower() for c in french_chars)
        gt_french    = any(c in gt_page.lower()   for c in french_chars)
        print(f"  French chars in output : {'yes' if pred_french else 'no'}")
        print(f"  French chars in GT     : {'yes' if gt_french  else 'no'}")
        if gt_french and not pred_french:
            print("  ⚠ French characters lost — substitution errors likely")


if __name__ == "__main__":
    inspect(PDF_PATH, GROUND_TRUTH_PATH, pages_to_show=PAGES_TO_INSPECT)