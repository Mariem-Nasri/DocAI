"""
Visualization Functions
Functions to visualize detection results and tables
"""

import matplotlib.pyplot as plt
import matplotlib.patches as patches
import numpy as np


# Colors for visualization
COLORS = [[0.000, 0.447, 0.741], [0.850, 0.325, 0.098], [0.929, 0.694, 0.125],
          [0.494, 0.184, 0.556], [0.466, 0.674, 0.188], [0.301, 0.745, 0.933]]


def plot_detections(image, scores, labels, boxes, id2label, threshold=0.8):
    """
    Plot detection results on image
    
    Args:
        image: PIL Image
        scores: Detection scores
        labels: Detection labels
        boxes: Detection boxes
        id2label: Label ID to name mapping
        threshold: Confidence threshold for display
    """
    plt.figure(figsize=(16, 10))
    plt.imshow(image)
    ax = plt.gca()
    
    colors = COLORS * 100
    
    for score, label, box, c in zip(scores.tolist(), labels.tolist(), 
                                     boxes.tolist(), colors):
        if score < threshold:
            continue
            
        xmin, ymin, xmax, ymax = box
        
        ax.add_patch(plt.Rectangle(
            (xmin, ymin), xmax - xmin, ymax - ymin,
            fill=False, color=c, linewidth=3
        ))
        
        text = f'{id2label[label]}: {score:0.2f}'
        ax.text(xmin, ymin, text, fontsize=15,
                bbox=dict(facecolor='yellow', alpha=0.5))
    
    plt.axis('off')
    plt.show()


def plot_table_structure(image, scores, labels, boxes, id2label, threshold=0.8):
    """
    Plot table structure (rows, columns, cells)
    
    Args:
        image: PIL Image
        scores: Detection scores
        labels: Detection labels
        boxes: Detection boxes
        id2label: Label ID to name mapping
        threshold: Confidence threshold
    """
    plt.figure(figsize=(16, 10))
    plt.imshow(image)
    ax = plt.gca()
    
    colors = {
        'table': 'red',
        'table row': 'blue',
        'table column': 'green',
        'table spanning cell': 'yellow',
        'table projected row header': 'orange',
        'table column header': 'purple'
    }
    
    for box, label, score in zip(boxes.tolist(), labels.tolist(), scores.tolist()):
        if score < threshold:
            continue
        
        xmin, ymin, xmax, ymax = box
        label_name = id2label[label]
        color = colors.get(label_name, 'gray')
        
        ax.add_patch(plt.Rectangle(
            (xmin, ymin), xmax - xmin, ymax - ymin,
            fill=False, color=color, linewidth=2
        ))
        
        text = f'{label_name}: {score:.2f}'
        ax.text(xmin, ymin, text, fontsize=8,
                bbox=dict(facecolor=color, alpha=0.5),
                color='white', weight='bold')
    
    plt.axis('off')
    plt.show()


def visualize_cells_with_text(image, cells, num_rows, num_cols, save_path=None):
    """
    Visualize extracted table cells with OCR text
    
    Args:
        image: PIL Image
        cells: List of cell dicts
        num_rows: Number of rows
        num_cols: Number of columns
        save_path: Optional path to save figure
    """
    fig, ax = plt.subplots(figsize=(20, 14))
    ax.imshow(image)
    
    colors = plt.cm.tab20(np.linspace(0, 1, num_rows))
    
    for cell in cells:
        if cell.get('is_spanned'):
            continue
        
        x1, y1, x2, y2 = cell['bbox']
        row = cell['row']
        col = cell['col']
        text = cell['text']
        
        # Draw cell border
        rect = patches.Rectangle(
            (x1, y1), x2 - x1, y2 - y1,
            linewidth=2,
            edgecolor=colors[row % len(colors)],
            facecolor='none'
        )
        ax.add_patch(rect)
        
        # Add cell index
        ax.text(x1 + 4, y1 + 14, f"[{row},{col}]",
                fontsize=8, color='red', weight='bold',
                bbox=dict(boxstyle='round', facecolor='white', alpha=0.7))
        
        # Add OCR text
        if text:
            display_text = text[:40] + '...' if len(text) > 40 else text
            ax.text((x1 + x2) / 2, (y1 + y2) / 2, display_text,
                    fontsize=9, ha='center', va='center',
                    bbox=dict(facecolor='yellow', alpha=0.6))
    
    plt.axis('off')
    plt.tight_layout()
    
    if save_path:
        plt.savefig(save_path, bbox_inches='tight', dpi=150)
        print(f"✓ Saved visualization to {save_path}")
    
    plt.show()