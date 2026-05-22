import os
import json
from datasets import load_dataset
from tqdm import tqdm

# =========================
# CONFIG
# =========================
DATASET_NAME = "docling-project/PubTabNet_OTSL"
SPLIT = "train"
NUM_SAMPLES = 1000   # number of samples to download
OUTPUT_DIR = "data/PubTabNet"

IMAGES_DIR = os.path.join(OUTPUT_DIR, "images")
LABEL_FILE = os.path.join(OUTPUT_DIR, "labels.jsonl")

os.makedirs(IMAGES_DIR, exist_ok=True)

# =========================
# Helpers
# =========================
def tokens_to_text(tokens):
    return "".join(tokens)

def annotation_to_donut(annotation):
    """
    Converts PubTabNet_OTSL annotation to Donut table sequence
    """
    output = ["<s_table>"]

    for row in annotation:
        output.append("<row>")
        for cell in row:
            cell_text = tokens_to_text(cell["tokens"])
            output.append(f"<cell>{cell_text}</cell>")
        output.append("</row>")

    output.append("</s_table>")
    return "\n".join(output)

# =========================
# Load dataset in STREAMING mode (faster!)
# =========================
dataset = load_dataset(DATASET_NAME, split=SPLIT, streaming=True)

samples = []
for i, sample in enumerate(dataset):
    samples.append(sample)
    if i + 1 >= NUM_SAMPLES:
        break

print(f"Loaded {len(samples)} samples (streaming)")

# =========================
# Process samples
# =========================
with open(LABEL_FILE, "w", encoding="utf-8") as f:
    for idx, sample in enumerate(tqdm(samples)):
        # Save image
        image = sample["image"]
        image_name = f"{idx:06d}.png"
        image_path = os.path.join(IMAGES_DIR, image_name)
        image.save(image_path)

        # Convert annotation
        donut_text = annotation_to_donut(sample["cells"])

        # Save label
        record = {
            "image": f"images/{image_name}",
            "text": donut_text
        }

        f.write(json.dumps(record, ensure_ascii=False) + "\n")

print("DONE")
print(f"Images saved to: {IMAGES_DIR}")
print(f"Labels saved to: {LABEL_FILE}")
