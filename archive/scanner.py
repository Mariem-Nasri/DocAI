import os
import glob
from pdf2image import convert_from_path
from PIL import Image

# Define input and output folders
input_folder = "/home/mariem/deepdoctection_project/data/input/"
output_folder = "data/output/"

# Ensure output folder exists
os.makedirs(output_folder, exist_ok=True)

# Get all PDF files in the input folder
pdf_files = glob.glob(os.path.join(input_folder, "*.pdf"))

# Process each PDF
for pdf_path in pdf_files:
    # Convert PDF to images
    images = convert_from_path(pdf_path, dpi=300)
    
    # Create output filename
    base_name = os.path.basename(pdf_path)
    output_filename = f"scanned_{base_name}"
    output_path = os.path.join(output_folder, output_filename)
    
    # Save back as scanned-style PDF
    if images:
        images[0].save(
            output_path,
            save_all=True,
            append_images=images[1:]
        )
        print(f"Processed: {pdf_path} -> {output_path}")
    else:
        print(f"No images found in: {pdf_path}")