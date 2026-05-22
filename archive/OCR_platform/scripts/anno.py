import xml.etree.ElementTree as ET
from PIL import Image, ImageDraw, ImageFont
import os

# -------- paths --------
IMAGE_PATH = "data/input/cTDaR_t10025.jpg"
XML_PATH   = "data/input/cTDaR_t10025.xml"
OUT_PATH   = "data/output/cTDaR_t10025_annotated.png"

# -------- load image --------
image = Image.open(IMAGE_PATH).convert("RGB")
draw = ImageDraw.Draw(image)

# Try loading a font (fallback if not found)
try:
    font = ImageFont.truetype("DejaVuSans.ttf", 14)
except:
    font = ImageFont.load_default()

# -------- parse XML --------
tree = ET.parse(XML_PATH)
root = tree.getroot()

# Color map per category
COLORS = {
    "table": "red",
    "cell": "blue",
    "row": "green",
    "column": "orange",
    "column_header": "purple",
    "row_header": "brown",
}

# -------- iterate annotations --------
for obj in root.iter("object"):
    label = obj.find("name").text

    bbox = obj.find("bndbox")
    xmin = int(float(bbox.find("xmin").text))
    ymin = int(float(bbox.find("ymin").text))
    xmax = int(float(bbox.find("xmax").text))
    ymax = int(float(bbox.find("ymax").text))

    color = COLORS.get(label, "yellow")

    # Draw box
    draw.rectangle([xmin, ymin, xmax, ymax], outline=color, width=2)

    # Draw label
    text_pos = (xmin + 3, ymin + 3)
    draw.text(text_pos, label, fill=color, font=font)

# -------- save result --------
os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
image.save(OUT_PATH)

print(f"✅ Annotated image saved to: {OUT_PATH}")
