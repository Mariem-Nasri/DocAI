#!/usr/bin/env python3
"""
Enhanced DeepDoctection Document Analysis Script
Improved cell detection, preprocessing, and table reconstruction

Usage: python analyze_document_improved.py <input_file> [options]

Key Improvements:
- Image preprocessing for better detection
- Optimized model configuration
- Cell overlap detection and merging
- Enhanced visualization
- Multiple reconstruction strategies
"""

import sys
import os
from pathlib import Path
from datetime import datetime
import json
import argparse
import numpy as np

import deepdoctection as dd
from deepdoctection.analyzer import cfg

from PIL import Image, ImageDraw, ImageEnhance, ImageFont
import cv2
import warnings
warnings.filterwarnings("ignore", category=UserWarning)
warnings.filterwarnings("ignore", message=".*non-meta parameter.*")

# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def get_cell_score(cell, default=0.0):
    """
    Safely get cell score, handling None values
    
    Args:
        cell: Cell object
        default: Default value if score is None or missing
    
    Returns:
        float: Cell score or default value
    """
    score = getattr(cell, 'score', None)
    return score if score is not None else default


# =============================================================================
# IMAGE PREPROCESSING
# =============================================================================

def preprocess_image(image_path, output_dir, method='adaptive'):
    """
    Preprocess image for better table detection
    
    Args:
        image_path: Path to input image
        output_dir: Directory to save preprocessed images
        method: 'adaptive', 'otsu', 'contrast', or 'sharpen'
    
    Returns:
        Path to preprocessed image
    """
    print(f"🔧 Preprocessing image with method: {method}")
    
    # Read image
    img = cv2.imread(str(image_path))
    if img is None:
        print(f"⚠️  Could not read image, using original")
        return image_path
    
    # Convert to grayscale
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    
    if method == 'adaptive':
        # CLAHE (Contrast Limited Adaptive Histogram Equalization)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        enhanced = clahe.apply(gray)
        
        # Denoise
        processed = cv2.fastNlMeansDenoising(enhanced, h=10)
        
        # Adaptive threshold
        processed = cv2.adaptiveThreshold(
            processed, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, 
            cv2.THRESH_BINARY, 11, 2
        )
    
    elif method == 'otsu':
        # Simple Otsu binarization
        _, processed = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    
    elif method == 'contrast':
        # Increase contrast without binarization
        clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
        processed = clahe.apply(gray)
        
    elif method == 'sharpen':
        # Sharpen the image
        kernel = np.array([[-1,-1,-1],
                          [-1, 9,-1],
                          [-1,-1,-1]])
        processed = cv2.filter2D(gray, -1, kernel)
    
    else:
        processed = gray
    
    # Save preprocessed image
    base_name = Path(image_path).stem
    output_path = Path(output_dir) / f"{base_name}_preprocessed_{method}.png"
    cv2.imwrite(str(output_path), processed)
    
    print(f"✅ Preprocessed image saved: {output_path}")
    return str(output_path)


def upscale_if_needed(image_path, target_dpi=300):
    """
    Upscale image if resolution is too low
    
    Args:
        image_path: Path to image
        target_dpi: Target DPI (default 300)
    
    Returns:
        Upscaled image path or original if already high res
    """
    img = Image.open(image_path)
    
    # Get current DPI
    dpi = img.info.get('dpi', (72, 72))
    current_dpi = dpi[0] if isinstance(dpi, tuple) else dpi
    
    print(f"📐 Current DPI: {current_dpi}")
    
    if current_dpi < target_dpi:
        scale_factor = target_dpi / current_dpi
        new_size = (int(img.width * scale_factor), int(img.height * scale_factor))
        
        print(f"🔍 Upscaling from {img.size} to {new_size}")
        img = img.resize(new_size, Image.Resampling.LANCZOS)
        
        # Save upscaled image
        output_path = str(image_path).replace('.png', '_upscaled.png')
        img.save(output_path, dpi=(target_dpi, target_dpi))
        
        print(f"✅ Upscaled image saved: {output_path}")
        return output_path
    
    print(f"✅ Image resolution is sufficient")
    return image_path


# =============================================================================
# CELL POST-PROCESSING
# =============================================================================

def calculate_iou(bbox1, bbox2):
    """Calculate Intersection over Union between two bounding boxes"""
    x1 = max(bbox1[0], bbox2[0])
    y1 = max(bbox1[1], bbox2[1])
    x2 = min(bbox1[2], bbox2[2])
    y2 = min(bbox1[3], bbox2[3])
    
    if x2 < x1 or y2 < y1:
        return 0.0
    
    intersection = (x2 - x1) * (y2 - y1)
    area1 = (bbox1[2] - bbox1[0]) * (bbox1[3] - bbox1[1])
    area2 = (bbox2[2] - bbox2[0]) * (bbox2[3] - bbox2[1])
    union = area1 + area2 - intersection
    
    return intersection / union if union > 0 else 0.0


def analyze_cell_overlaps(cells, overlap_threshold=0.5):
    """
    Analyze and report overlapping cells
    
    Note: Cannot modify cells due to read-only properties.
    This function only analyzes and reports overlaps.
    
    Args:
        cells: List of cell objects
        overlap_threshold: IoU threshold for considering cells as duplicates (default 0.5)
    
    Returns:
        Number of overlaps found
    """
    if not cells:
        return 0
    
    print(f"🔍 Analyzing cell overlaps (threshold={overlap_threshold})")
    
    overlaps = []
    
    for i, cell1 in enumerate(cells):
        bbox1 = cell1.bbox
        
        for j, cell2 in enumerate(cells[i+1:], start=i+1):
            bbox2 = cell2.bbox
            overlap = calculate_iou(bbox1, bbox2)
            
            if overlap > overlap_threshold:
                overlaps.append({
                    'cell1_idx': i,
                    'cell2_idx': j,
                    'cell1_text': getattr(cell1, 'text', ''),
                    'cell2_text': getattr(cell2, 'text', ''),
                    'cell1_score': get_cell_score(cell1),
                    'cell2_score': get_cell_score(cell2),
                    'overlap_iou': overlap
                })
    
    if overlaps:
        print(f"⚠️  Found {len(overlaps)} overlapping cell pair(s):")
        for i, ovr in enumerate(overlaps[:5]):  # Show first 5
            better = "Cell 1" if ovr['cell1_score'] > ovr['cell2_score'] else "Cell 2"
            print(f"   {i+1}. Cells {ovr['cell1_idx']}/{ovr['cell2_idx']}: "
                  f"'{ovr['cell1_text'][:20]}' vs '{ovr['cell2_text'][:20]}' "
                  f"(IoU={ovr['overlap_iou']:.2f}, better={better})")
        if len(overlaps) > 5:
            print(f"   ... and {len(overlaps) - 5} more")
        print(f"ℹ️  Note: DeepDoctection's table refinement should handle these automatically")
    else:
        print(f"✅ No overlapping cells found")
    
    return len(overlaps)


def analyze_cell_fragments(cells, proximity_threshold=5):
    """
    Analyze and report cells that appear to be fragments
    
    Note: Cannot modify cells due to read-only properties.
    This function only analyzes and reports potential fragments.
    
    Args:
        cells: List of cell objects
        proximity_threshold: Maximum pixel distance to consider cells adjacent
    
    Returns:
        Number of fragment pairs found
    """
    if not cells:
        return 0
    
    print(f"🔍 Analyzing cell fragments (proximity={proximity_threshold}px)")
    
    # Group cells by row (approximate Y position)
    rows = {}
    for cell in cells:
        bbox = cell.bbox
        center_y = (bbox[1] + bbox[3]) / 2
        
        # Find or create row group
        row_key = None
        for y in rows.keys():
            if abs(center_y - y) < proximity_threshold * 2:  # Doubled for row grouping
                row_key = y
                break
        
        if row_key is None:
            row_key = center_y
            rows[row_key] = []
        
        rows[row_key].append(cell)
    
    # Detect adjacent cells within rows
    fragment_pairs = []
    for row_cells in rows.values():
        # Sort by X position
        row_cells.sort(key=lambda c: c.bbox[0])
        
        for i in range(len(row_cells) - 1):
            current = row_cells[i]
            next_cell = row_cells[i + 1]
            
            current_bbox = current.bbox
            next_bbox = next_cell.bbox
            
            # Check horizontal proximity
            gap = next_bbox[0] - current_bbox[2]
            
            if gap <= proximity_threshold:
                fragment_pairs.append({
                    'cell1': current,
                    'cell2': next_cell,
                    'gap': gap,
                    'text1': getattr(current, 'text', ''),
                    'text2': getattr(next_cell, 'text', '')
                })
    
    if fragment_pairs:
        print(f"⚠️  Found {len(fragment_pairs)} potential fragment pair(s):")
        for i, frag in enumerate(fragment_pairs[:5]):  # Show first 5
            print(f"   {i+1}. '{frag['text1'][:15]}' | '{frag['text2'][:15]}' (gap={frag['gap']:.1f}px)")
        if len(fragment_pairs) > 5:
            print(f"   ... and {len(fragment_pairs) - 5} more")
        print(f"ℹ️  Note: DeepDoctection's table refinement should handle fragment merging")
    else:
        print(f"✅ No fragments detected")
    
    return len(fragment_pairs)


# =============================================================================
# ENHANCED VISUALIZATION
# =============================================================================

def visualize_cells_detailed(page, output_path, show_scores=True, show_types=True):
    """
    Enhanced cell visualization with detailed information
    
    Args:
        page: Analyzed page object
        output_path: Where to save visualization
        show_scores: Whether to show confidence scores
        show_types: Whether to show cell types
    """
    if page.image is None:
        print("⚠️  No image available for visualization")
        return
    
    img = Image.fromarray(page.image).copy()
    draw = ImageDraw.Draw(img)
    
    # Try to use a font, fallback to default
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 12)
        font_small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 10)
    except:
        font = None
        font_small = None
    
    for t_idx, table in enumerate(page.tables):
        if not hasattr(table, 'cells') or not table.cells:
            print(f"⚠️  Table {t_idx+1}: no cells detected")
            continue
        
        print(f"🎨 Visualizing Table {t_idx+1}: {len(table.cells)} cells")
        
        for c_idx, cell in enumerate(table.cells):
            bbox = cell.bbox
            x1, y1, x2, y2 = int(bbox[0]), int(bbox[1]), int(bbox[2]), int(bbox[3])
            
            # Determine color based on cell type
            category = str(getattr(cell, 'category_name', '')).lower()
            if 'header' in category:
                color = "red"
                label_bg = "red"
            elif 'spanning' in category:
                color = "blue"
                label_bg = "blue"
            else:
                color = "lime"
                label_bg = "green"
            
            # Line thickness based on confidence
            score = get_cell_score(cell, 0.5)
            thickness = max(1, min(5, int(score * 6)))
            
            # Draw rectangle
            draw.rectangle([(x1, y1), (x2, y2)], outline=color, width=thickness)
            
            # Prepare label
            label_parts = [f"C{c_idx}"]
            
            if show_types:
                row_num = getattr(cell, 'row_number', '?')
                col_num = getattr(cell, 'column_number', '?')
                label_parts.append(f"R{row_num}C{col_num}")
            
            if show_scores:
                score = get_cell_score(cell, None)
                if score is not None:
                    label_parts.append(f"{score:.2f}")
                else:
                    label_parts.append("N/A")
            
            # Add span info if available
            row_span = getattr(cell, 'row_span', None)
            col_span = getattr(cell, 'column_span', None)
            if row_span and row_span > 1:
                label_parts.append(f"RS{row_span}")
            if col_span and col_span > 1:
                label_parts.append(f"CS{col_span}")
            
            label = "\n".join(label_parts)
            
            # Draw label background
            if font_small:
                bbox_label = draw.textbbox((x1 + 2, y1 + 2), label, font=font_small)
                draw.rectangle(bbox_label, fill=label_bg)
                draw.text((x1 + 2, y1 + 2), label, fill="white", font=font_small)
            else:
                draw.text((x1 + 2, y1 + 2), label, fill=color)
            
            # Draw cell text if available
            text = getattr(cell, 'text', '')
            if text and len(text) < 30:  # Only show short texts
                text_pos = (x1 + 5, y2 - 20)
                if font:
                    draw.text(text_pos, text[:20], fill="yellow", font=font)
    
    img.save(output_path)
    print(f"🎨 Detailed visualization saved: {output_path}")


def create_detection_report(page, output_path):
    """
    Create a detailed report about cell detection quality
    
    Args:
        page: Analyzed page
        output_path: Where to save the report
    """
    report_lines = []
    report_lines.append("=" * 80)
    report_lines.append("CELL DETECTION QUALITY REPORT")
    report_lines.append("=" * 80)
    report_lines.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
    
    for t_idx, table in enumerate(page.tables):
        report_lines.append(f"\n{'=' * 80}")
        report_lines.append(f"TABLE {t_idx + 1}")
        report_lines.append(f"{'=' * 80}\n")
        
        if hasattr(table, 'number_of_rows') and hasattr(table, 'number_of_columns'):
            report_lines.append(f"Expected Grid: {table.number_of_rows} rows × {table.number_of_columns} columns")
            expected_cells = table.number_of_rows * table.number_of_columns
        else:
            expected_cells = None
        
        if not hasattr(table, 'cells') or not table.cells:
            report_lines.append("❌ NO CELLS DETECTED\n")
            continue
        
        cells = table.cells
        report_lines.append(f"Detected Cells: {len(cells)}")
        
        if expected_cells:
            coverage = (len(cells) / expected_cells) * 100
            report_lines.append(f"Coverage: {coverage:.1f}%")
            if coverage < 90:
                report_lines.append("⚠️  WARNING: Low cell coverage detected")
        
        # Confidence statistics
        scores = [get_cell_score(c, None) for c in cells]
        scores = [s for s in scores if s is not None]  # Filter out None values
        
        if scores:
            report_lines.append(f"\nConfidence Scores:")
            report_lines.append(f"  Average: {np.mean(scores):.3f}")
            report_lines.append(f"  Minimum: {np.min(scores):.3f}")
            report_lines.append(f"  Maximum: {np.max(scores):.3f}")
        else:
            report_lines.append(f"\nConfidence Scores: Not available")
        
        # Low confidence cells
        low_conf = [c for c in cells if get_cell_score(c, 1.0) < 0.5]
        if low_conf:
            report_lines.append(f"\n⚠️  {len(low_conf)} cells with confidence < 0.5:")
            for cell in low_conf[:5]:  # Show first 5
                row = getattr(cell, 'row_number', '?')
                col = getattr(cell, 'column_number', '?')
                score = get_cell_score(cell)
                text = getattr(cell, 'text', '')[:30]
                report_lines.append(f"    Row {row}, Col {col}: {score:.3f} - '{text}'")
        
        # Cell types
        headers = sum(1 for c in cells if 'header' in str(c.category_name).lower())
        spanning = sum(1 for c in cells if 'spanning' in str(c.category_name).lower())
        
        report_lines.append(f"\nCell Types:")
        report_lines.append(f"  Headers: {headers}")
        report_lines.append(f"  Spanning: {spanning}")
        report_lines.append(f"  Regular: {len(cells) - headers - spanning}")
        
        # Check for potential issues
        report_lines.append(f"\nPotential Issues:")
        
        # Check for cells without row/col numbers
        no_position = [c for c in cells if not hasattr(c, 'row_number') or not hasattr(c, 'column_number')]
        if no_position:
            report_lines.append(f"  ⚠️  {len(no_position)} cells without row/column assignment")
        
        # Check for empty cells
        empty = [c for c in cells if not getattr(c, 'text', '').strip()]
        if empty:
            report_lines.append(f"  ℹ️  {len(empty)} empty cells")
        
        # Check for overlapping cells
        overlaps = 0
        for i, cell1 in enumerate(cells):
            for cell2 in cells[i+1:]:
                if calculate_iou(cell1.bbox, cell2.bbox) > 0.3:
                    overlaps += 1
        if overlaps:
            report_lines.append(f"  ⚠️  {overlaps} potential overlapping cell pairs detected")
        
        report_lines.append("")
    
    # Save report
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(report_lines))
    
    # Also print to console
    print('\n'.join(report_lines))
    print(f"\n📄 Detection report saved: {output_path}")


# =============================================================================
# MODEL PROFILE (from original script)
# =============================================================================

def get_model_profile(analyzer):
    """Extract model configuration profile"""
    profile = {
        "timestamp": datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        "configuration": {},
        "pipeline_components": [],
        "models_used": {}
    }
    
    try:
        profile["configuration"] = cfg.to_dict()
    except Exception:
        profile["configuration"] = str(cfg)
    
    if hasattr(analyzer, "pipe_component_list"):
        for idx, component in enumerate(analyzer.pipe_component_list):
            comp = {
                "index": idx + 1,
                "name": component.__class__.__name__,
                "type": str(type(component)),
            }
            if hasattr(component, "model"):
                model = component.model
                comp["model"] = {
                    "class": model.__class__.__name__,
                    "type": str(type(model)),
                    "name": getattr(model, "name", None),
                    "model_id": getattr(model, "model_id", None),
                    "categories": getattr(model, "categories", None),
                }
            profile["pipeline_components"].append(comp)
    
    profile["models_used"] = {
        "layout": {
            "enabled": getattr(cfg, "USE_LAYOUT", None),
            "weights": getattr(cfg.LAYOUT, "WEIGHTS", None) if hasattr(cfg, "LAYOUT") else None,
        },
        "table_segmentation": {
            "enabled": getattr(cfg, "USE_TABLE_SEGMENTATION", None),
            "weights": getattr(cfg.CELL, "WEIGHTS", None) if hasattr(cfg, "CELL") else None,
        },
        "ocr": {
            "enabled": getattr(cfg, "USE_OCR", None),
            "tesseract": getattr(cfg.OCR, "USE_TESSERACT", None) if hasattr(cfg, "OCR") else None,
            "doctr": getattr(cfg.OCR, "USE_DOCTR", None) if hasattr(cfg, "OCR") else None,
        },
        "device": getattr(cfg, "DEVICE", None),
        "library": getattr(cfg, "LIB", None),
    }
    
    return profile


def save_model_profile(profile, output_dir, file_name):
    """Save model profile to JSON and TXT"""
    json_path = f"{output_dir}/{file_name}_model_profile.json"
    txt_path = f"{output_dir}/{file_name}_model_profile.txt"
    
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(profile, f, indent=2, default=str)
    
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write("=" * 80 + "\n")
        f.write("DEEPDOCTECTION MODEL PROFILE\n")
        f.write("=" * 80 + "\n\n")
        f.write(f"Date: {profile['timestamp']}\n\n")
        
        f.write("-" * 80 + "\n")
        f.write("PIPELINE COMPONENTS\n")
        f.write("-" * 80 + "\n\n")
        
        for comp in profile["pipeline_components"]:
            f.write(f"{comp['index']}. {comp['name']}\n")
            if "model" in comp:
                f.write(f"   Model: {comp['model'].get('class', 'N/A')}\n")
                if comp['model'].get('name'):
                    f.write(f"   Name: {comp['model']['name']}\n")
            f.write("\n")
        
        f.write("-" * 80 + "\n")
        f.write("MODELS USED\n")
        f.write("-" * 80 + "\n\n")
        
        models = profile["models_used"]
        f.write(f"Layout Detection:\n")
        f.write(f"  Enabled: {models['layout']['enabled']}\n")
        f.write(f"  Weights: {models['layout']['weights']}\n\n")
        
        f.write(f"Table Segmentation:\n")
        f.write(f"  Enabled: {models['table_segmentation']['enabled']}\n")
        f.write(f"  Weights: {models['table_segmentation']['weights']}\n\n")
        
        f.write(f"OCR:\n")
        f.write(f"  Enabled: {models['ocr']['enabled']}\n")
        f.write(f"  Tesseract: {models['ocr']['tesseract']}\n")
        f.write(f"  DocTr: {models['ocr']['doctr']}\n\n")
        
        f.write(f"Device: {models['device']}\n")
        f.write(f"Library: {models['library']}\n")
    
    print(f"✅ Profile JSON: {json_path}")
    print(f"✅ Profile TXT: {txt_path}")


# =============================================================================
# TABLE RECONSTRUCTION (from original script with improvements)
# =============================================================================

def save_cells_info(table, output_file):
    """Save detailed cell information with bbox"""
    if not hasattr(table, 'cells') or not table.cells:
        return None
    
    cells_data = []
    for idx, cell in enumerate(table.cells):
        cell_info = {
            "cell_id": idx,
            "annotation_id": cell.annotation_id,
            "bbox": list(cell.bbox),
            "text": cell.text,
            "category_name": str(cell.category_name),
            "score": get_cell_score(cell, None),
        }
        
        # Extract all available attributes
        for attr in ['row_number', 'column_number', 'row_span', 'column_span']:
            try:
                cell_info[attr] = getattr(cell, attr)
            except:
                cell_info[attr] = None
        
        # Check cell types via sub_categories
        cell_info["sub_categories"] = [str(k) for k in cell.sub_categories.keys()]
        cell_info["is_column_header"] = any('COLUMN_HEADER' in str(k) for k in cell.sub_categories.keys())
        cell_info["is_row_header"] = any('ROW_HEADER' in str(k) for k in cell.sub_categories.keys())
        cell_info["is_spanning"] = "spanning" in str(cell.category_name).lower()
        
        cells_data.append(cell_info)
    
    # Save to JSON
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump(cells_data, f, indent=2, ensure_ascii=False)
    
    return cells_data


def rebuild_table_with_spans(table):
    """
    Rebuild table with proper handling of merged cells
    """
    if not hasattr(table, "cells") or not table.cells:
        return "No cells detected"
    
    if not hasattr(table, "number_of_rows") or not hasattr(table, "number_of_columns"):
        return "Table dimensions unknown"
    
    rows = table.number_of_rows
    cols = table.number_of_columns
    
    # Build logical grid with spans
    grid = [[None for _ in range(cols)] for _ in range(rows)]
    
    for cell in table.cells:
        try:
            r0 = cell.row_number - 1
            c0 = cell.column_number - 1
            
            rs = getattr(cell, "row_span", 1) or 1
            cs = getattr(cell, "column_span", 1) or 1
            
            text = getattr(cell, "text", "") or ""
            
            is_header = (
                "header" in str(getattr(cell, "category_name", "")).lower()
                or any("HEADER" in str(k) for k in getattr(cell, "sub_categories", {}).keys())
            )
            
            # Primary cell
            grid[r0][c0] = {
                "text": text,
                "row_span": rs,
                "col_span": cs,
                "is_header": is_header
            }
            
            # Mark covered cells
            for dr in range(rs):
                for dc in range(cs):
                    r = r0 + dr
                    c = c0 + dc
                    if r < rows and c < cols and not (dr == 0 and dc == 0):
                        grid[r][c] = "SPAN"
        
        except Exception as e:
            print(f"⚠️  Error processing cell span: {e}")
            continue
    
    # Calculate column widths
    col_widths = [5] * cols
    
    for r in range(rows):
        for c in range(cols):
            cell = grid[r][c]
            if isinstance(cell, dict):
                col_widths[c] = max(col_widths[c], len(cell["text"]))
    
    # Render ASCII with true merging
    def horizontal_border(left, mid, right, char):
        return left + mid.join(char * (w + 2) for w in col_widths) + right
    
    lines = []
    lines.append(horizontal_border("┌", "┬", "┐", "─"))
    
    for r in range(rows):
        line = "│"
        c = 0
        while c < cols:
            cell = grid[r][c]
            
            if cell == "SPAN":
                c += 1
                continue
            
            if cell is None:
                line += f" {'':<{col_widths[c]}} │"
                c += 1
                continue
            
            # Primary cell
            span_width = sum(col_widths[c + i] + 2 for i in range(cell["col_span"])) - 2
            text = cell["text"]
            
            if cell["is_header"]:
                content = f"{text:^{span_width}}"
            else:
                content = f"{text:<{span_width}}"
            
            line += f" {content} │"
            c += cell["col_span"]
        
        lines.append(line)
        
        # Horizontal separators
        if r < rows - 1:
            if r == 0:
                lines.append(horizontal_border("├", "┼", "┤", "═"))
            else:
                lines.append(horizontal_border("├", "┼", "┤", "─"))
    
    lines.append(horizontal_border("└", "┴", "┘", "─"))
    
    return "\n".join(lines)


def rebuild_table_with_bbox(table):
    """Rebuild table using spatial positions of cells"""
    if not hasattr(table, 'cells') or not table.cells:
        return "No cells detected"
    
    # Collect cells with positions
    cells_info = []
    for cell in table.cells:
        if not hasattr(cell, 'bbox'):
            continue
        
        bbox = cell.bbox
        x1, y1, x2, y2 = bbox[0], bbox[1], bbox[2], bbox[3]
        
        cell_data = {
            'bbox': (x1, y1, x2, y2),
            'center_x': (x1 + x2) / 2,
            'center_y': (y1 + y2) / 2,
            'text': getattr(cell, 'text', ""),
            'is_header': 'header' in str(getattr(cell, 'category_name', "")).lower(),
        }
        cells_info.append(cell_data)
    
    if not cells_info:
        return "No bbox available"
    
    # Sort by Y then X
    cells_info.sort(key=lambda c: (c['center_y'], c['center_x']))
    
    # Detect rows by grouping similar Y
    rows = []
    current_row = []
    y_tolerance = 10
    
    for cell in cells_info:
        if not current_row:
            current_row = [cell]
        else:
            avg_y = sum(c['center_y'] for c in current_row) / len(current_row)
            if abs(cell['center_y'] - avg_y) < y_tolerance:
                current_row.append(cell)
            else:
                current_row.sort(key=lambda c: c['center_x'])
                rows.append(current_row)
                current_row = [cell]
    
    if current_row:
        current_row.sort(key=lambda c: c['center_x'])
        rows.append(current_row)
    
    # Calculate column widths
    max_cols = max(len(row) for row in rows)
    col_widths = [0] * max_cols
    
    for row in rows:
        for idx, cell in enumerate(row):
            if idx < max_cols:
                col_widths[idx] = max(col_widths[idx], len(cell['text']))
    
    col_widths = [max(w, 5) for w in col_widths]
    
    # Generate ASCII table
    lines = []
    lines.append("┌" + "┬".join("─" * (w + 2) for w in col_widths) + "┐")
    
    for r_idx, row in enumerate(rows):
        cells = []
        for c_idx in range(max_cols):
            if c_idx < len(row):
                cell = row[c_idx]
                text = cell['text']
                width = col_widths[c_idx]
                
                if cell['is_header']:
                    cells.append(f" {text:^{width}} ")
                else:
                    cells.append(f" {text:<{width}} ")
            else:
                cells.append(f" {'':<{col_widths[c_idx]}} ")
        
        lines.append("│" + "│".join(cells) + "│")
        
        if r_idx < len(rows) - 1:
            if r_idx == 0:
                lines.append("├" + "┼".join("═" * (w + 2) for w in col_widths) + "┤")
            else:
                lines.append("├" + "┼".join("─" * (w + 2) for w in col_widths) + "┤")
    
    lines.append("└" + "┴".join("─" * (w + 2) for w in col_widths) + "┘")
    
    return "\n".join(lines)


# =============================================================================
# MAIN ANALYSIS WITH ENHANCEMENTS
# =============================================================================

def get_next_test_number(base_output_dir="data/output"):
    """Get next test number"""
    if not os.path.exists(base_output_dir):
        return 1
    
    tests = []
    for d in os.listdir(base_output_dir):
        if d.startswith("test_"):
            try:
                tests.append(int(d.split("_")[1]))
            except Exception:
                pass
    return max(tests) + 1 if tests else 1


def analyze_document_improved(
    input_path,
    output_dir=None,
    preprocess_method='adaptive',
    upscale=True,
    merge_overlaps=True,
    fix_fragments=True,
    cell_threshold=0.4,
    ocr_enabled=True,
    ocr_engine='doctr'
):
    """
    Enhanced document analysis with improved cell detection
    
    Note: DeepDoctection cell and table objects have read-only properties.
    This script focuses on preprocessing, detection quality analysis, and reporting.
    Actual cell modification is handled by DeepDoctection's table refinement.
    
    Args:
        input_path: Path to input image
        output_dir: Output directory (auto-generated if None)
        preprocess_method: 'adaptive', 'otsu', 'contrast', 'sharpen', or None
        upscale: Whether to upscale low-res images
        merge_overlaps: Whether to analyze overlapping cells (analysis only)
        fix_fragments: Whether to analyze fragmented cells (analysis only)
        cell_threshold: Cell detection confidence threshold (lower = more cells)
        ocr_enabled: Whether to enable OCR
        ocr_engine: OCR engine to use ('doctr' or 'tesseract')
    """
    if not os.path.exists(input_path):
        print(f"❌ File not found: {input_path}")
        return
    
    # Setup output directory
    if output_dir is None:
        test_id = get_next_test_number()
        output_dir = f"data/output/test_{test_id}"
        print(f"📁 Creating output directory: {output_dir}")
    
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    file_name = Path(input_path).stem
    
    # Preprocessing
    processed_path = input_path
    
    if upscale:
        processed_path = upscale_if_needed(processed_path)
    
    if preprocess_method and preprocess_method != 'none':
        processed_path = preprocess_image(processed_path, output_dir, preprocess_method)
    
    # Initialize analyzer with optimized settings
    print("\n🔧 Initializing DeepDoctection analyzer with enhanced settings...")
    
    config_overwrite = [
        "USE_TABLE_REFINEMENT=True",
        f"CELL.THRESHOLD={cell_threshold}",
    ]
    
    if ocr_enabled:
        if ocr_engine.lower() == 'doctr':
            config_overwrite.extend([
                "USE_OCR=True",
                "OCR.USE_DOCTR=True",
            ])
        elif ocr_engine.lower() == 'tesseract':
            config_overwrite.extend([
                "USE_OCR=True",
                "OCR.USE_TESSERACT=True",
            ])
        else:
            print(f"⚠️  Unknown OCR engine '{ocr_engine}', defaulting to DocTR")
            config_overwrite.extend([
                "USE_OCR=True",
                "OCR.USE_DOCTR=True",
            ])
    
    print(f"📋 Configuration:")
    for conf in config_overwrite:
        print(f"   - {conf}")
    
    analyzer = dd.get_dd_analyzer(config_overwrite=config_overwrite)
    
    # Save model profile
    print("\n📊 Saving model profile...")
    profile = get_model_profile(analyzer)
    save_model_profile(profile, output_dir, file_name)
    
    # Analyze document
    print(f"\n📄 Analyzing document: {processed_path}")
    with open(processed_path, "rb") as f:
        df = analyzer.analyze(path=processed_path, bytes=f.read())
    
    df.reset_state()
    page = next(iter(df))
    
    print(f"\n✅ Initial analysis complete!")
    print(f"📦 Layouts detected: {len(page.layouts)}")
    print(f"📊 Tables detected: {len(page.tables)}")
    
    # Analyze cells (without modification since properties are read-only)
    if page.tables:
        for t_idx, table in enumerate(page.tables):
            if not hasattr(table, 'cells') or not table.cells:
                continue
            
            print(f"\n📊 Analyzing Table {t_idx + 1}...")
            print(f"   Total cells detected: {len(table.cells)}")
            
            # Analyze overlaps (report only, cannot modify)
            if merge_overlaps:
                overlaps_found = analyze_cell_overlaps(table.cells, overlap_threshold=0.5)
            
            # Analyze fragments (report only, cannot modify)
            if fix_fragments:
                fragments_found = analyze_cell_fragments(table.cells, proximity_threshold=5)
    
    # Save visualizations
    print("\n🎨 Creating visualizations...")
    
    # Annotated image
    annotated = page.viz(show_tables=True, show_layouts=True)
    annotated_path = f"{output_dir}/{file_name}_annotated.png"
    Image.fromarray(annotated).save(annotated_path)
    print(f"✅ Annotated image: {annotated_path}")
    
    # Detailed cell visualization
    if page.tables:
        cells_path = f"{output_dir}/{file_name}_cells_detailed.png"
        visualize_cells_detailed(page, cells_path, show_scores=True, show_types=True)
    
    # Detection quality report
    if page.tables:
        report_path = f"{output_dir}/{file_name}_detection_report.txt"
        create_detection_report(page, report_path)
    
    # Save text
    text_path = f"{output_dir}/{file_name}_text.txt"
    with open(text_path, "w", encoding="utf-8") as f:
        f.write(page.text or "")
    print(f"✅ Text extracted: {text_path}")
    
    # Save and reconstruct tables
    if page.tables:
        print("\n📊 Processing tables...")
        
        # Combined ASCII file
        ascii_output = f"{output_dir}/{file_name}_tables_ascii.txt"
        with open(ascii_output, "w", encoding="utf-8") as f:
            f.write(f"Tables extracted from: {input_path}\n")
            f.write("=" * 80 + "\n\n")
            
            for i, table in enumerate(page.tables):
                # Save HTML if available
                if hasattr(table, 'html') and table.html:
                    html_path = f"{output_dir}/{file_name}_table_{i+1}.html"
                    with open(html_path, "w", encoding="utf-8") as html_f:
                        html_f.write(table.html)
                    print(f"✅ HTML Table {i+1}: {html_path}")
                
                # Write table info
                f.write(f"{'=' * 80}\n")
                f.write(f"TABLE {i+1}\n")
                f.write(f"{'=' * 80}\n\n")
                
                if hasattr(table, 'number_of_rows') and hasattr(table, 'number_of_columns'):
                    f.write(f"Dimensions: {table.number_of_rows} rows × {table.number_of_columns} columns\n")
                if hasattr(table, 'cells'):
                    f.write(f"Cells detected: {len(table.cells)}\n")
                f.write("\n")
                
                # Reconstruction with spans (RECOMMENDED)
                f.write(f"{'─' * 80}\n")
                f.write(f"RECONSTRUCTION (with merged cells)\n")
                f.write(f"{'─' * 80}\n\n")
                rebuilt_spans = rebuild_table_with_spans(table)
                f.write(rebuilt_spans)
                f.write("\n\n")
                
                # Spatial reconstruction (fallback)
                f.write(f"{'─' * 80}\n")
                f.write(f"SPATIAL RECONSTRUCTION (bbox-based)\n")
                f.write(f"{'─' * 80}\n\n")
                rebuilt_bbox = rebuild_table_with_bbox(table)
                f.write(rebuilt_bbox)
                f.write("\n\n")
        
        print(f"✅ ASCII tables: {ascii_output}")
        
        # Detailed reconstruction
        print("\n🔄 Advanced table reconstruction...")
        rebuilt_dir = Path(output_dir) / "rebuilt_tables"
        rebuilt_dir.mkdir(exist_ok=True)
        
        for idx, table in enumerate(page.tables):
            print(f"\n{'=' * 80}")
            print(f"TABLE {idx + 1} - DETAILED RECONSTRUCTION")
            print(f"{'=' * 80}")
            
            if hasattr(table, 'number_of_rows') and hasattr(table, 'number_of_columns'):
                print(f"Grid: {table.number_of_rows} rows × {table.number_of_columns} columns")
            
            if hasattr(table, 'cells'):
                print(f"Cells: {len(table.cells)}")
            
            # Save cell info
            cells_json_file = rebuilt_dir / f"table_{idx+1}_cells_info.json"
            cells_data = save_cells_info(table, cells_json_file)
            if cells_data:
                print(f"💾 Cell data: {cells_json_file}")
                
                # Report spans
                spans_found = [c for c in cells_data if 
                             (c.get('row_span') and c['row_span'] > 1) or 
                             (c.get('column_span') and c['column_span'] > 1)]
                if spans_found:
                    print(f"📐 {len(spans_found)} merged cell(s) detected")
            
            # Reconstruction with spans
            print("\n🔧 Reconstruction with merged cells:")
            rebuilt_spans = rebuild_table_with_spans(table)
            print(rebuilt_spans)
            
            output_file_spans = rebuilt_dir / f"table_{idx+1}_rebuilt_spans.txt"
            with open(output_file_spans, "w", encoding="utf-8") as f:
                f.write(f"TABLE {idx + 1} - RECONSTRUCTION WITH SPANS\n")
                f.write(f"{'=' * 80}\n\n")
                f.write("Method: Full row_span and col_span handling\n")
                if hasattr(table, 'number_of_rows'):
                    f.write(f"Rows: {table.number_of_rows}\n")
                if hasattr(table, 'number_of_columns'):
                    f.write(f"Columns: {table.number_of_columns}\n")
                f.write("\n")
                f.write(rebuilt_spans)
            
            # Spatial reconstruction
            output_file_bbox = rebuilt_dir / f"table_{idx+1}_rebuilt_bbox.txt"
            rebuilt_bbox = rebuild_table_with_bbox(table)
            with open(output_file_bbox, "w", encoding="utf-8") as f:
                f.write(f"TABLE {idx + 1} - SPATIAL RECONSTRUCTION\n")
                f.write(f"{'=' * 80}\n\n")
                f.write("Method: Bbox-based cell positioning\n\n")
                f.write(rebuilt_bbox)
            
            print(f"\n✅ Saved:")
            print(f"   - With spans: {output_file_spans}")
            print(f"   - Spatial:    {output_file_bbox}")
            print(f"   - Cell data:  {cells_json_file}")
    
    print(f"\n{'=' * 80}")
    print(f"🎉 ANALYSIS COMPLETE")
    print(f"{'=' * 80}")
    print(f"📁 Output directory: {output_dir}")
    print(f"\nKey files:")
    print(f"  - Annotated image: {file_name}_annotated.png")
    print(f"  - Cell visualization: {file_name}_cells_detailed.png")
    print(f"  - Detection report: {file_name}_detection_report.txt")
    print(f"  - ASCII tables: {file_name}_tables_ascii.txt")
    print(f"  - Rebuilt tables: rebuilt_tables/")
    print(f"{'=' * 80}")


# =============================================================================
# COMMAND LINE INTERFACE
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="Enhanced DeepDoctection document analysis with improved cell detection",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Basic analysis with all enhancements (uses DocTR by default)
  python analyze_document_improved.py input.png
  
  # Use Tesseract instead of DocTR
  python analyze_document_improved.py input.png --ocr-engine tesseract
  
  # Custom preprocessing with DocTR
  python analyze_document_improved.py input.png --preprocess otsu
  
  # Lower threshold for more cell detections
  python analyze_document_improved.py input.png --cell-threshold 0.3
  
  # Disable OCR for faster processing
  python analyze_document_improved.py input.png --no-ocr
  
  # Custom output directory
  python analyze_document_improved.py input.png --output-dir my_results
        """
    )
    
    parser.add_argument("input_file", help="Input image file to analyze")
    
    parser.add_argument(
        "--output-dir",
        help="Output directory (default: auto-generated test_N folder)"
    )
    
    parser.add_argument(
        "--preprocess",
        choices=['adaptive', 'otsu', 'contrast', 'sharpen', 'none'],
        default='adaptive',
        help="Preprocessing method (default: adaptive)"
    )
    
    parser.add_argument(
        "--no-upscale",
        action="store_true",
        help="Disable image upscaling"
    )
    
    parser.add_argument(
        "--no-merge-overlaps",
        action="store_true",
        help="Skip overlap analysis (DeepDoctection handles this automatically)"
    )
    
    parser.add_argument(
        "--no-fix-fragments",
        action="store_true",
        help="Skip fragment analysis (DeepDoctection handles this automatically)"
    )
    
    parser.add_argument(
        "--cell-threshold",
        type=float,
        default=0.4,
        help="Cell detection confidence threshold (default: 0.4, lower = more cells)"
    )
    
    parser.add_argument(
        "--no-ocr",
        action="store_true",
        help="Disable OCR (faster but less accurate text)"
    )
    
    parser.add_argument(
        "--ocr-engine",
        choices=['doctr', 'tesseract'],
        default='doctr',
        help="OCR engine to use (default: doctr). DocTR is usually faster and more accurate than Tesseract."
    )
    
    args = parser.parse_args()
    
    analyze_document_improved(
        input_path=args.input_file,
        output_dir=args.output_dir,
        preprocess_method=args.preprocess if args.preprocess != 'none' else None,
        upscale=not args.no_upscale,
        merge_overlaps=not args.no_merge_overlaps,
        fix_fragments=not args.no_fix_fragments,
        cell_threshold=args.cell_threshold,
        ocr_enabled=not args.no_ocr,
        ocr_engine=args.ocr_engine
    )


if __name__ == "__main__":
    main()