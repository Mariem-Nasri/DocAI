"""
Main Table Extraction Pipeline
Extracts tables from document images and converts to structured data
"""

import sys
import argparse
import yaml
from pathlib import Path
import pandas as pd
import json

# Add src to path
sys.path.append(str(Path(__file__).parent.parent))

from src.models.table_detector import TableDetector
from src.models.table_structure import TableStructureRecognizer
#from src.models.ocr_paddleocr import PaddleOCREngine
from src.models.ocr_doctr import DocTROCREngine
from src.utils.image_utils import load_image
from src.utils.bbox_utils import create_cell_grid, merge_spanning_cells
from src.visualization.visualize import (
    plot_detections, 
    plot_table_structure,
    visualize_cells_with_text
)


class TableExtractionPipeline:
    """Complete pipeline for table extraction"""
    
    def __init__(self, config_path='configs/config.yaml'):
        """
        Initialize pipeline with config
        
        Args:
            config_path: Path to config file
        """
        # Load config
        with open(config_path, 'r') as f:
            self.config = yaml.safe_load(f)
        
        print("\n" + "="*60)
        print("INITIALIZING TABLE EXTRACTION PIPELINE")
        print("="*60 + "\n")
        
        # Initialize models
        self.detector = TableDetector(
            model_name=self.config['table_detection']['model_name'],
            threshold=self.config['table_detection']['threshold']
        )
        
        self.structure_recognizer = TableStructureRecognizer(
            model_name=self.config['table_structure']['model_name'],
            threshold=self.config['table_structure']['detection_threshold'],
            nms_iou_threshold=self.config['table_structure']['nms_iou_threshold']
        )
        
        # Initialize OCR engine
        ocr_engine = self.config['ocr']['engine']
        if ocr_engine == 'paddleocr':
            self.ocr = PaddleOCREngine(
                **self.config['ocr']['paddleocr']
            )
        elif ocr_engine == 'doctr':
            self.ocr = DocTROCREngine(
                **self.config['ocr']['doctr']
            )
        else:
            raise ValueError(f"Unknown OCR engine: {ocr_engine}")
        
        print("\n" + "="*60)
        print("✓ PIPELINE READY")
        print("="*60 + "\n")
    
    def extract_table(self, image_path, visualize=True):
        """
        Extract table from image
        
        Args:
            image_path: Path to image file
            visualize: Whether to show visualizations
            
        Returns:
            tuple: (DataFrame, cells)
        """
        print(f"\nProcessing: {image_path}\n")
        
        # Load image
        image = load_image(image_path)
        print(f"✓ Image loaded: {image.size}")
        
        # Step 1: Detect tables (optional - you can skip if whole image is table)
        detection_results = self.detector.detect(image)
        tables = self.detector.get_table_boxes(detection_results)
        print(f"✓ Detected {len(tables)} table(s)")
        
        # Step 2: Recognize table structure
        print("\nStep 1: Recognizing table structure...")
        structure_results = self.structure_recognizer.recognize(image)
        
        if visualize:
            plot_table_structure(
                image,
                structure_results['scores'],
                structure_results['labels'],
                structure_results['boxes'],
                self.structure_recognizer.id2label,
                threshold=0.8
            )
        
        # Step 3: Extract structure
        print("Step 2: Extracting rows and columns...")
        rows, columns, spanning_cells = self.structure_recognizer.extract_structure(
            structure_results
        )
        print(f"   Found {len(rows)} rows and {len(columns)} columns")
        
        if len(rows) == 0 or len(columns) == 0:
            print("   ERROR: No rows or columns detected!")
            return None, None
        
        # Step 4: Create cell grid
        print("Step 3: Creating cell grid...")
        cells = create_cell_grid(rows, columns)
        print(f"   Created {len(cells)} cells")
        
        # Step 5: Run OCR on cells
        print("Step 4: Running OCR on cells...")
        cells = self._ocr_all_cells(image, cells)
        
        non_empty = sum(1 for c in cells if c['text'])
        print(f"   Extracted text from {non_empty}/{len(cells)} cells")
        
        # Step 6: Handle spanning cells
        if spanning_cells:
            print(f"Step 5: Processing {len(spanning_cells)} spanning cells...")
            cells = merge_spanning_cells(
                cells, 
                spanning_cells,
                iou_threshold=self.config['processing']['spanning_cell_iou_threshold']
            )
        
        # Step 7: Convert to DataFrame
        print("Step 6: Converting to DataFrame...")
        df = self._cells_to_dataframe(cells, len(rows), len(columns))
        
        # Visualize
        if visualize:
            visualize_cells_with_text(image, cells, len(rows), len(columns))
        
        print("\n" + "="*60)
        print("✓ EXTRACTION COMPLETE")
        print("="*60 + "\n")
        
        return df, cells
    
    def _ocr_all_cells(self, image, cells):
        """Run OCR on all cells"""
        for cell in cells:
            cell['text'] = self.ocr.extract_text(
                image, 
                cell['bbox'],
                padding=self.config['processing']['cell_padding']
            )
        return cells
    
    def _cells_to_dataframe(self, cells, num_rows, num_cols):
        """Convert cells to DataFrame"""
        grid = [['' for _ in range(num_cols)] for _ in range(num_rows)]
        
        for cell in cells:
            if not cell.get('is_spanned', False):
                grid[cell['row']][cell['col']] = cell['text']
        
        return pd.DataFrame(grid)
    
    def save_results(self, df, cells, output_dir, base_name):
        """
        Save extraction results
        
        Args:
            df: DataFrame
            cells: List of cells
            output_dir: Output directory
            base_name: Base filename
        """
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        
        # Save CSV
        if self.config['output']['save_csv']:
            csv_path = output_dir / f"{base_name}.csv"
            df.to_csv(csv_path, index=False)
            print(f"✓ Saved CSV to {csv_path}")
        
        # Save JSON
        if self.config['output']['save_json']:
            json_path = output_dir / f"{base_name}.json"
            json_data = []
            for cell in cells:
                json_data.append({
                    'row': int(cell['row']),
                    'col': int(cell['col']),
                    'text': cell['text'],
                    'bbox': [float(x) for x in cell['bbox']]
                })
            
            with open(json_path, 'w', encoding='utf-8') as f:
                json.dump(json_data, f, indent=2, ensure_ascii=False)
            print(f"✓ Saved JSON to {json_path}")


def main():
    """Main function"""
    parser = argparse.ArgumentParser(description='Extract tables from images')
    parser.add_argument('image_path', type=str, help='Path to input image')
    parser.add_argument('--config', type=str, default='configs/config.yaml',
                       help='Path to config file')
    parser.add_argument('--no-viz', action='store_true',
                       help='Disable visualization')
    parser.add_argument('--output-dir', type=str, default='data/output',
                       help='Output directory')
    
    args = parser.parse_args()
    
    # Initialize pipeline
    pipeline = TableExtractionPipeline(args.config)
    
    # Extract table
    df, cells = pipeline.extract_table(
        args.image_path,
        visualize=not args.no_viz
    )
    
    if df is not None:
        # Print results
        print("\n" + "="*60)
        print("EXTRACTED TABLE:")
        print("="*60)
        print(df)
        print()
        
        # Save results
        base_name = Path(args.image_path).stem
        pipeline.save_results(df, cells, args.output_dir, base_name)


if __name__ == "__main__":
    main()