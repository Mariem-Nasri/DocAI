import os
import json
from shutil import copyfile

# =========================
# Config
# =========================
PUBLAYNET_LABELS = "data/processed/PubLayNet/labels.jsonl"
PUBTABNET_LABELS = "data/processed/PubTabNet/labels.jsonl"

OUTPUT_DIR = "data/combined"
IMAGES_DIR = os.path.join(OUTPUT_DIR, "images")
MERGED_LABELS = os.path.join(OUTPUT_DIR, "train_labels.jsonl")

os.makedirs(IMAGES_DIR, exist_ok=True)

# =========================
# Helper to copy images and fix paths
# =========================
def copy_image_and_update_path(record, output_images_dir, original_dataset_dir):
    """
    Copies the image to the combined folder and updates the path in record.
    original_dataset_dir: folder where the original dataset images are stored
    """
    src_image = os.path.join(original_dataset_dir, record["image"])
    if not os.path.exists(src_image):
        raise FileNotFoundError(f"Image not found: {src_image}")
    
    image_name = os.path.basename(src_image)
    dst_image = os.path.join(output_images_dir, image_name)
    
    # Copy image to combined folder
    copyfile(src_image, dst_image)
    
    # Update path in the record
    record["image"] = f"images/{image_name}"
    return record

# =========================
# Merge datasets
# =========================
datasets = [
    ("data/processed/PubLayNet", PUBLAYNET_LABELS),
    ("data/processed/PubTabNet", PUBTABNET_LABELS)
]

with open(MERGED_LABELS, "w", encoding="utf-8") as out_f:
    for dataset_dir, labels_file in datasets:
        with open(labels_file, "r", encoding="utf-8") as f:
            for line in f:
                record = json.loads(line)
                record = copy_image_and_update_path(record, IMAGES_DIR, dataset_dir)
                out_f.write(json.dumps(record, ensure_ascii=False) + "\n")

print("Datasets merged successfully!")
print(f"Merged labels: {MERGED_LABELS}")
print(f"All images copied to: {IMAGES_DIR}")
