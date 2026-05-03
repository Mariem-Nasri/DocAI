from pdf2image import convert_from_path
from PIL import Image

# Convert PDF to images
images = convert_from_path("data/input/2019-exposure-amount-derivative-contracts-3064-ae80-staff-003-03.pdf", dpi=300)

# Save back as scanned-style PDF
images[0].save(
    "data/output/scanned2019.pdf",
    save_all=True,
    append_images=images[1:]
)