#!/usr/bin/env python3
"""
run_pipeline.py
═══════════════
Full end-to-end pipeline:
  Step 1 → OCR Engine        : PDF → full_report.txt
  Step 2 → Multi-Agent       : full_report.txt + keys.json → results.json

Usage:
    python run_pipeline.py --pdf my_agreement.pdf --keys inputs/keys.json
    python run_pipeline.py --ocr inputs/full_report.txt --keys inputs/keys.json  # skip OCR
    python run_pipeline.py --help
"""

import sys
import os
import argparse
import json
import time
from pathlib import Path
from datetime import datetime

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from orchestrator import extract
from llm_client import OllamaClient, is_api_key_set


# ── colour helpers ────────────────────────────────────────────────────────────
GREEN  = "\033[92m"
YELLOW = "\033[93m"
RED    = "\033[91m"
BLUE   = "\033[94m"
BOLD   = "\033[1m"
RESET  = "\033[0m"

def banner(msg): print(f"\n{BOLD}{BLUE}{'═'*62}\n  {msg}\n{'═'*62}{RESET}")
def ok(msg):     print(f"  {GREEN}✓{RESET} {msg}")
def warn(msg):   print(f"  {YELLOW}⚠{RESET}  {msg}")
def err(msg):    print(f"  {RED}✗{RESET} {msg}")


# ── Step 1: OCR ───────────────────────────────────────────────────────────────

def run_ocr(pdf_path: Path, output_dir: Path) -> Path:
    banner("STEP 1 / 2 — OCR Engine")

    out_txt = output_dir / f"{pdf_path.stem}_full_report.txt"

    try:
        from ocr_engine.analyzer import analyze_document
        print(f"  Processing: {pdf_path.name}")
        analyze_document(str(pdf_path), str(out_txt))
        ok(f"OCR complete → {out_txt}")
        return out_txt

    except ImportError:
        warn("deepdoctection not installed — trying pdfplumber fallback...")
        return _fallback_ocr(pdf_path, out_txt)


def _fallback_ocr(pdf_path: Path, out_txt: Path) -> Path:
    try:
        import pdfplumber
        text_pages = []
        with pdfplumber.open(str(pdf_path)) as pdf:
            for i, page in enumerate(pdf.pages, 1):
                text = page.extract_text() or ""
                text_pages.append(f"--- Page {i} ---\n{text}")
        out_txt.write_text("\n\n".join(text_pages), encoding="utf-8")
        ok(f"Fallback OCR complete → {out_txt}")
        return out_txt
    except ImportError:
        err("No OCR engine available. Install pdfplumber:  pip install pdfplumber")
        err("Or provide --ocr directly to skip OCR step.")
        sys.exit(1)


# ── Step 2: Extraction ────────────────────────────────────────────────────────

def run_extraction(ocr_path: Path, keys_path: Path, output_dir: Path, model: str) -> Path:
    banner("STEP 2 / 2 — Multi-Agent Extractor")

    if not is_api_key_set():
        err("GROQ_API_KEY not set.")
        print("""
  Get your free key at: https://console.groq.com
  Then run:
    export GROQ_API_KEY='gsk_...'
        """)
        sys.exit(1)

    client   = OllamaClient(model=model)
    ocr_text = ocr_path.read_text(encoding="utf-8")
    keys     = json.loads(keys_path.read_text(encoding="utf-8"))

    if isinstance(keys, dict) and "keys" in keys:
        keys = keys["keys"]

    ok(f"OCR text loaded  : {len(ocr_text):,} characters")
    ok(f"Keys to extract  : {len(keys)}")
    ok(f"Model            : {model}")

    start   = time.time()
    results = extract(ocr_text, keys, client)
    elapsed = time.time() - start

    # Save results
    timestamp  = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_json   = output_dir / f"results_{timestamp}.json"
    latest     = output_dir / "results_latest.json"

    out_json.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    latest.write_text(json.dumps(results, indent=2, ensure_ascii=False),   encoding="utf-8")

    # Summary
    banner("RESULTS SUMMARY")
    passed = [r for r in results if (r.get("score") or 0) >= 0.6]
    failed = [r for r in results if (r.get("score") or 0) <  0.6]

    for r in results:
        score = r.get("score") or 0
        flag  = f"{GREEN}✓{RESET}" if score >= 0.6 else f"{RED}⚠{RESET}"
        print(f"  {flag}  {r['keyName'][:48]:49s} "
              f"value={str(r.get('value',''))[:18]:19s} "
              f"score={score}")

    print(f"\n  {GREEN}{len(passed)}/{len(results)} extracted successfully{RESET}  "
          f"({elapsed:.1f}s total)")
    print(f"\n  Saved to: {out_json}")
    print(f"  Latest  : {latest}\n")

    return out_json


# ── CLI ───────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Financial Document Extraction Pipeline",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Full pipeline: PDF → OCR → extraction
  python run_pipeline.py --pdf agreements/loan.pdf --keys inputs/keys.json

  # Skip OCR (you already have the text file)
  python run_pipeline.py --ocr inputs/full_report.txt --keys inputs/keys.json

  # Use a specific model
  python run_pipeline.py --ocr inputs/full_report.txt --keys inputs/keys.json --model mixtral-8x7b-32768
        """
    )
    parser.add_argument("--pdf",   help="Path to input PDF file")
    parser.add_argument("--ocr",   help="Path to existing OCR text file (skips OCR step)")
    parser.add_argument("--keys",  required=True, help="Path to keys JSON file")
    parser.add_argument("--out",   default="outputs", help="Output directory (default: outputs/)")
    parser.add_argument("--model", default="llama-3.3-70b-versatile",
                        help="Groq model to use (default: llama-3.3-70b-versatile)")
    args = parser.parse_args()

    if not args.pdf and not args.ocr:
        err("Provide either --pdf or --ocr")
        parser.print_help()
        sys.exit(1)

    output_dir = Path(args.out)
    output_dir.mkdir(parents=True, exist_ok=True)

    keys_path = Path(args.keys)
    if not keys_path.exists():
        err(f"Keys file not found: {keys_path}")
        sys.exit(1)

    # Step 1: OCR (optional)
    if args.ocr:
        ocr_path = Path(args.ocr)
        if not ocr_path.exists():
            err(f"OCR file not found: {ocr_path}")
            sys.exit(1)
        banner("STEP 1 / 2 — OCR Engine")
        ok(f"Skipping OCR — using existing file: {ocr_path}")
    else:
        pdf_path = Path(args.pdf)
        if not pdf_path.exists():
            err(f"PDF not found: {pdf_path}")
            sys.exit(1)
        ocr_path = run_ocr(pdf_path, output_dir)

    # Step 2: Extraction
    run_extraction(ocr_path, keys_path, output_dir, args.model)


if __name__ == "__main__":
    main()
