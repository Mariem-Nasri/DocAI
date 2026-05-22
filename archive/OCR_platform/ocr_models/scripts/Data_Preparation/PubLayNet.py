import os
import json
from PIL import Image
import pytesseract
from shutil import copyfile
from tqdm import tqdm

# =========================
# Config
# =========================
RAW_FOLDER = "data/raw"  # folder where publaynet1000 is located
ANNOTATION_FILE = os.path.join(RAW_FOLDER, "publaynet1000", "annotations_no_figures.json")
OUTPUT_DIR = os.path.join(RAW_FOLDER, "publaynet_test")
IMAGES_DIR = os.path.join(OUTPUT_DIR, "images")
LABEL_FILE = os.path.join(OUTPUT_DIR, "labels.jsonl")

os.makedirs(IMAGES_DIR, exist_ok=True)

# Path to your Tesseract executable
pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

# =========================
# Helpers
# =========================
def convert_table_to_donut(cells):
    """Convert table cells to Donut format"""
    output = ["<s_table>"]
    for row in cells:
        output.append("<row>")
        for cell in row:
            text = "".join(cell.get("tokens", [])).strip()
            output.append(f"<cell>{text}</cell>")
        output.append("</row>")
    output.append("</s_table>")
    return "\n".join(output)

def ocr_crop(image, bbox):
    """Perform OCR on a bounding box in the image"""
    x, y, w, h = bbox
    crop = image.crop((x, y, x + w, y + h))
    return pytesseract.image_to_string(crop).strip()

def sort_elements_by_position(elements):
    """Sort elements top-to-bottom, left-to-right"""
    return sorted(elements, key=lambda e: (e["bbox"][1], e["bbox"][0]))  # y then x

def normalize_path_for_json(path):
    """Convert Windows backslashes to forward slashes for JSON"""
    return path.replace("\\", "/")

# =========================
# Load annotations
# =========================
with open(ANNOTATION_FILE, "r", encoding="utf-8") as f:
    annotations = json.load(f)

# =========================
# Process all images
# =========================
with open(LABEL_FILE, "w", encoding="utf-8") as out_f:
    for ann in tqdm(annotations, desc="Processing images"):
        image_file = ann["image_file"]
        image_path = os.path.join(RAW_FOLDER, image_file)
        image_name = os.path.basename(image_path)
        image_dest = os.path.join(IMAGES_DIR, image_name)

        # Copy image
        if not os.path.exists(image_dest):
            copyfile(image_path, image_dest)

        image = Image.open(image_dest)
        page_elements = []

        # Process all elements in annotation
        for elem in ann.get("annotations", []):
            bbox = elem.get("bbox", [])
            category = elem.get("category_id", 0)

            if not bbox or any(v is None for v in bbox):
                continue  # skip invalid bbox

            if category == 1:  # Table
                cells = elem.get("cells", [])
                if cells:
                    table_seq = convert_table_to_donut(cells)
                    page_elements.append({"text": table_seq, "bbox": bbox})
            else:  # Text block
                text = ocr_crop(image, bbox)
                if text:
                    page_elements.append({"text": text, "bbox": bbox})

        # Sort elements
        page_elements = sort_elements_by_position(page_elements)

        # Combine into full-page Donut document
        full_text = "<s_document>\n"
        for el in page_elements:
            full_text += el["text"] + "\n"
        full_text += "</s_document>"

        # Write JSONL record
        record = {
            "image": normalize_path_for_json(os.path.relpath(image_dest, OUTPUT_DIR)),
            "text": full_text
        }
        out_f.write(json.dumps(record, ensure_ascii=False) + "\n")

print("DONE")
print(f"All images saved to: {IMAGES_DIR}")
print(f"Annotations saved to: {LABEL_FILE}")
