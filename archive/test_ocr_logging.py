#!/usr/bin/env python3
"""
Test script to demonstrate detailed OCR logging
Run this to see the enhanced logging output in action.
"""

import sys
import os
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent / "backend"))

from pipeline_runner import _ocr_scanned_glm, _ocr_scanned_tesseract

def test_logging():
    """Test the detailed logging with a sample PDF."""

    # Look for a test PDF in uploads directory
    uploads_dir = Path(__file__).parent / "backend" / "uploads"
    test_pdfs = list(uploads_dir.glob("**/*.pdf"))

    if not test_pdfs:
        print("❌ No test PDFs found in uploads directory")
        print("   Please upload a PDF first, then run this script")
        return

    test_pdf = test_pdfs[0]
    print(f"📄 Using test PDF: {test_pdf.name}")
    print(f"   Full path: {test_pdf}")
    print()

    # Test GLM-OCR logging
    print("="*80)
    print("🧪 TESTING GLM-OCR LOGGING")
    print("="*80)

    result_glm = {}
    _ocr_scanned_glm(str(test_pdf), [0, 1], 2, result_glm)  # Test first 2 pages

    print()
    print("="*80)
    print("🧪 TESTING TESSERACT LOGGING")
    print("="*80)

    # Test Tesseract logging
    result_tess = {}
    _ocr_scanned_tesseract(str(test_pdf), [0, 1], result_tess)  # Test first 2 pages

    print()
    print("="*80)
    print("📊 SAMPLE OUTPUT COMPARISON")
    print("="*80)

    print("GLM-OCR Result (Page 1):")
    print(f"'{result_glm.get(0, 'No result')[:200]}...'")
    print()

    print("Tesseract Result (Page 1):")
    print(f"'{result_tess.get(0, 'No result')[:200]}...'")

if __name__ == "__main__":
    test_logging()