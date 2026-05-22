#!/bin/bash
IMAGE="data/input/image_0028.png"
SCRIPT="scripts/Detection_improvement.py"

echo "Testing Configuration 1: No preprocessing"
python $SCRIPT $IMAGE --preprocess none --cell-threshold 0.25 --output-dir data/output/config1_no_prep

echo ""
echo "Testing Configuration 2: Otsu"
python $SCRIPT $IMAGE --preprocess otsu --cell-threshold 0.30 --output-dir data/output/config2_otsu

echo ""
echo "Testing Configuration 3: Contrast only"
python $SCRIPT $IMAGE --preprocess contrast --cell-threshold 0.30 --output-dir data/output/config3_contrast

echo ""
echo "Done! Check the detection reports in data/output/config*/image_0028_detection_report.txt"
