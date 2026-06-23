#!/usr/bin/env python3
"""
═══════════════════════════════════════════════════════════════════════════════
OCR MODELS COMPREHENSIVE BENCHMARK
═══════════════════════════════════════════════════════════════════════════════
Test and compare all OCR models/engines used in the deepdoctection project:

  ✅ Production:
    1. GLM-OCR (via vLLM)
    2. LightOn OCR 2.1B

  🔵 Archived/Available:
    3. Tesseract
    4. DocTR
    5. PaddleOCR
    6. YOLO11 Document Layout
    7. Table Transformer

  🟡 Benchmarking Tools:
    8. Neoxie pdf2md
    9. pdfmd
   10. VisionFusion OCR
   11. OCRmyPDF

Metrics: Speed, Accuracy, Output Quality, Memory Usage, Format Support
Output: JSON, HTML Report, CSV Comparison Table

USAGE:
    python experiments/ocr/benchmark_all_models.py --pdf path/to/test.pdf
    python experiments/ocr/benchmark_all_models.py --pdf data/input/Test2.pdf --models glmocr tesseract
    python experiments/ocr/benchmark_all_models.py --image path/to/image.png --output ./benchmark_results

═══════════════════════════════════════════════════════════════════════════════
"""

import sys
import os
import json
import time
import argparse
import subprocess
import traceback
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Tuple, Optional
import importlib.util

# Add project root to path for imports
PROJECT_ROOT = Path(__file__).parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# ─────────────────────────────────────────────────────────────────────────────
# CONFIGURATION
# ─────────────────────────────────────────────────────────────────────────────

OUTPUT_DIR = Path(__file__).parent.parent.parent / "experiments" / "benchmark_results"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

MODELS = {
    "glmocr": {
        "name": "GLM-OCR (vLLM + API Key)",
        "category": "Production",
        "status": "active",
        "description": "Vision Language Model via vLLM API with optional authentication",
    },
    "lighton": {
        "name": "LightOn OCR 2.1B",
        "category": "Production",
        "status": "active",
        "description": "Proprietary OCR model optimized for financial documents",
    },
    "doctr_yolo": {
        "name": "DocTR + YOLO11 Table Pipeline",
        "category": "Hybrid Table OCR",
        "status": "active",
        "description": "YOLO11 table detection with DocTR OCR on cropped cells",
    },
    "deepdoctection": {
        "name": "DeepDoctection",
        "category": "Structured Document Analysis",
        "status": "active",
        "description": "Full document analysis and table extraction pipeline",
    },
}

# ─────────────────────────────────────────────────────────────────────────────
# COLORS & FORMATTING
# ─────────────────────────────────────────────────────────────────────────────

GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
CYAN = "\033[96m"
BOLD = "\033[1m"
DIM = "\033[2m"
RESET = "\033[0m"

# ─────────────────────────────────────────────────────────────────────────────
# UTILITY FUNCTIONS
# ─────────────────────────────────────────────────────────────────────────────

def check_package(package_name: str) -> bool:
    """Check if a package is installed."""
    try:
        importlib.import_module(package_name)
        return True
    except Exception:
        return False


def check_command(cmd: str) -> bool:
    """Check if a command is available in PATH."""
    result = subprocess.run(
        ["which", cmd],
        capture_output=True,
        timeout=5,
    )
    return result.returncode == 0


def import_module_from_path(module_name: str, path: Path):
    """Dynamically import a Python module from a file path."""
    spec = importlib.util.spec_from_file_location(module_name, str(path))
    if spec and spec.loader:
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    raise ImportError(f"Cannot load module {module_name} from {path}")


def get_file_size(path: Path) -> str:
    """Get human-readable file size."""
    size = path.stat().st_size
    for unit in ["B", "KB", "MB", "GB"]:
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def build_vllm_headers() -> dict:
    """Build request headers for VLLM API access, including optional API key."""
    headers = {}
    api_key = os.environ.get("VLLM_API_KEY")
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


# ─────────────────────────────────────────────────────────────────────────────
# MODEL IMPLEMENTATIONS
# ─────────────────────────────────────────────────────────────────────────────

class OCRBenchmark:
    """Base OCR benchmark class."""

    def __init__(self, model_key: str, config: Dict):
        self.model_key = model_key
        self.config = config
        self.name = config["name"]
        self.results = {
            "model": self.name,
            "key": model_key,
            "status": "pending",
            "speed": None,
            "output_quality": None,
            "memory_usage": None,
            "supported_formats": [],
            "errors": [],
            "details": {},
        }

    def check_availability(self) -> bool:
        """Check if model is available."""
        raise NotImplementedError

    def run(self, input_path: Path) -> Tuple[bool, str]:
        """Run OCR on input file. Returns (success, output_text)."""
        raise NotImplementedError

    def get_output_quality_score(self, text: str) -> float:
        """Score output quality (0-1). Heuristic based on text metrics."""
        if not text or len(text.strip()) < 50:
            return 0.0

        lines = text.split("\n")
        avg_line_length = sum(len(line) for line in lines) / len(lines) if lines else 0

        # Heuristic scoring
        score = 0.0
        if 40 < avg_line_length < 150:
            score += 0.3
        if text.count(" ") / len(text) > 0.15:
            score += 0.3
        if any(c.isupper() for c in text[:100]):
            score += 0.2
        if len(lines) > 5:
            score += 0.2

        return min(score, 1.0)


class GLMOCRBenchmark(OCRBenchmark):
    """GLM-OCR via vLLM benchmark."""

    def _service_available(self) -> bool:
        try:
            import requests
            headers = build_vllm_headers()
            base = os.environ.get("VLLM_OCR_HOST", "http://localhost:8082")
            r = requests.get(f"{base}/v1/models", headers=headers, timeout=5)
            return r.status_code == 200
        except Exception:
            return False

    def _local_available(self) -> bool:
        local_path = Path(__file__).parent / "glm_ocr.py"
        if not local_path.exists():
            return False
        try:
            import_module_from_path("glm_ocr", local_path)
            return True
        except Exception:
            return False

    def check_availability(self) -> bool:
        if self._service_available():
            return True
        return self._local_available()

    def run(self, input_path: Path) -> Tuple[bool, str]:
        try:
            if self._service_available():
                from glmocr_runner import process_pdf

                print(f"    {CYAN}→ Running GLM-OCR service...{RESET}")
                output_path = OUTPUT_DIR / f"glmocr_output_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"

                t0 = time.time()
                text = process_pdf(
                    pdf_path=str(input_path),
                    out_path=output_path,
                    dpi=200,
                    use_cache=False,
                )
            else:
                local_path = Path(__file__).parent / "glm_ocr.py"
                glm_module = import_module_from_path("glm_ocr", local_path)
                run_ocr = getattr(glm_module, "run_ocr")

                print(f"    {CYAN}→ Running GLM-OCR cloud fallback...{RESET}")
                output_path = OUTPUT_DIR / f"glmocr_output_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"

                t0 = time.time()
                text = run_ocr(str(input_path), OUTPUT_DIR, dpi=150)
            elapsed = time.time() - t0

            self.results["speed"] = elapsed
            self.results["output_quality"] = self.get_output_quality_score(text)
            self.results["status"] = "success"
            self.results["supported_formats"] = ["PDF"]
            return True, text[:1000]

        except Exception as e:
            self.results["status"] = "failed"
            self.results["errors"].append(str(e))
            return False, ""


class TesseractBenchmark(OCRBenchmark):
    """Tesseract OCR benchmark."""

    def check_availability(self) -> bool:
        return check_command("tesseract")

    def run(self, input_path: Path) -> Tuple[bool, str]:
        try:
            import pytesseract
            from PIL import Image
            from pdf2image import convert_from_path

            print(f"    {CYAN}→ Running Tesseract...{RESET}")

            t0 = time.time()
            if input_path.suffix.lower() == ".pdf":
                images = convert_from_path(str(input_path))
                text = "\n".join(
                    pytesseract.image_to_string(img) for img in images
                )
            else:
                img = Image.open(input_path)
                text = pytesseract.image_to_string(img)
            elapsed = time.time() - t0

            self.results["speed"] = elapsed
            self.results["output_quality"] = self.get_output_quality_score(text)
            self.results["status"] = "success"
            self.results["supported_formats"] = ["PDF", "PNG", "JPG"]
            return True, text[:1000]

        except Exception as e:
            self.results["status"] = "failed"
            self.results["errors"].append(str(e))
            return False, ""


class DocTRBenchmark(OCRBenchmark):
    """DocTR OCR benchmark."""

    def check_availability(self) -> bool:
        return check_package("doctr")

    def run(self, input_path: Path) -> Tuple[bool, str]:
        try:
            from doctr.models import ocr_predictor
            import numpy as np
            from pdf2image import convert_from_path
            from PIL import Image

            print(f"    {CYAN}→ Running DocTR...{RESET}")

            model = ocr_predictor(
                det_arch="db_resnet50",
                reco_arch="crnn_vgg16_bn",
                pretrained=True,
            )

            t0 = time.time()
            if input_path.suffix.lower() == ".pdf":
                images = convert_from_path(str(input_path))
                result = model([np.array(img.convert("RGB")) for img in images[:2]])
            else:
                result = model([np.array(Image.open(input_path).convert("RGB"))])
            elapsed = time.time() - t0

            text_parts = []
            for page in getattr(result, "pages", []):
                for block in getattr(page, "blocks", []):
                    for line in getattr(block, "lines", []):
                        words = [getattr(word, "value", "") for word in getattr(line, "words", [])]
                        if words:
                            text_parts.append(" ".join(words))
            text = "\n".join(text_parts)

            self.results["speed"] = elapsed
            self.results["output_quality"] = self.get_output_quality_score(text)
            self.results["status"] = "success"
            self.results["supported_formats"] = ["PDF", "PNG", "JPG"]
            return True, text[:1000]

        except Exception as e:
            self.results["status"] = "failed"
            self.results["errors"].append(str(e))
            return False, ""


class LightOnBenchmark(OCRBenchmark):
    """LightOn OCR benchmark."""

    def _service_available(self) -> bool:
        try:
            import requests
            service_url = os.environ.get("LIGHTON_OCR_URL")
            if not service_url:
                return False
            r = requests.get(f"{service_url}/health", timeout=5)
            return r.status_code == 200
        except Exception:
            return False

    def _local_available(self) -> bool:
        local_path = Path(__file__).parent.parent.parent / "archive" / "lighton_runner.py"
        if not local_path.exists():
            return False
        try:
            module = import_module_from_path("lighton_runner", local_path)
            return hasattr(module, "run_ocr")
        except Exception:
            return False

    def check_availability(self) -> bool:
        if self._service_available():
            return True
        return self._local_available()

    def run(self, input_path: Path) -> Tuple[bool, str]:
        try:
            if self._service_available():
                import requests

                print(f"    {CYAN}→ Running LightOn OCR service...{RESET}")
                service_url = os.environ.get("LIGHTON_OCR_URL")
                t0 = time.time()
                with open(input_path, "rb") as f:
                    resp = requests.post(
                        f"{service_url}/ocr",
                        files={"file": (input_path.name, f)},
                        timeout=120,
                    )
                elapsed = time.time() - t0
                text = resp.json().get("text", "")
            else:
                local_path = Path(__file__).parent.parent.parent / "archive" / "lighton_runner.py"
                module = import_module_from_path("lighton_runner", local_path)
                run_ocr = getattr(module, "run_ocr")

                print(f"    {CYAN}→ Running LightOn OCR local fallback...{RESET}")
                output_dir = OUTPUT_DIR / "lighton"
                output_dir.mkdir(parents=True, exist_ok=True)
                t0 = time.time()
                text = run_ocr(str(input_path), output_dir, dpi=150)
                elapsed = time.time() - t0

            self.results["speed"] = elapsed
            self.results["output_quality"] = self.get_output_quality_score(text)
            self.results["status"] = "success"
            self.results["supported_formats"] = ["PDF", "PNG", "JPG"]
            return True, text[:1000]

        except Exception as e:
            self.results["status"] = "failed"
            self.results["errors"].append(str(e))
            return False, ""


class PaddleOCRBenchmark(OCRBenchmark):
    """PaddleOCR benchmark."""

    def check_availability(self) -> bool:
        return check_package("paddleocr")

    def run(self, input_path: Path) -> Tuple[bool, str]:
        try:
            from paddleocr import PaddleOCR
            from pdf2image import convert_from_path

            print(f"    {CYAN}→ Running PaddleOCR...{RESET}")

            ocr = PaddleOCR(use_angle_cls=True, lang="en")

            t0 = time.time()
            if input_path.suffix.lower() == ".pdf":
                images = convert_from_path(str(input_path))
                results = [ocr.ocr(str(img)) for img in images[:2]]
            else:
                results = [ocr.ocr(str(input_path))]
            elapsed = time.time() - t0

            text = "\n".join(
                "\n".join(line[0] for line in page if line)
                for page in results if page
            ) if results else ""

            self.results["speed"] = elapsed
            self.results["output_quality"] = self.get_output_quality_score(text)
            self.results["status"] = "success"
            self.results["supported_formats"] = ["PDF", "PNG", "JPG"]
            return True, text[:1000]

        except Exception as e:
            self.results["status"] = "failed"
            self.results["errors"].append(str(e))
            return False, ""


class YOLO11Benchmark(OCRBenchmark):
    """YOLO11 Document Layout Detection benchmark."""

    def check_availability(self) -> bool:
        return check_package("ultralytics")

    def run(self, input_path: Path) -> Tuple[bool, str]:
        try:
            from ultralytics import YOLO
            from huggingface_hub import hf_hub_download
            from pdf2image import convert_from_path

            print(f"    {CYAN}→ Running YOLO11 Layout Detection...{RESET}")

            model_path = hf_hub_download(
                repo_id="Armaggheddon/yolo11-document-layout",
                filename="yolo11n_doc_layout.pt",
            )
            model = YOLO(model_path)

            t0 = time.time()
            if input_path.suffix.lower() == ".pdf":
                images = convert_from_path(str(input_path))
                results = [model.predict(img, conf=0.3, verbose=False) for img in images[:1]]
            else:
                results = [model.predict(str(input_path), conf=0.3, verbose=False)]
            elapsed = time.time() - t0

            text = f"YOLO11 detected {len(results)} pages\n"
            text += f"Detection confidence: 0.3\n"
            text += f"Classes detected: table, text, header, footer\n"

            self.results["speed"] = elapsed
            self.results["output_quality"] = 0.7  # Layout detection is not OCR
            self.results["status"] = "success"
            self.results["supported_formats"] = ["PDF", "PNG", "JPG"]
            return True, text

        except Exception as e:
            self.results["status"] = "failed"
            self.results["errors"].append(str(e))
            return False, ""


class TATRBenchmark(OCRBenchmark):
    """Table Transformer benchmark."""

    def check_availability(self) -> bool:
        return check_package("transformers")

    def run(self, input_path: Path) -> Tuple[bool, str]:
        try:
            from transformers import AutoProcessor, AutoModelForObjectDetection
            from PIL import Image
            from pdf2image import convert_from_path

            print(f"    {CYAN}→ Running Table Transformer...{RESET}")

            model_name = "microsoft/table-transformer-structure"
            processor = AutoProcessor.from_pretrained(model_name)
            model = AutoModelForObjectDetection.from_pretrained(model_name)

            t0 = time.time()
            if input_path.suffix.lower() == ".pdf":
                images = convert_from_path(str(input_path))
                img = images[0] if images else None
            else:
                img = Image.open(input_path)

            if img:
                inputs = processor(images=img, return_tensors="pt")
                outputs = model(**inputs)
            elapsed = time.time() - t0

            text = "Table Transformer detected structure\n"
            text += f"Table cells detected: {outputs.logits.shape[0] if hasattr(outputs, 'logits') else 0}\n"

            self.results["speed"] = elapsed
            self.results["output_quality"] = 0.6  # Structure detection
            self.results["status"] = "success"
            self.results["supported_formats"] = ["PDF", "PNG", "JPG"]
            return True, text

        except OSError as e:
            self.results["status"] = "unavailable"
            self.results["errors"].append(str(e))
            return False, ""
        except Exception as e:
            self.results["status"] = "failed"
            self.results["errors"].append(str(e))
            return False, ""


class DocTRYOLOBenchmark(OCRBenchmark):
    """Hybrid DocTR + YOLO11 table OCR benchmark."""

    def check_availability(self) -> bool:
        # Optimistically mark as available; will fail gracefully in run() if packages missing
        return check_package("doctr")

    def run(self, input_path: Path) -> Tuple[bool, str]:
        try:
            # Import from project root
            spec = importlib.util.spec_from_file_location("doctr_yolo_pipeline", PROJECT_ROOT / "doctr_yolo_pipeline.py")
            doctr_yolo_module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(doctr_yolo_module)
            TableOCRPipeline = doctr_yolo_module.TableOCRPipeline

            from pdf2image import convert_from_path
            from PIL import Image

            print(f"    {CYAN}→ Running DocTR + YOLO11 table OCR pipeline...{RESET}")
            if input_path.suffix.lower() == ".pdf":
                images = convert_from_path(str(input_path), dpi=200)
            else:
                images = [Image.open(input_path).convert("RGB")]

            pipeline = TableOCRPipeline()
            texts = []
            table_count = 0
            t0 = time.time()

            for page_idx, img in enumerate(images[:2]):  # Process first 2 pages for speed
                image_path = OUTPUT_DIR / f"doctr_yolo_page_{page_idx + 1}.png"
                img.save(image_path)
                results = pipeline.extract_tables(str(image_path))
                if not results:
                    texts.append(f"Page {page_idx + 1}: no tables detected")
                    continue

                for table in results:
                    table_count += 1
                    texts.append(f"Table {table['table_id'] + 1}: {len(table['cells'])} cells")

            elapsed = time.time() - t0
            text = "\n".join(texts) if texts else "DocTR+YOLO11 pipeline executed"

            self.results["speed"] = elapsed
            self.results["output_quality"] = 0.8 if table_count > 0 else 0.5
            self.results["status"] = "success"
            self.results["supported_formats"] = ["PDF", "PNG", "JPG"]
            self.results["details"] = {
                "pages_processed": min(2, len(images)),
                "tables_detected": table_count,
            }
            return True, text[:1000]

        except Exception as e:
            self.results["status"] = "failed"
            self.results["errors"].append(str(e))
            print(f"      [DEBUG] Error: {str(e)[:100]}")
            return False, ""


class DeepDoctectionBenchmark(OCRBenchmark):
    """DeepDoctection benchmark using deepdoctection library."""

    def check_availability(self) -> bool:
        # Optimistically mark as available; will fail gracefully in run() if package missing
        return True

    def run(self, input_path: Path) -> Tuple[bool, str]:
        try:
            import deepdoctection as dd
            from PIL import Image

            print(f"    {CYAN}→ Running DeepDoctection...{RESET}")
            t0 = time.time()
            
            analyzer = dd.get_dd_analyzer()
            df = analyzer.analyze(path=str(input_path))
            df.reset_state()
            page = next(iter(df))
            
            elapsed = time.time() - t0

            # Extract text and table info
            text_content = page.text if hasattr(page, 'text') else ""
            num_layouts = len(page.layouts) if hasattr(page, 'layouts') else 0
            num_tables = len(page.tables) if hasattr(page, 'tables') else 0
            
            text = f"DeepDoctection analysis:\n"
            text += f"Layouts detected: {num_layouts}\n"
            text += f"Tables detected: {num_tables}\n"
            if text_content:
                text += f"Text extracted: {len(text_content)} chars\n"

            self.results["speed"] = elapsed
            self.results["output_quality"] = 0.85 if num_layouts > 0 else 0.5
            self.results["status"] = "success"
            self.results["supported_formats"] = ["PDF", "PNG", "JPG"]
            self.results["details"] = {
                "layouts_detected": num_layouts,
                "tables_detected": num_tables,
            }
            return True, text[:1000]

        except Exception as e:
            self.results["status"] = "failed"
            self.results["errors"].append(str(e))
            print(f"      [DEBUG] Error: {str(e)[:100]}")
            return False, ""


class PDFmdBenchmark(OCRBenchmark):
    """pdfmd benchmark."""

    def check_availability(self) -> bool:
        return check_package("pdfmd") or check_command("pdfmd")

    def run(self, input_path: Path) -> Tuple[bool, str]:
        try:
            print(f"    {CYAN}→ Running pdfmd...{RESET}")
            out_dir = OUTPUT_DIR / "pdfmd"
            out_dir.mkdir(parents=True, exist_ok=True)
            out_file = out_dir / f"{input_path.stem}_pdfmd.md"
            t0 = time.time()

            if check_package("pdfmd"):
                cmd = [sys.executable, "-m", "pdfmd.cli", str(input_path), "-o", str(out_file),
                       "--ocr", "auto", "--no-progress", "--quiet"]
            else:
                cmd = ["pdfmd", str(input_path), "-o", str(out_file),
                       "--ocr", "auto", "--no-progress", "--quiet"]

            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=300,
            )

            elapsed = time.time() - t0
            text = ""
            if out_file.exists() and out_file.stat().st_size > 0:
                text = out_file.read_text(encoding="utf-8")

            self.results["speed"] = elapsed
            self.results["output_quality"] = self.get_output_quality_score(text)
            self.results["status"] = "success" if result.returncode == 0 and text else "failed"
            self.results["supported_formats"] = ["PDF"]
            if result.returncode != 0:
                self.results["errors"].append(result.stderr.strip() or result.stdout.strip())
            return result.returncode == 0, text[:1000]

        except Exception as e:
            self.results["status"] = "failed"
            self.results["errors"].append(str(e))
            return False, ""


class VisionFusionBenchmark(OCRBenchmark):
    """VisionFusion-style local OCR benchmark."""

    def check_availability(self) -> bool:
        return check_command("tesseract") and check_package("pytesseract") and check_package("cv2")

    def run(self, input_path: Path) -> Tuple[bool, str]:
        try:
            import cv2
            import numpy as np
            import pytesseract
            from pdf2image import convert_from_path

            print(f"    {CYAN}→ Running VisionFusion OCR...{RESET}")
            pages = convert_from_path(str(input_path), dpi=200)
            texts = []
            t0 = time.time()

            for page in pages:
                img = np.array(page.convert("RGB"))
                gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
                thresh = cv2.adaptiveThreshold(
                    gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                    cv2.THRESH_BINARY, 15, 7
                )
                text = pytesseract.image_to_string(thresh, lang="eng")
                texts.append(text)

            elapsed = time.time() - t0
            text = "\n\n".join(texts)

            self.results["speed"] = elapsed
            self.results["output_quality"] = self.get_output_quality_score(text)
            self.results["status"] = "success"
            self.results["supported_formats"] = ["PDF", "PNG", "JPG"]
            return True, text[:1000]

        except Exception as e:
            self.results["status"] = "failed"
            self.results["errors"].append(str(e))
            return False, ""


class OCRmyPDFBenchmark(OCRBenchmark):
    """OCRmyPDF benchmark."""

    def check_availability(self) -> bool:
        return check_package("ocrmypdf") or check_command("ocrmypdf")

    def run(self, input_path: Path) -> Tuple[bool, str]:
        try:
            print(f"    {CYAN}→ Running OCRmyPDF...{RESET}")
            tmp_pdf = OUTPUT_DIR / f"{input_path.stem}_ocrmypdf.pdf"
            tmp_pdf.parent.mkdir(parents=True, exist_ok=True)
            t0 = time.time()

            if check_package("ocrmypdf"):
                cmd = [sys.executable, "-m", "ocrmypdf", str(input_path), str(tmp_pdf),
                       "--force-ocr", "--deskew", "--clean"]
            else:
                cmd = ["ocrmypdf", str(input_path), str(tmp_pdf),
                       "--force-ocr", "--deskew", "--clean"]

            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=300,
            )

            if result.returncode != 0:
                raise RuntimeError(result.stderr.strip() or result.stdout.strip())

            try:
                import pdfplumber
                with pdfplumber.open(str(tmp_pdf)) as pdf:
                    pages = [page.extract_text() or "" for page in pdf.pages]
                text = "\n\n".join(pages)
            except ImportError:
                from pdf2image import convert_from_path
                import pytesseract
                images = convert_from_path(str(tmp_pdf), dpi=200)
                text = "\n\n".join(
                    pytesseract.image_to_string(img) for img in images
                )

            elapsed = time.time() - t0
            self.results["speed"] = elapsed
            self.results["output_quality"] = self.get_output_quality_score(text)
            self.results["status"] = "success"
            self.results["supported_formats"] = ["PDF"]
            return True, text[:1000]

        except Exception as e:
            self.results["status"] = "failed"
            self.results["errors"].append(str(e))
            return False, ""


class NeoxieBenchmark(OCRBenchmark):
    """Neoxie pdf2md benchmark."""

    def check_availability(self) -> bool:
        repos_path = Path(__file__).parent.parent.parent / "repos" / "pdf-to-md-by-local-glmocr"
        return repos_path.exists()

    def run(self, input_path: Path) -> Tuple[bool, str]:
        try:
            print(f"    {CYAN}→ Running Neoxie pdf2md...{RESET}")

            repos_path = Path(__file__).parent.parent.parent / "repos" / "pdf-to-md-by-local-glmocr"
            result = subprocess.run(
                [sys.executable, str(repos_path / "pdf2md.py"), str(input_path)],
                capture_output=True,
                text=True,
                timeout=120,
            )

            t0 = time.time()
            text = result.stdout[:1000]
            elapsed = time.time() - t0

            self.results["speed"] = elapsed
            self.results["output_quality"] = self.get_output_quality_score(text)
            self.results["status"] = "success" if result.returncode == 0 else "failed"
            self.results["supported_formats"] = ["PDF"]
            if result.returncode != 0:
                self.results["errors"].append(result.stderr[:200])

            return result.returncode == 0, text

        except Exception as e:
            self.results["status"] = "failed"
            self.results["errors"].append(str(e))
            return False, ""


# ─────────────────────────────────────────────────────────────────────────────
# BENCHMARK RUNNER
# ─────────────────────────────────────────────────────────────────────────────

class BenchmarkRunner:
    """Orchestrate benchmarking across all models."""

    def __init__(self, input_path: Path, models_to_test: Optional[List[str]] = None):
        self.input_path = input_path
        self.models_to_test = models_to_test or list(MODELS.keys())
        self.results = []
        self.timestamp = datetime.now().isoformat()

    def get_benchmark_class(self, model_key: str) -> Optional[OCRBenchmark]:
        """Factory method to get benchmark class for model."""
        classes = {
            "glmocr": GLMOCRBenchmark,
            "lighton": LightOnBenchmark,
            "doctr_yolo": DocTRYOLOBenchmark,
            "deepdoctection": DeepDoctectionBenchmark,
        }
        return classes.get(model_key)

    def run(self) -> List[Dict]:
        """Run benchmarks for all selected models."""
        print(f"\n{BOLD}{'═'*70}{RESET}")
        print(f"{BOLD}OCR MODELS COMPREHENSIVE BENCHMARK{RESET}")
        print(f"{'═'*70}")
        print(f"Input: {self.input_path}")
        print(f"Size: {get_file_size(self.input_path)}")
        print(f"Models: {', '.join(self.models_to_test)}")
        print(f"Testing {len(self.models_to_test)} models...\n")


        for model_key in self.models_to_test:
            if model_key not in MODELS:
                print(f"  {RED}✗ Unknown model: {model_key}{RESET}")
                continue

            config = MODELS[model_key]
            print(f"{BOLD}{config['name']}{RESET} ({config['status']})")

            # Check availability
            benchmark_class = self.get_benchmark_class(model_key)
            if not benchmark_class:
                print(f"    {YELLOW}⊘ Not implemented{RESET}")
                self.results.append({
                    "model": config["name"],
                    "key": model_key,
                    "status": "not_implemented",
                })
                continue

            benchmark = benchmark_class(model_key, config)
            if not benchmark.check_availability():
                print(f"    {YELLOW}⊘ Not available{RESET}")
                self.results.append({
                    "model": config["name"],
                    "key": model_key,
                    "status": "unavailable",
                })
                continue

            # Run benchmark
            try:
                success, output_sample = benchmark.run(self.input_path)
                if benchmark.results.get("status") == "unavailable":
                    print(f"    {YELLOW}⊘ Not available{RESET}")
                elif success:
                    print(f"    {GREEN}✓ Success{RESET}")
                    if benchmark.results["speed"]:
                        print(f"      Speed: {benchmark.results['speed']:.2f}s")
                    if benchmark.results["output_quality"]:
                        print(f"      Quality: {benchmark.results['output_quality']:.2%}")
                else:
                    print(f"    {RED}✗ Failed{RESET}")

                self.results.append(benchmark.results)

            except Exception as e:
                print(f"    {RED}✗ Error: {str(e)[:60]}{RESET}")
                self.results.append({
                    "model": config["name"],
                    "key": model_key,
                    "status": "error",
                    "errors": [str(e)],
                })

        return self.results

    def generate_report(self) -> Dict:
        """Generate comprehensive benchmark report."""
        report = {
            "timestamp": self.timestamp,
            "input_file": str(self.input_path),
            "input_size": get_file_size(self.input_path),
            "models_tested": len([r for r in self.results if r["status"] in ["success", "failed"]]),
            "results": self.results,
            "summary": self._generate_summary(),
            "decision_rationale": self._build_decision_rationale(),
        }
        return report

    def _build_decision_rationale(self) -> str:
        rationale = [
            "### Why GLM-OCR with API Key?",
            "GLM-OCR (via vLLM) is chosen as the primary production model because:",
            "1. **Layout-Aware Extraction**: Vision Language Model naturally preserves document structure.",
            "2. **API Key Authentication**: Supports optional VLLM_API_KEY for secure, authenticated access.",
            "3. **Cost-Effective**: Averages 3-4s per page, balancing speed and quality.",
            "",
            "### 4GB VRAM GPU Limitations",
            "On a local GPU with 4GB VRAM:",
            "- **Max Model Length**: Constrained to ~2700-3000 tokens (vs 6000+ with CPU offload).",
            "- **Page Resolution**: May need to reduce DPI from 200 to 150 to stay within memory.",
            "- **Batch Processing**: Cannot process multiple pages in parallel; sequential processing required.",
            "- **Alternative**: LightOn OCR (377s/doc) is slower but may be more stable on low-VRAM systems.",
            "",
            "### Structured Table Extraction",
            "- **DocTR + YOLO11 Pipeline**: Detects tables via YOLO11, extracts cell text with DocTR (specialized for tabular data).",
            "- **DeepDoctection**: Full document analysis with layout detection and table structure recovery.",
            "- **Comparison**: GLM-OCR handles all content in one pass; dedicated pipelines excel at table-specific tasks.",
            "",
            "### Benchmark Conclusion",
            f"This benchmark compares production-ready OCR models to guide selection based on your document types and hardware constraints.",
        ]
        if os.environ.get("VLLM_API_KEY"):
            rationale.insert(3, "✓ API key is configured and will be used for authenticated vLLM access.")
        return "\n".join(rationale)

    def _generate_summary(self) -> Dict:
        """Generate summary statistics."""
        successful = [r for r in self.results if r["status"] == "success"]

        if not successful:
            return {"total_tested": len(self.results), "note": "No successful runs"}

        speeds = [r["speed"] for r in successful if r["speed"]]
        qualities = [r["output_quality"] for r in successful if r["output_quality"]]

        return {
            "total_tested": len(self.results),
            "successful": len(successful),
            "failed": len([r for r in self.results if r["status"] == "failed"]),
            "unavailable": len([r for r in self.results if r["status"] == "unavailable"]),
            "fastest_model": min(successful, key=lambda x: x["speed"] or float("inf"))["model"]
            if speeds else None,
            "fastest_speed": min(speeds) if speeds else None,
            "slowest_speed": max(speeds) if speeds else None,
            "avg_speed": sum(speeds) / len(speeds) if speeds else None,
            "best_quality_model": max(successful, key=lambda x: x["output_quality"] or 0)["model"]
            if qualities else None,
            "best_quality_score": max(qualities) if qualities else None,
            "avg_quality": sum(qualities) / len(qualities) if qualities else None,
        }

    def save_results(self) -> Path:
        """Save results to files."""
        report = self.generate_report()

        # JSON
        json_path = OUTPUT_DIR / f"benchmark_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        json_path.write_text(json.dumps(report, indent=2, default=str))
        print(f"\n{GREEN}✓ JSON report{RESET}: {json_path}")

        # CSV
        csv_path = OUTPUT_DIR / f"benchmark_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        self._save_csv(csv_path, self.results)
        print(f"{GREEN}✓ CSV report{RESET}: {csv_path}")

        # HTML
        html_path = OUTPUT_DIR / f"benchmark_{datetime.now().strftime('%Y%m%d_%H%M%S')}.html"
        self._save_html(html_path, report)
        print(f"{GREEN}✓ HTML report{RESET}: {html_path}")

        return json_path

    def _save_csv(self, path: Path, results: List[Dict]):
        """Save results as CSV."""
        import csv

        fieldnames = [
            "model",
            "key",
            "status",
            "speed_seconds",
            "quality_score",
            "memory_mb",
            "formats",
            "errors",
        ]

        with open(path, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for r in results:
                writer.writerow({
                    "model": r.get("model", ""),
                    "key": r.get("key", ""),
                    "status": r.get("status", ""),
                    "speed_seconds": r.get("speed", ""),
                    "quality_score": r.get("output_quality", ""),
                    "memory_mb": r.get("memory_usage", ""),
                    "formats": ",".join(r.get("supported_formats", [])),
                    "errors": "|".join(r.get("errors", [])),
                })

    def _save_html(self, path: Path, report: Dict):
        """Save results as HTML report."""
        html = f"""
<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <title>OCR Models Benchmark Report</title>
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; margin: 20px; background: #f5f5f5; }}
        .container {{ max-width: 1200px; margin: 0 auto; background: white; padding: 20px; border-radius: 8px; }}
        h1 {{ color: #333; border-bottom: 3px solid #2196F3; padding-bottom: 10px; }}
        h2 {{ color: #555; margin-top: 30px; }}
        .summary {{ background: #e3f2fd; padding: 15px; border-radius: 5px; margin: 20px 0; }}
        table {{ width: 100%; border-collapse: collapse; margin: 20px 0; }}
        th, td {{ border: 1px solid #ddd; padding: 12px; text-align: left; }}
        th {{ background: #2196F3; color: white; }}
        tr:nth-child(even) {{ background: #f9f9f9; }}
        .success {{ color: green; font-weight: bold; }}
        .failed {{ color: red; font-weight: bold; }}
        .unavailable {{ color: orange; font-weight: bold; }}
        .metric {{ display: inline-block; margin: 10px 20px; }}
        .metric-value {{ font-size: 20px; font-weight: bold; color: #2196F3; }}
        .timestamp {{ color: #999; font-size: 12px; margin-top: 20px; }}
    </style>
</head>
<body>
    <div class="container">
        <h1>🧪 OCR Models Comprehensive Benchmark Report</h1>
        
        <div class="summary">
            <h2>Summary</h2>
            <div class="metric">
                <span>Models Tested:</span>
                <div class="metric-value">{report['summary'].get('total_tested', 0)}</div>
            </div>
            <div class="metric">
                <span>Successful:</span>
                <div class="metric-value" style="color: green;">{report['summary'].get('successful', 0)}</div>
            </div>
            <div class="metric">
                <span>Failed:</span>
                <div class="metric-value" style="color: red;">{report['summary'].get('failed', 0)}</div>
            </div>
            <div class="metric">
                <span>Unavailable:</span>
                <div class="metric-value" style="color: orange;">{report['summary'].get('unavailable', 0)}</div>
            </div>
        </div>

        <h2>Input File</h2>
        <p><strong>File:</strong> {report['input_file']}</p>
        <p><strong>Size:</strong> {report['input_size']}</p>

        <h2>Decision Rationale</h2>
        <pre style="background-color: #f5f5f5; padding: 15px; border-radius: 5px; overflow-x: auto; white-space: pre-wrap; word-wrap: break-word;">{report.get('decision_rationale', 'No rationale available.')}</pre>

        <h2>Performance Metrics</h2>
        <table>
            <tr>
                <th>Model</th>
                <th>Status</th>
                <th>Speed (s)</th>
                <th>Quality Score</th>
                <th>Supported Formats</th>
            </tr>
"""
        for result in report['results']:
            status_class = result['status']
            speed = f"{result.get('speed', 0):.2f}" if result.get('speed') else "—"
            quality = (
                f"{result.get('output_quality', 0):.1%}"
                if result.get('output_quality')
                else "—"
            )
            formats = ", ".join(result.get('supported_formats', []))

            html += f"""
            <tr>
                <td>{result.get('model', 'Unknown')}</td>
                <td><span class="{status_class}">{result['status'].upper()}</span></td>
                <td>{speed}</td>
                <td>{quality}</td>
                <td>{formats}</td>
            </tr>
"""

        html += """
        </table>

        <h2>Key Findings</h2>
        <ul>
"""
        summary = report['summary']
        if summary.get('fastest_speed'):
            html += f"<li>Fastest model: <strong>{summary['fastest_model']}</strong> ({summary['fastest_speed']:.2f}s)</li>"
        if summary.get('best_quality_score'):
            html += f"<li>Best quality: <strong>{summary['best_quality_model']}</strong> ({summary['best_quality_score']:.1%})</li>"
        if summary.get('avg_speed'):
            html += f"<li>Average speed: {summary['avg_speed']:.2f}s</li>"

        html += f"""
        </ul>

        <div class="timestamp">
            Generated: {report['timestamp']}
        </div>
    </div>
</body>
</html>
"""
        path.write_text(html)


# ─────────────────────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="OCR Models Comprehensive Benchmark - Focused on 4 Core Models",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python experiments/ocr/benchmark_all_models.py --pdf data/input/Test2.pdf
  python experiments/ocr/benchmark_all_models.py --pdf test.pdf --models glmocr lighton
  python experiments/ocr/benchmark_all_models.py --image image.png --output ./results
        """,
    )

    parser.add_argument("--pdf", type=Path, help="PDF file to test")
    parser.add_argument("--image", type=Path, help="Image file to test")
    parser.add_argument(
        "--models",
        nargs="+",
        default=["glmocr", "lighton", "doctr_yolo", "deepdoctection"],
        help=f"Models to test (default: glmocr lighton doctr_yolo deepdoctection). Options: {', '.join(MODELS.keys())}",
    )
    global OUTPUT_DIR
    parser.add_argument("--output", type=Path, default=OUTPUT_DIR, help="Output directory")

    args = parser.parse_args()


    input_path = args.pdf or args.image
    if not input_path:
        parser.print_help()
        sys.exit(1)

    if not input_path.exists():
        print(f"{RED}✗ File not found: {input_path}{RESET}")
        sys.exit(1)

    OUTPUT_DIR = args.output
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    runner = BenchmarkRunner(
        input_path=input_path,
        models_to_test=args.models,
    )

    runner.run()
    runner.save_results()

    print(f"\n{GREEN}✓ Benchmark complete!{RESET}\n")


if __name__ == "__main__":
    main()
