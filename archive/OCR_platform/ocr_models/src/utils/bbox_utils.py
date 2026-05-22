"""
Bounding Box Utilities
Helper functions for bbox operations
"""


def calculate_iou(box1, box2):
    """
    Calculate Intersection over Union (IoU) between two boxes
    
    Args:
        box1: [xmin, ymin, xmax, ymax]
        box2: [xmin, ymin, xmax, ymax]
        
    Returns:
        float: IoU value
    """
    x1 = max(box1[0], box2[0])
    y1 = max(box1[1], box2[1])
    x2 = min(box1[2], box2[2])
    y2 = min(box1[3], box2[3])
    
    intersection = max(0, x2 - x1) * max(0, y2 - y1)
    area1 = (box1[2] - box1[0]) * (box1[3] - box1[1])
    area2 = (box2[2] - box2[0]) * (box2[3] - box2[1])
    union = area1 + area2 - intersection
    
    return intersection / union if union > 0 else 0


def create_cell_grid(rows, columns):
    """
    Create grid of cells from rows and columns
    
    Args:
        rows: List of row dicts with 'bbox' key
        columns: List of column dicts with 'bbox' key
        
    Returns:
        list: List of cell dicts
    """
    cells = []
    
    for i, row in enumerate(rows):
        for j, col in enumerate(columns):
            # Cell bbox from row-column intersection
            xmin = col['bbox'][0]
            ymin = row['bbox'][1]
            xmax = col['bbox'][2]
            ymax = row['bbox'][3]
            
            cells.append({
                'row': i,
                'col': j,
                'bbox': [xmin, ymin, xmax, ymax],
                'text': ''
            })
    
    return cells


def merge_spanning_cells(cells, spanning_cells, iou_threshold=0.5):
    """
    Identify and merge spanning cells
    
    Args:
        cells: List of cell dicts
        spanning_cells: List of spanning cell dicts
        iou_threshold: IoU threshold for matching
        
    Returns:
        list: Updated cells with spanning info
    """
    for span in spanning_cells:
        span_bbox = span['bbox']
        covered_cells = []
        
        for cell in cells:
            iou = calculate_iou(cell['bbox'], span_bbox)
            if iou > iou_threshold:
                covered_cells.append(cell)
        
        # Mark cells as spanning
        if len(covered_cells) > 1:
            covered_cells[0]['rowspan'] = len(set(c['row'] for c in covered_cells))
            covered_cells[0]['colspan'] = len(set(c['col'] for c in covered_cells))
            
            for cell in covered_cells[1:]:
                cell['is_spanned'] = True
    
    return cells