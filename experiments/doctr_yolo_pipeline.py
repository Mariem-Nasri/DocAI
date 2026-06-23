"""
Table OCR Pipeline — DocTR + YOLOv11 (local script)
=====================================================
Converted from Colab notebook: Doctr_v2.ipynb

Pipeline overview
-----------------
1. Table detection   — YOLOv11 document-layout model (Armaggheddon/yolo11-document-layout)
2. Cell extraction   — XML annotations (ICDAR / PubTabNet) or OpenCV structure detection
3. OCR recognition   — DocTR CRNN fine-tuned on cropped table cells
4. Export            — CSV per table

Dependencies
------------
    pip install ultralytics huggingface_hub python-doctr[torch] \
                opencv-python torch torchvision tqdm pillow pandas \
                jsonlines requests

Usage
-----
    # Inference only (uses pretrained weights)
    python doctr_yolo_pipeline.py --mode inference --images path/to/images

    # Fine-tune OCR on ICDAR data, then run inference
    python doctr_yolo_pipeline.py --mode train_ocr --images path/to/images --xml path/to/xml
    python doctr_yolo_pipeline.py --mode inference  --images path/to/images --xml path/to/xml \
                                  --ocr_weights trained_doctr_ocr.pt

    # Step-by-step debug on a single image
    python doctr_yolo_pipeline.py --mode debug --images path/to/single_image.jpg
"""

import os
import sys
import json
import argparse
import shutil
from pathlib import Path
from collections import defaultdict

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import Dataset, DataLoader
import torchvision.transforms as T
from PIL import Image, ImageDraw
import cv2
import xml.etree.ElementTree as ET
from tqdm.auto import tqdm

from ultralytics import YOLO
from huggingface_hub import hf_hub_download
from doctr.models import recognition


# ──────────────────────────────────────────────────────────────────────────────
# 1. YOLO TABLE DETECTOR
# ──────────────────────────────────────────────────────────────────────────────

class TableDetector:
    """
    Detect tables in document images using a YOLOv11 layout model.
    Falls back to the keremberke pretrained model if no custom weights are given.
    """

    HUGGINGFACE_REPO = "Armaggheddon/yolo11-document-layout"
    HUGGINGFACE_FILE = "yolo11n_doc_layout.pt"

    def __init__(self, model_path: str | None = None):
        if model_path and os.path.exists(model_path):
            self.model = YOLO(model_path)
            print(f"[TableDetector] Loaded custom weights: {model_path}")
        else:
            print("[TableDetector] Downloading pretrained YOLOv11 layout model …")
            dl_path = hf_hub_download(
                repo_id=self.HUGGINGFACE_REPO,
                filename=self.HUGGINGFACE_FILE,
                repo_type="model",
            )
            self.model = YOLO(dl_path)
            print("[TableDetector] ✓ Model ready")

    def detect_tables(self, image_path: str, conf: float = 0.3) -> list[list[float]]:
        """Return list of [x1, y1, x2, y2] boxes labelled as 'Table'."""
        results = self.model.predict(image_path, conf=conf, verbose=False)[0]
        boxes = [
            box.cpu().numpy().tolist()
            for box, cls in zip(results.boxes.xyxy, results.boxes.cls)
            if "table" in results.names[int(cls)].lower()
        ]
        # Fallback: return all detections if nothing matched 'table'
        if not boxes and len(results.boxes) > 0:
            print(f"  [TableDetector] No 'table' class found. Classes: {results.names}")
            boxes = [b.cpu().numpy().tolist() for b in results.boxes.xyxy]
        return boxes


# ──────────────────────────────────────────────────────────────────────────────
# 2. CELL LOADING (XML) AND CROPPING
# ──────────────────────────────────────────────────────────────────────────────

def load_cells_from_xml(image_path: str, xml_dir: str | None = None) -> list[dict]:
    """
    Parse an ICDAR-style XML annotation file and return cell dicts
    with keys 'bbox' ([x1,y1,x2,y2]) and 'text'.
    """
    if xml_dir:
        xml_path = Path(xml_dir) / Path(image_path).with_suffix(".xml").name
    else:
        xml_path = str(image_path).replace("Images", "Annotations").replace(".jpg", ".xml")

    if not os.path.exists(xml_path):
        return []

    tree = ET.parse(xml_path)
    root = tree.getroot()
    cells = []

    for cell in root.findall(".//cell"):
        coords_elem = cell.find("Coords")
        if coords_elem is None:
            continue
        coords = coords_elem.attrib.get("points", "").strip()
        if not coords:
            continue

        points = coords.split()
        xs = [int(p.split(",")[0]) for p in points]
        ys = [int(p.split(",")[1]) for p in points]

        text_elem = cell.find("Text")
        text = (text_elem.text or "").strip() if text_elem is not None else ""

        cells.append({"bbox": [min(xs), min(ys), max(xs), max(ys)], "text": text})

    return cells


def crop_cells_from_image(
    image_path: str,
    cells: list[dict],
    table_bbox: list[float] | None = None,
    min_size: int = 10,
) -> list[dict]:
    """
    Crop individual cell images from a document page.

    Returns list of dicts with keys:
        image          — PIL.Image crop
        text           — ground-truth string (may be empty)
        bbox           — [x1,y1,x2,y2] relative to table_img origin
        original_bbox  — [x1,y1,x2,y2] in original image coordinates
    """
    image = Image.open(image_path).convert("RGB")

    if table_bbox:
        tx1, ty1, tx2, ty2 = map(int, table_bbox)
        table_img = image.crop((tx1, ty1, tx2, ty2))
        offset_x, offset_y = tx1, ty1
    else:
        table_img = image
        offset_x, offset_y = 0, 0

    cropped = []
    for cell in cells:
        cx1, cy1, cx2, cy2 = cell["bbox"]

        # Convert to table-relative coordinates
        rx1 = max(0, cx1 - offset_x)
        ry1 = max(0, cy1 - offset_y)
        rx2 = min(table_img.width,  cx2 - offset_x)
        ry2 = min(table_img.height, cy2 - offset_y)

        if (rx2 - rx1) < min_size or (ry2 - ry1) < min_size:
            continue

        cell_img = table_img.crop((rx1, ry1, rx2, ry2))
        cropped.append({
            "image":         cell_img,
            "text":          cell.get("text", ""),
            "bbox":          [rx1, ry1, rx2, ry2],
            "original_bbox": cell["bbox"],
        })

    return cropped


# ──────────────────────────────────────────────────────────────────────────────
# 3. DOCTR OCR — DATASET, TRAINER, INFERENCE
# ──────────────────────────────────────────────────────────────────────────────

class DoctrOCRDataset(Dataset):
    """Minimal dataset wrapper that feeds (numpy_image, text) to DocTR."""

    def __init__(self, cropped_cells: list[dict]):
        self.data = [c for c in cropped_cells if c["text"].strip()]

    def __len__(self):
        return len(self.data)

    def __getitem__(self, idx):
        item = self.data[idx]
        img_np = np.array(item["image"].convert("RGB"))
        return img_np, item["text"]


def _collate(batch):
    images, texts = zip(*batch)
    return list(images), list(texts)


class DoctrOCRTrainer:
    """Fine-tune a pretrained DocTR CRNN model on cropped table cells."""

    ARCHITECTURES = {
        "crnn_vgg16_bn":          recognition.crnn_vgg16_bn,
        "crnn_mobilenet_v3_small": recognition.crnn_mobilenet_v3_small,
    }

    def __init__(
        self,
        architecture: str = "crnn_vgg16_bn",
        pretrained: bool = True,
        device: str = "auto",
    ):
        self.device = (
            ("cuda" if torch.cuda.is_available() else "cpu")
            if device == "auto"
            else device
        )
        builder = self.ARCHITECTURES.get(architecture)
        if builder is None:
            raise ValueError(f"Unknown architecture '{architecture}'. "
                             f"Choose from: {list(self.ARCHITECTURES)}")
        self.model = builder(pretrained=pretrained).to(self.device)
        print(f"[DoctrOCRTrainer] {architecture} on {self.device} "
              f"({'pretrained' if pretrained else 'random init'})")

    def train(
        self,
        train_cells: list[dict],
        val_cells:   list[dict] | None = None,
        epochs:      int   = 10,
        batch_size:  int   = 32,
        lr:          float = 1e-4,
    ):
        train_loader = DataLoader(
            DoctrOCRDataset(train_cells),
            batch_size=batch_size,
            shuffle=True,
            collate_fn=_collate,
            num_workers=0,
        )
        val_loader = None
        if val_cells:
            val_loader = DataLoader(
                DoctrOCRDataset(val_cells),
                batch_size=batch_size,
                shuffle=False,
                collate_fn=_collate,
                num_workers=0,
            )

        optimizer = torch.optim.Adam(self.model.parameters(), lr=lr)
        scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(optimizer, patience=2)
        best_val   = float("inf")

        for epoch in range(1, epochs + 1):
            self.model.train()
            total_loss = 0.0
            bar = tqdm(train_loader, desc=f"Epoch {epoch}/{epochs}")
            for imgs, texts in bar:
                try:
                    out  = self.model(imgs, target=texts)
                    loss = out["loss"]
                    optimizer.zero_grad()
                    loss.backward()
                    torch.nn.utils.clip_grad_norm_(self.model.parameters(), 5.0)
                    optimizer.step()
                    total_loss += loss.item()
                    bar.set_postfix(loss=f"{loss.item():.4f}")
                except Exception as exc:
                    print(f"  [train] skipped batch — {exc}")

            avg = total_loss / max(len(train_loader), 1)
            msg = f"Epoch {epoch} — train_loss={avg:.4f}"

            if val_loader:
                val_loss = self._validate(val_loader)
                msg += f"  val_loss={val_loss:.4f}"
                scheduler.step(val_loss)
                if val_loss < best_val:
                    best_val = val_loss
                    self.save("best_doctr_ocr.pt")

            print(msg)

        self.model.eval()
        print("[DoctrOCRTrainer] ✓ Training complete")
        return self.model

    def _validate(self, loader) -> float:
        self.model.eval()
        total = 0.0
        with torch.no_grad():
            for imgs, texts in loader:
                try:
                    total += self.model(imgs, target=texts)["loss"].item()
                except Exception:
                    pass
        self.model.train()
        return total / max(len(loader), 1)

    def save(self, path: str):
        torch.save(self.model.state_dict(), path)
        print(f"[DoctrOCRTrainer] Saved → {path}")

    def load(self, path: str):
        self.model.load_state_dict(torch.load(path, map_location=self.device))
        self.model.eval()
        print(f"[DoctrOCRTrainer] Loaded ← {path}")


def ocr_cells_batch(
    ocr_model,
    cropped_cells: list[dict],
    batch_size: int = 16,
) -> list[str]:
    """Run DocTR inference on a list of cropped cell images."""
    ocr_model.eval()
    texts = []
    for i in range(0, len(cropped_cells), batch_size):
        batch = cropped_cells[i : i + batch_size]
        imgs  = [np.array(c["image"].convert("RGB")) for c in batch]
        with torch.no_grad():
            preds = ocr_model(imgs)
        texts.extend(p["value"] for p in preds)
    return texts


# ──────────────────────────────────────────────────────────────────────────────
# 4. END-TO-END PIPELINE
# ──────────────────────────────────────────────────────────────────────────────

class TableOCRPipeline:
    """
    Detect tables → load / detect cells → OCR → reconstruct → export.
    """

    def __init__(
        self,
        detector_path: str | None = None,
        ocr_model                 = None,
        device: str               = "auto",
    ):
        self.device = ("cuda" if torch.cuda.is_available() else "cpu") if device == "auto" else device
        self.detector = TableDetector(detector_path)

        if ocr_model is None:
            self.ocr = recognition.crnn_vgg16_bn(pretrained=True).to(self.device)
        else:
            self.ocr = ocr_model.to(self.device)
        self.ocr.eval()
        print("[TableOCRPipeline] ✓ Pipeline ready")

    def extract_tables(
        self,
        image_path: str,
        xml_dir:    str | None = None,
        conf:       float = 0.3,
    ) -> list[dict]:
        table_bboxes = self.detector.detect_tables(image_path, conf=conf)
        if not table_bboxes:
            print("  [Pipeline] No tables detected")
            return []

        print(f"  [Pipeline] {len(table_bboxes)} table(s) detected")
        results = []

        for idx, bbox in enumerate(table_bboxes):
            cells = load_cells_from_xml(image_path, xml_dir) if xml_dir else []
            if not cells:
                # No XML available — treat entire table as one region
                cells = [{"bbox": list(map(int, bbox)), "text": ""}]

            cropped = crop_cells_from_image(image_path, cells, bbox)
            if not cropped:
                continue

            pred_texts = ocr_cells_batch(self.ocr, cropped)

            # Sort cells top-to-bottom, left-to-right
            cell_data = sorted(
                [{"bbox": c["original_bbox"], "text": t}
                 for c, t in zip(cropped, pred_texts)],
                key=lambda c: (c["bbox"][1], c["bbox"][0]),
            )

            results.append({
                "table_id":  idx,
                "bbox":      bbox,
                "cells":     cell_data,
                "num_cells": len(cell_data),
            })

        return results

    def export_to_csv(self, results: list[dict], output_prefix: str):
        """Export each table to a separate CSV file."""
        try:
            import pandas as pd
        except ImportError:
            print("  [export] pandas not installed — skipping CSV export")
            return

        for table in results:
            rows = defaultdict(list)
            for cell in table["cells"]:
                rows[cell["bbox"][1]].append(cell["text"])

            df  = pd.DataFrame(list(rows.values()))
            out = f"{output_prefix}_table{table['table_id']}.csv"
            df.to_csv(out, index=False, header=False)
            print(f"  [export] Saved → {out}")


# ──────────────────────────────────────────────────────────────────────────────
# 5. YOLO TABLE DETECTOR TRAINER (for retraining from ICDAR XML)
# ──────────────────────────────────────────────────────────────────────────────

class YOLOTableTrainer:
    """Convert ICDAR XML annotations to YOLO format and train a detector."""

    def __init__(self, base_model: str = "yolo11n.pt"):
        self.model = YOLO(base_model)
        print(f"[YOLOTableTrainer] Base model: {base_model}")

    def prepare_dataset(
        self,
        images_dir:      str,
        annotations_dir: str,
        output_dir:      str = "yolo_table_dataset",
    ) -> str:
        out = Path(output_dir)
        (out / "images" / "train").mkdir(parents=True, exist_ok=True)
        (out / "labels" / "train").mkdir(parents=True, exist_ok=True)

        img_files = list(Path(images_dir).glob("*.jpg")) + \
                    list(Path(images_dir).glob("*.png"))
        converted  = 0

        for img_file in tqdm(img_files, desc="Converting annotations"):
            xml_file = Path(annotations_dir) / f"{img_file.stem}.xml"
            if not xml_file.exists():
                continue
            try:
                tree  = ET.parse(xml_file)
                root  = tree.getroot()
                img   = Image.open(img_file)
                iw, ih = img.size

                table_elem = root.find(".//table")
                if table_elem is None:
                    continue
                coords_elem = table_elem.find("Coords")
                if coords_elem is None:
                    continue
                pts = coords_elem.attrib.get("points", "").strip().split()
                if not pts:
                    continue

                xs = [int(p.split(",")[0]) for p in pts]
                ys = [int(p.split(",")[1]) for p in pts]
                xc = ((min(xs) + max(xs)) / 2) / iw
                yc = ((min(ys) + max(ys)) / 2) / ih
                bw = (max(xs) - min(xs)) / iw
                bh = (max(ys) - min(ys)) / ih

                label_path = out / "labels" / "train" / f"{img_file.stem}.txt"
                label_path.write_text(f"0 {xc:.6f} {yc:.6f} {bw:.6f} {bh:.6f}\n")

                shutil.copy(img_file, out / "images" / "train" / img_file.name)
                converted += 1
            except Exception as exc:
                print(f"  Skipped {img_file.name}: {exc}")

        yaml_path = out / "data.yaml"
        yaml_path.write_text(
            f"path: {out.absolute()}\n"
            "train: images/train\n"
            "val:   images/train\n\n"
            "nc: 1\n"
            "names: ['Table']\n"
        )
        print(f"[YOLOTableTrainer] Converted {converted} images → {out}")
        return str(yaml_path)

    def train(
        self,
        data_yaml: str,
        epochs:    int = 50,
        imgsz:     int = 640,
        batch:     int = 16,
    ):
        self.model.train(
            data=data_yaml,
            epochs=epochs,
            imgsz=imgsz,
            batch=batch,
            patience=10,
            save=True,
            device=0 if torch.cuda.is_available() else "cpu",
        )
        print("[YOLOTableTrainer] ✓ Training complete")


# ──────────────────────────────────────────────────────────────────────────────
# 6. VISUALIZATION HELPERS
# ──────────────────────────────────────────────────────────────────────────────

def draw_results(image_path: str, results: list[dict], output_dir: str = "vis_output"):
    Path(output_dir).mkdir(exist_ok=True, parents=True)
    palette = ["red", "blue", "green", "orange", "purple"]

    for table in results:
        img  = Image.open(image_path).convert("RGB")
        draw = ImageDraw.Draw(img)
        col  = palette[table["table_id"] % len(palette)]

        x1, y1, x2, y2 = map(int, table["bbox"])
        draw.rectangle([x1, y1, x2, y2], outline=col, width=4)
        draw.text((x1, max(0, y1 - 18)), f"Table {table['table_id'] + 1}", fill=col)

        for cell in table["cells"][:30]:
            cx1, cy1, cx2, cy2 = map(int, cell["bbox"])
            draw.rectangle([cx1, cy1, cx2, cy2], outline="cyan", width=1)
            if cell["text"]:
                draw.text((cx1 + 2, cy1 + 2), cell["text"][:25], fill="lime")

        stem = Path(image_path).stem
        out  = f"{output_dir}/{stem}_table{table['table_id']}.jpg"
        img.save(out)
        print(f"  [vis] Saved → {out}")


# ──────────────────────────────────────────────────────────────────────────────
# 7. CLI ENTRY POINT
# ──────────────────────────────────────────────────────────────────────────────

def parse_args():
    p = argparse.ArgumentParser(
        description="Table OCR Pipeline — DocTR + YOLOv11",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--mode", choices=["train_detector", "train_ocr", "inference", "debug"],
                   default="inference")
    p.add_argument("--images",       required=True,
                   help="Path to image file (debug/inference) or directory (train)")
    p.add_argument("--xml",          default=None,
                   help="Directory containing XML cell annotations (optional)")
    p.add_argument("--detector",     default=None,
                   help="Path to custom YOLO weights (.pt)")
    p.add_argument("--ocr_weights",  default=None,
                   help="Path to fine-tuned DocTR weights (.pt)")
    p.add_argument("--output",       default="output",
                   help="Output directory for CSVs / visualizations")
    p.add_argument("--epochs",       type=int,   default=10)
    p.add_argument("--batch_size",   type=int,   default=32)
    p.add_argument("--conf",         type=float, default=0.3,
                   help="YOLO detection confidence threshold")
    p.add_argument("--max_train_images", type=int, default=100,
                   help="Max images to use for OCR training (None = all)")
    return p.parse_args()


def main():
    args = parse_args()
    Path(args.output).mkdir(exist_ok=True, parents=True)

    # ── MODE: train_detector ──────────────────────────────────────────────────
    if args.mode == "train_detector":
        if not args.xml:
            sys.exit("--xml is required for train_detector mode")
        trainer   = YOLOTableTrainer()
        data_yaml = trainer.prepare_dataset(args.images, args.xml, args.output + "/yolo_dataset")
        trainer.train(data_yaml, epochs=args.epochs)

    # ── MODE: train_ocr ───────────────────────────────────────────────────────
    elif args.mode == "train_ocr":
        img_files = sorted(
            list(Path(args.images).glob("*.jpg")) +
            list(Path(args.images).glob("*.png"))
        )[: args.max_train_images]

        all_cells: list[dict] = []
        for img_file in tqdm(img_files, desc="Loading cells for OCR training"):
            cells   = load_cells_from_xml(str(img_file), args.xml) if args.xml else []
            if cells:
                cropped = crop_cells_from_image(str(img_file), cells)
                all_cells.extend(cropped)

        if not all_cells:
            sys.exit("No cells found for training. Check --images and --xml paths.")

        split    = int(len(all_cells) * 0.9)
        trainer  = DoctrOCRTrainer()
        trained  = trainer.train(
            all_cells[:split],
            val_cells  = all_cells[split:],
            epochs     = args.epochs,
            batch_size = args.batch_size,
        )
        trainer.save(os.path.join(args.output, "trained_doctr_ocr.pt"))

    # ── MODE: inference ───────────────────────────────────────────────────────
    elif args.mode == "inference":
        ocr_model = None
        if args.ocr_weights and os.path.exists(args.ocr_weights):
            t = DoctrOCRTrainer()
            t.load(args.ocr_weights)
            ocr_model = t.model

        pipeline = TableOCRPipeline(
            detector_path = args.detector,
            ocr_model     = ocr_model,
        )

        img_path = Path(args.images)
        if img_path.is_file():
            images = [img_path]
        else:
            images = sorted(img_path.glob("*.jpg")) + sorted(img_path.glob("*.png"))

        for img in images:
            print(f"\n{'='*60}")
            print(f"  Processing: {img.name}")
            print('='*60)
            results = pipeline.extract_tables(str(img), xml_dir=args.xml, conf=args.conf)
            if results:
                draw_results(str(img), results, output_dir=args.output + "/vis")
                pipeline.export_to_csv(results, output_prefix=f"{args.output}/{img.stem}")
                for t in results:
                    print(f"  Table {t['table_id']+1}: {t['num_cells']} cells")
                    for c in t["cells"][:5]:
                        print(f"    {c['bbox']}  →  \"{c['text']}\"")

    # ── MODE: debug ───────────────────────────────────────────────────────────
    elif args.mode == "debug":
        img_path = args.images  # expect single file path
        print(f"\n{'='*60}\nDEBUG: {img_path}\n{'='*60}")

        # Step 1 — Load image
        img = Image.open(img_path)
        print(f"\n[1] Image size: {img.size}")

        # Step 2 — Detect tables
        detector     = TableDetector(args.detector)
        table_bboxes = detector.detect_tables(img_path, conf=args.conf)
        print(f"\n[2] Tables detected: {len(table_bboxes)}")

        if not table_bboxes:
            print("     Retrying with conf=0.1 …")
            table_bboxes = detector.detect_tables(img_path, conf=0.1)
            print(f"     conf=0.1 → {len(table_bboxes)} detections")

        if table_bboxes:
            vis = img.copy()
            d   = ImageDraw.Draw(vis)
            for b in table_bboxes:
                d.rectangle(list(map(int, b)), outline="red", width=3)
            vis.save(os.path.join(args.output, "debug_tables.jpg"))
            print(f"     Saved debug_tables.jpg")

        # Step 3 — Load cells
        cells = load_cells_from_xml(img_path, args.xml) if args.xml else []
        print(f"\n[3] Cells from XML: {len(cells)}")

        # Step 4 — Crop & OCR
        if cells and table_bboxes:
            cropped = crop_cells_from_image(img_path, cells, table_bboxes[0])
            print(f"\n[4] Cropped: {len(cropped)} cells")

            ocr = recognition.crnn_vgg16_bn(pretrained=True)
            ocr.eval()

            sample = cropped[:5]
            preds  = ocr_cells_batch(ocr, sample)
            print("\n[5] OCR sample (GT → Pred):")
            for cell, pred in zip(sample, preds):
                print(f"     \"{cell['text']}\"  →  \"{pred}\"")


if __name__ == "__main__":
    main()
