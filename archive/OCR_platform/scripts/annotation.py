import xml.etree.ElementTree as ET
from PIL import Image, ImageDraw
import os

# -------- paths --------
IMAGE_PATH = "data/input/cTDaR_t10025.jpg"
XML_PATH   = "data/input/cTDaR_t10025.xml"
OUT_PATH   = "data/output/cTDaR_t10025_annotated.png"

# -------- load image --------
image = Image.open(IMAGE_PATH).convert("RGB")
draw = ImageDraw.Draw(image)

# -------- helpers --------
def parse_points(points_str):
    """'x,y x,y x,y x,y' -> [(x,y), ...]"""
    points = []
    for p in points_str.split():
        x, y = p.split(",")
        points.append((int(float(x)), int(float(y))))
    return points

def draw_polygon(points, color, width=2):
    draw.line(points + [points[0]], fill=color, width=width)

# -------- parse XML --------
tree = ET.parse(XML_PATH)
root = tree.getroot()

# -------- draw tables --------
for table in root.iter("table"):
    coords = table.find("Coords")
    if coords is not None:
        pts = parse_points(coords.attrib["points"])
        draw_polygon(pts, "red", width=3)

    # -------- draw cells --------
    for cell in table.iter("cell"):
        cell_coords = cell.find("Coords")
        if cell_coords is not None:
            pts = parse_points(cell_coords.attrib["points"])
            draw_polygon(pts, "blue", width=2)

# -------- save --------
os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
image.save(OUT_PATH)

print(f"✅ Annotated image saved to: {OUT_PATH}")
