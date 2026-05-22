#!/usr/bin/env python3
"""
Use Tesseract OCR with optimized settings for table extraction
This should provide better OCR quality than DocTR
"""

import sys
import os
from pathlib import Path
import deepdoctection as dd


def analyze_with_tesseract_optimized(input_path, output_dir=None):
    """Analyze document using Tesseract with optimized OCR settings"""
    
    if not os.path.exists(input_path):
        print(f"❌ File not found: {input_path}")
        return
    
    # Create output directory
    if output_dir is None:
        test_id = len(list(Path("data/output").glob("test_*"))) + 1 if Path("data/output").exists() else 1
        output_dir = f"data/output/test_{test_id}"
    
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    file_name = Path(input_path).stem
    
    print("🔧 Initializing DeepDoctection with Tesseract OCR...")
    print("   Using optimized Tesseract settings for tables...")
    
    # IMPORTANT: Create Tesseract config first
    config_content = """# Tesseract Configuration for Table OCR
# Optimized settings for better text extraction

# OCR Engine Mode
# 3 = Default (legacy + LSTM)
# 1 = LSTM only (best for modern documents)
oem: 1

# Page Segmentation Mode  
# 6 = Assume uniform block of text (good for tables)
# 3 = Fully automatic (default)
psm: 6

# Languages
lang: eng

# Tesseract configuration string
# --oem 1: Use LSTM engine
# --psm 6: Assume single uniform block
config: "--oem 1 --psm 6"

# Generate text lines (recommended for tables)
LINES: true
"""
    
    # Save config to the expected location
    config_dir = Path.home() / ".cache/deepdoctection/configs/dd"
    config_dir.mkdir(parents=True, exist_ok=True)
    config_path = config_dir / "conf_tesseract.yaml"
    
    with open(config_path, 'w') as f:
        f.write(config_content)
    
    print(f"✅ Tesseract config created: {config_path}")
    
    try:
        # Initialize analyzer with Tesseract
        analyzer = dd.get_dd_analyzer(
            config_overwrite=[
                "USE_TABLE_REFINEMENT=True",
                "USE_OCR=True",
                "OCR.USE_TESSERACT=True",     # Use Tesseract
                "OCR.USE_DOCTR=False",         # Disable DocTR
            ]
        )
        
        print(f"📄 Analyzing: {input_path}")
        
        with open(input_path, "rb") as f:
            df = analyzer.analyze(path=input_path, bytes=f.read())
        
        df.reset_state()
        page = next(iter(df))
        
        print(f"\n✅ Analysis complete!")
        print(f"📦 Layouts: {len(page.layouts)}")
        print(f"📊 Tables: {len(page.tables)}")
        
        # Save results
        from PIL import Image
        
        # Annotated image
        annotated = page.viz(show_tables=True, show_layouts=True)
        annotated_path = f"{output_dir}/{file_name}_annotated.png"
        Image.fromarray(annotated).save(annotated_path)
        print(f"✅ Annotated image: {annotated_path}")
        
        # Text extraction
        text_path = f"{output_dir}/{file_name}_text.txt"
        with open(text_path, "w", encoding="utf-8") as f:
            f.write(page.text or "")
        print(f"✅ Text saved: {text_path}")
        
        # Table output
        if page.tables:
            print(f"\n📊 Processing {len(page.tables)} table(s)...")
            
            for idx, table in enumerate(page.tables):
                print(f"\nTable {idx + 1}:")
                print(f"  Rows: {table.number_of_rows if hasattr(table, 'number_of_rows') else 'N/A'}")
                print(f"  Columns: {table.number_of_columns if hasattr(table, 'number_of_columns') else 'N/A'}")
                print(f"  Cells: {len(table.cells) if hasattr(table, 'cells') else 0}")
                
                # Save HTML
                if hasattr(table, 'html') and table.html:
                    html_path = f"{output_dir}/{file_name}_table_{idx+1}.html"
                    with open(html_path, "w", encoding="utf-8") as f:
                        f.write(table.html)
                    print(f"  ✅ HTML: {html_path}")
                
                # Show first few cells
                if hasattr(table, 'cells') and table.cells:
                    print(f"\n  Sample cells (first 5):")
                    for cell_idx, cell in enumerate(table.cells[:5]):
                        print(f"    Cell {cell_idx}: R{cell.row_number}C{cell.column_number}")
                        print(f"      Text: '{cell.text}'")
        
        print(f"\n🎉 DONE - Results in {output_dir}")
        
    except Exception as e:
        print(f"\n❌ Error: {e}")
        print("\nTroubleshooting:")
        print("1. Make sure Tesseract is installed:")
        print("   sudo apt install tesseract-ocr")
        print("2. Verify installation:")
        print("   tesseract --version")
        print("3. Check config file:")
        print(f"   cat {config_path}")
        raise


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python analyze_tesseract_optimized.py <input_file>")
        sys.exit(1)
    
    analyze_with_tesseract_optimized(sys.argv[1])