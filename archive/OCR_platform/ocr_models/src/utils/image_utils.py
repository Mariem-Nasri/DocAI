"""
Image Utilities
Helper functions for image loading and processing
"""

from PIL import Image
import numpy as np


def load_image(image_path):
    """
    Load image from path
    
    Args:
        image_path: Path to image file
        
    Returns:
        PIL.Image: Loaded image in RGB
    """
    image = Image.open(image_path).convert("RGB")
    return image


def resize_image(image, scale=0.5):
    """
    Resize image by scale factor
    
    Args:
        image: PIL Image
        scale: Scale factor
        
    Returns:
        PIL.Image: Resized image
    """
    width, height = image.size
    new_size = (int(width * scale), int(height * scale))
    return image.resize(new_size)


def crop_region(image, bbox, padding=0):
    """
    Crop region from image with optional padding
    
    Args:
        image: PIL Image
        bbox: [xmin, ymin, xmax, ymax]
        padding: Padding around bbox
        
    Returns:
        PIL.Image: Cropped image
    """
    xmin, ymin, xmax, ymax = bbox
    width, height = image.size
    
    # Add padding
    xmin = max(0, xmin - padding)
    ymin = max(0, ymin - padding)
    xmax = min(width, xmax + padding)
    ymax = min(height, ymax + padding)
    
    return image.crop((xmin, ymin, xmax, ymax))


def pil_to_numpy(image):
    """
    Convert PIL Image to numpy array
    
    Args:
        image: PIL Image
        
    Returns:
        np.ndarray: Numpy array
    """
    return np.array(image)