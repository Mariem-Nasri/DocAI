# ============================================================
# DocTR + TATR + YOLOv11 EVALUATION SCRIPT
# Run locally on VS Code
# ============================================================

# ------------------------------------------------------------
# INSTALLATIONS — run in terminal first
# pip install python-doctr[torch] pdf2image pillow jiwer
# pip install pandas tqdm ultralytics transformers torch
# sudo apt install poppler-utils
# ------------------------------------------------------------

import os
import re
import time
import pandas as pd
import numpy as np
from PIL import Image
from tqdm import tqdm
from jiwer import cer, wer
from pdf2image import convert_from_path

Image.MAX_IMAGE_PIXELS = None

# doctr
from doctr.models import ocr_predictor
from doctr.io import DocumentFile

# TATR — Table Transformer
from transformers import (
    AutoImageProcessor,
    TableTransformerForObjectDetection
)
import torch

# YOLOv11 for layout detection
from ultralytics import YOLO

# ------------------------------------------------------------
# CONFIGURATION
# ------------------------------------------------------------
PDF_PATH          = "/home/mariem/deepdoctection_project/Doctr/pdf/scanned_Test2.pdf"
GROUND_TRUTH_PATH = "/home/mariem/deepdoctection_project/Doctr/gt/scanned_Test2.txt"
OUTPUT_CSV        = "/home/mariem/deepdoctection_project/Doctr/results.csv"
DPI               = 150
MAX_PAGES         = None

# YOLO model — use your trained weights if you have them
# otherwise use a pretrained layout detection model
YOLO_MODEL_PATH   = "yolov8n.pt"
# TATR model
TATR_MODEL_NAME   = "microsoft/table-transformer-structure-recognition"

# confidence threshold for YOLO detections
CONF_THRESHOLD    = 0.3

# ------------------------------------------------------------
# LOAD MODELS
# ------------------------------------------------------------
print("Loading models...")
device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
print(f"Using device: {device}")

# DocTR
ocr_model = ocr_predictor(
    det_arch='db_resnet50',
    reco_arch='crnn_vgg16_bn',
    pretrained=True
)

# TATR
tatr_processor = AutoImageProcessor.from_pretrained(TATR_MODEL_NAME)
tatr_model     = TableTransformerForObjectDetection.from_pretrained(
    TATR_MODEL_NAME
).to(device)
tatr_model.eval()

# YOLO
yolo_model = YOLO(YOLO_MODEL_PATH)

print("All models loaded.")

# ------------------------------------------------------------
# HELPERS
# ------------------------------------------------------------

def strip_html(text: str) -> str:
    text = re.sub(r'<[^>]+>', ' ', text)
    text = re.sub(r'\s+', ' ', text)
    return text.strip()


def pdf_to_images(pdf_path, dpi=150):
    return convert_from_path(pdf_path, dpi=dpi)


def detect_layout_yolo(image: Image.Image) -> list:
    """Use YOLO to detect layout regions (text, table, figure)."""
    results = yolo_model.predict(
        image, conf=CONF_THRESHOLD, verbose=False
    )[0]
    regions = []
    for box, cls, conf in zip(
        results.boxes.xyxy,
        results.boxes.cls,
        results.boxes.conf
    ):
        x1, y1, x2, y2 = map(int, box.tolist())
        label = results.names[int(cls)]
        regions.append({
            "bbox":       [x1, y1, x2, y2],
            "label":      label,
            "confidence": float(conf)
        })
    return regions


def extract_table_structure_tatr(
    image: Image.Image,
    bbox: list
) -> dict:
    """
    Use TATR to detect rows and columns inside a table region.
    Returns a dict with detected rows and columns.
    """
    x1, y1, x2, y2 = bbox
    table_crop = image.crop((x1, y1, x2, y2))

    inputs = tatr_processor(
        images=table_crop, return_tensors="pt"
    ).to(device)

    with torch.no_grad():
        outputs = tatr_model(**inputs)

    target_sizes = torch.tensor([table_crop.size[::-1]])
    results = tatr_processor.post_process_object_detection(
        outputs,
        threshold=0.5,
        target_sizes=target_sizes
    )[0]

    rows    = []
    columns = []

    for score, label, box in zip(
        results["scores"],
        results["labels"],
        results["boxes"]
    ):
        label_name = tatr_model.config.id2label[label.item()]
        box_coords = [round(x, 2) for x in box.tolist()]

        if "row" in label_name.lower():
            rows.append(box_coords)
        elif "column" in label_name.lower():
            columns.append(box_coords)

    return {
        "rows":    rows,
        "columns": columns,
        "n_rows":  len(rows),
        "n_cols":  len(columns)
    }


def extract_text_from_region(
    image: Image.Image,
    bbox: list
) -> str:
    """Run DocTR on a cropped region."""
    x1, y1, x2, y2 = bbox
    crop = image.crop((x1, y1, x2, y2))

    # convert PIL to numpy for DocTR
    crop_np = np.array(crop)

    from doctr.io import Document
    from doctr.models.predictor import OCRPredictor

    result = ocr_model([crop_np])

    lines = []
    for page in result.pages:
        for block in page.blocks:
            for line in block.lines:
                lines.append(
                    " ".join([w.value for w in line.words])
                )
    return "\n".join(lines)


def process_page_full_pipeline(
    image: Image.Image
) -> tuple:
    """
    Full DocTR + TATR + YOLO pipeline on one page.
    Returns (page_text, tables_detected, table_structures)
    """
    regions          = detect_layout_yolo(image)
    page_texts       = []
    tables_detected  = 0
    table_structures = []

    if not regions:
        # fallback — run DocTR on full page
        full_np = np.array(image)
        result  = ocr_model([full_np])
        lines   = []
        for page in result.pages:
            for block in page.blocks:
                for line in block.lines:
                    lines.append(
                        " ".join([w.value for w in line.words])
                    )
        return "\n".join(lines), 0, []

    for region in regions:
        label = region["label"].lower()
        bbox  = region["bbox"]

        if "table" in label:
            tables_detected += 1
            # get table structure with TATR
            structure = extract_table_structure_tatr(image, bbox)
            table_structures.append(structure)
            # extract text from table cells
            text = extract_text_from_region(image, bbox)
            page_texts.append(f"[TABLE]\n{text}")

        else:
            # text/paragraph region — use DocTR directly
            text = extract_text_from_region(image, bbox)
            page_texts.append(text)

    return "\n".join(page_texts), tables_detected, table_structures


def compute_metrics(predicted: str, reference: str,
                    tables_found: int = 0) -> dict:
    ref_clean  = strip_html(reference)
    pred_clean = predicted.strip() if predicted.strip() else " "

    if not ref_clean.strip():
        return {
            "cer": None, "wer": None,
            "char_accuracy": None,
            "tables_found": tables_found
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
        "tables_found":  tables_found
    }


# ------------------------------------------------------------
# EVALUATION
# ------------------------------------------------------------

def run_evaluation(pdf_path, gt_path, output_csv,
                   max_pages=None):

    with open(gt_path, "r", encoding="utf-8") as f:
        ground_truth = f.read().strip()
    print(f"Ground truth loaded: {len(ground_truth)} chars")

    print(f"Converting PDF to images at {DPI} DPI...")
    pages = pdf_to_images(pdf_path, dpi=DPI)
    if max_pages:
        pages = pages[:max_pages]
    print(f"Processing {len(pages)} pages...\n")

    page_texts      = []
    page_times      = []
    total_tables    = 0
    all_structures  = []
    page_rows       = []

    for page_idx, page_img in enumerate(
        tqdm(pages, desc="DocTR+TATR+YOLO")
    ):
        start = time.time()

        page_text, tables_on_page, structures = \
            process_page_full_pipeline(page_img)

        elapsed = round(time.time() - start, 2)

        page_texts.append(page_text)
        page_times.append(elapsed)
        total_tables  += tables_on_page
        all_structures += structures

        page_rows.append({
            "page":           page_idx + 1,
            "chars":          len(page_text),
            "tables_found":   tables_on_page,
            "time_sec":       elapsed,
            "preview":        page_text[:80].replace("\n", " ")
        })

        print(f"  Page {page_idx+1} | "
              f"tables: {tables_on_page} | "
              f"{elapsed}s | "
              f"preview: {page_text[:50].strip()}")

    full_predicted = "\n".join(page_texts)
    metrics        = compute_metrics(
        full_predicted, ground_truth, total_tables
    )
    avg_time   = round(sum(page_times) / max(len(page_times), 1), 2)
    total_time = round(sum(page_times), 2)

    print("\n" + "="*60)
    print("DocTR + TATR + YOLOv11 EVALUATION RESULTS")
    print("="*60)
    print(f"Pages evaluated     : {len(pages)}")
    print(f"Total time          : {total_time}s")
    print(f"Avg time per page   : {avg_time}s")
    print(f"CER                 : {metrics['cer']}%")
    print(f"WER                 : {metrics['wer']}%")
    print(f"Char Accuracy       : {metrics['char_accuracy']}%")
    print(f"Total tables found  : {total_tables}")
    print("="*60)

    # table structure summary
    if all_structures:
        avg_rows = round(
            sum(s["n_rows"] for s in all_structures) /
            len(all_structures), 1
        )
        avg_cols = round(
            sum(s["n_cols"] for s in all_structures) /
            len(all_structures), 1
        )
        print(f"\nTable structure summary:")
        print(f"  Tables analysed : {len(all_structures)}")
        print(f"  Avg rows/table  : {avg_rows}")
        print(f"  Avg cols/table  : {avg_cols}")

    print("\nDocTR+TATR+YOLO OUTPUT (first 500 chars):")
    print("-"*40)
    print(full_predicted[:500])

    print("\n" + "="*60)
    print("NUMBERS FOR YOUR REPORT BENCHMARK TABLE")
    print("="*60)
    print(f"Model               : DocTR + TATR + YOLOv11")
    print(f"CER (%)             : {metrics['cer']}")
    print(f"WER (%)             : {metrics['wer']}")
    print(f"Char Accuracy (%)   : {metrics['char_accuracy']}")
    print(f"Tables detected     : {total_tables}")
    print(f"Avg Speed (s/page)  : {avg_time}")
    print("="*60)

    results_row = {
        "model":               "DocTR + TATR + YOLOv11",
        "pages_evaluated":     len(pages),
        "CER (%)":             metrics["cer"],
        "WER (%)":             metrics["wer"],
        "Char Accuracy (%)":   metrics["char_accuracy"],
        "Tables Detected":     total_tables,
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