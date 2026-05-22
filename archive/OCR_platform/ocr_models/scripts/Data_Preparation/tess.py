import os
import pytesseract

# =========================
# Configuration
# =========================
# Set the path to the installed Tesseract executable
TESSERACT_PATH = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

# =========================
# Check Tesseract installation
# =========================
if not os.path.isfile(TESSERACT_PATH):
    raise FileNotFoundError(f"Tesseract executable not found at {TESSERACT_PATH}. Please check the installation path.")

# Set pytesseract to use this executable
pytesseract.pytesseract.tesseract_cmd = TESSERACT_PATH

# Test Tesseract version
try:
    version = pytesseract.get_tesseract_version()
    print(f"Tesseract is installed and working! Version: {version}")
except Exception as e:
    print("Error: Tesseract is not working correctly.")
    print(e)
