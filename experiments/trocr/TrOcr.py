# ============================================================
# TrOCR EVALUATION SCRIPT
# Run locally on VS Code — Linux
# ============================================================

# ------------------------------------------------------------
# INSTALLATIONS — run in terminal first
# pip install transformers torch torchvision
# pip install pdf2image pillow jiwer pandas tqdm
# sudo apt install poppler-utils
# ------------------------------------------------------------

import os
import re
import time
import torch
import pandas as pd
from PIL import Image
from tqdm import tqdm
from transformers import TrOCRProcessor, VisionEncoderDecoderModel
from jiwer import cer, wer
from pdf2image import convert_from_path

Image.MAX_IMAGE_PIXELS = None

# ------------------------------------------------------------
# CONFIGURATION
# ------------------------------------------------------------
PDF_PATH          = "TrOcr/pdf/scanned_Test2.pdf"
GROUND_TRUTH_PATH = "TrOcr/gt/scanned_Test2.txt"
OUTPUT_CSV        = "TrOcr/results/trocr_results.csv"

DPI               = 150
MAX_PAGES         = None  # None = all pages
MODEL_NAME        = "microsoft/trocr-base-printed"

# ------------------------------------------------------------
# LOAD MODEL
# ------------------------------------------------------------
print("Loading TrOCR model...")
print("This will download ~1GB on first run — be patient.")

device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
print(f"Using device: {device}")

# on CPU this will be slow — roughly 30-60s per page
# if you have a GPU it will be much faster
processor = TrOCRProcessor.from_pretrained(MODEL_NAME)
model     = VisionEncoderDecoderModel.from_pretrained(
    MODEL_NAME
).to(device)
model.eval()
print("Model loaded.")

# ------------------------------------------------------------
# HELPERS
# ------------------------------------------------------------

def strip_html(text: str) -> str:
    text = re.sub(r'<[^>]+>', ' ', text)
    text = re.sub(r'\s+', ' ', text)
    return text.strip()


def pdf_to_images(pdf_path, dpi=150):
    print(f"Converting PDF to images at {dpi} DPI...")
    pages = convert_from_path(pdf_path, dpi=dpi)
    print(f"Total pages: {len(pages)}")
    return pages


def extract_text_trocr(image: Image.Image) -> str:
    """
    TrOCR processes the full page as a single image.
    It has no layout awareness — no region detection,
    no table structure understanding.
    This is its fundamental limitation on complex documents.
    """
    # resize to avoid memory issues
    max_width = 1000
    if image.width > max_width:
        ratio = max_width / image.width
        image = image.resize(
            (max_width, int(image.height * ratio)),
            Image.LANCZOS
        )

    pixel_values = processor(
        image, return_tensors="pt"
    ).pixel_values.to(device)

    with torch.no_grad():
        generated_ids = model.generate(pixel_values)

    text = processor.batch_decode(
        generated_ids, skip_special_tokens=True
    )[0]
    return text.strip()


def compute_metrics(predicted: str, reference: str) -> dict:
    ref_clean  = strip_html(reference)
    pred_clean = predicted.strip() if predicted.strip() else " "

    if not ref_clean.strip():
        return {
            "cer":           None,
            "wer":           None,
            "char_accuracy": None,
            "teds":          "N/A — no table structure detection",
            "tables_found":  0
        }

    c = cer(ref_clean, pred_clean)
    w = wer(ref_clean, pred_clean)

    ref_chars  = list(ref_clean)
    pred_chars = list(pred_clean)
    matches    = sum(
        1 for a, b in zip(ref_chars, pred_chars) if a == b
    )
    char_acc = matches / max(len(ref_chars), 1)

    return {
        "cer":           round(c * 100, 2),
        "wer":           round(w * 100, 2),
        "char_accuracy": round(char_acc * 100, 2),
        "teds":          "N/A — no table structure detection",
        "tables_found":  0
    }


# ------------------------------------------------------------
# EVALUATION
# ------------------------------------------------------------

def run_evaluation(pdf_path, gt_path, output_csv,
                   max_pages=None):

    # --- load ground truth ---
    with open(gt_path, "r", encoding="utf-8") as f:
        ground_truth = f.read().strip()
    print(f"Ground truth loaded: {len(ground_truth)} chars\n")

    # --- convert PDF ---
    pages = pdf_to_images(pdf_path, dpi=DPI)
    if max_pages:
        pages = pages[:max_pages]

    total_pages = len(pages)
    print(f"Running TrOCR on {total_pages} pages...")
    print("Warning: on CPU this takes ~30-60s per page.\n")

    page_texts = []
    page_times = []
    page_rows  = []

    for page_idx, page_img in enumerate(
        tqdm(pages, desc="TrOCR")
    ):
        start     = time.time()
        page_text = extract_text_trocr(page_img)
        elapsed   = round(time.time() - start, 2)

        page_texts.append(page_text)
        page_times.append(elapsed)

        page_rows.append({
            "page":     page_idx + 1,
            "chars":    len(page_text),
            "time_sec": elapsed,
            "preview":  page_text[:80].replace("\n", " ")
        })

        print(f"  Page {page_idx+1}/{total_pages} | "
              f"{elapsed}s | "
              f"preview: {page_text[:60].strip()}")

    # --- join all pages ---
    full_predicted = "\n".join(page_texts)
    metrics        = compute_metrics(full_predicted, ground_truth)
    avg_time       = round(
        sum(page_times) / max(len(page_times), 1), 2
    )
    total_time     = round(sum(page_times), 2)

    # --- print summary ---
    print("\n" + "="*60)
    print("TrOCR EVALUATION RESULTS")
    print("="*60)
    print(f"Model               : {MODEL_NAME}")
    print(f"Device              : {device}")
    print(f"Pages evaluated     : {total_pages}")
    print(f"Total time          : {total_time}s")
    print(f"Avg time per page   : {avg_time}s")
    print(f"CER                 : {metrics['cer']}%")
    print(f"WER                 : {metrics['wer']}%")
    print(f"Char Accuracy       : {metrics['char_accuracy']}%")
    print(f"TEDS                : {metrics['teds']}")
    print(f"Tables detected     : {metrics['tables_found']}")
    print("="*60)

    # --- per page breakdown ---
    df_pages = pd.DataFrame(page_rows)
    print("\nPer-page breakdown:")
    print(df_pages[[
        "page", "chars", "time_sec", "preview"
    ]].to_string(index=False))

    # --- output preview ---
    print("\nTrOCR OUTPUT (first 500 chars):")
    print("-"*40)
    print(full_predicted[:500])
    print("\nGROUND TRUTH (first 500 chars):")
    print("-"*40)
    print(strip_html(ground_truth)[:500])

    # --- numbers for report ---
    print("\n" + "="*60)
    print("NUMBERS FOR YOUR REPORT BENCHMARK TABLE")
    print("="*60)
    print(f"Model               : TrOCR (trocr-base-printed)")
    print(f"CER (%)             : {metrics['cer']}")
    print(f"WER (%)             : {metrics['wer']}")
    print(f"Char Accuracy (%)   : {metrics['char_accuracy']}")
    print(f"TEDS                : {metrics['teds']}")
    print(f"Avg Speed (s/page)  : {avg_time}")
    print("="*60)

    # --- save CSV ---
    os.makedirs(os.path.dirname(output_csv), exist_ok=True)
    results_row = {
        "model":               "TrOCR (trocr-base-printed)",
        "device":              str(device),
        "pages_evaluated":     total_pages,
        "CER (%)":             metrics["cer"],
        "WER (%)":             metrics["wer"],
        "Char Accuracy (%)":   metrics["char_accuracy"],
        "TEDS":                metrics["teds"],
        "Tables Found":        metrics["tables_found"],
        "Avg Speed (s/page)":  avg_time,
        "Total Time (s)":      total_time,
    }
    pd.DataFrame([results_row]).to_csv(output_csv, index=False)
    print(f"\nResults saved to: {output_csv}")

    return metrics, avg_time


if __name__ == "__main__":
    run_evaluation(
        PDF_PATH,
        GROUND_TRUTH_PATH,
        OUTPUT_CSV,
        max_pages=MAX_PAGES
    )