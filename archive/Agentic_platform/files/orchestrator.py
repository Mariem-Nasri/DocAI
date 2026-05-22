import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

"""
orchestrator.py
════════════════
Financial Document Multi-Agent Extractor — Local Edition
Runs entirely offline on your RTX 2050 via Ollama. No API key required.

Usage:
    python orchestrator.py --ocr full_report.txt --keys keys.json
    python orchestrator.py --ocr full_report.txt --keys keys.json --model phi3.5:mini-instruct
"""

import argparse
import json
import sys
import time
from pathlib import Path

# Local modules
from llm_client import OllamaClient, is_ollama_running, pick_best_available_model, list_local_models

# Agent modules
import agents.router_agent     as router_agent
import agents.table_agent      as table_agent
import agents.validation_agent as validation_agent


# ── startup checks ────────────────────────────────────────────────────────────

def check_ollama(model: str) -> OllamaClient:
    print("Checking Ollama…")

    if not is_ollama_running():
        print("""
  ✗ Ollama is not running.

  Fix:
    1. Install Ollama from https://ollama.com/download
    2. Run:  ollama serve
    3. Pull a model:
         ollama pull qwen2.5:7b-instruct-q4_K_M   ← best for RTX 2050
         ollama pull phi3.5:mini-instruct          ← safe fallback (2.2 GB)
""")
        sys.exit(1)

    available = list_local_models()
    if not available:
        print("""
  ✗ No models installed in Ollama.

  Pull a model first:
    ollama pull qwen2.5:7b-instruct-q4_K_M
""")
        sys.exit(1)

    # Auto-select if user didn't specify
    if model == "auto":
        model = pick_best_available_model()

    print(f"  ✓ Ollama running  |  model = {model}")
    print(f"  Available locally: {', '.join(available)}")
    return OllamaClient(model=model)


# ── core pipeline ─────────────────────────────────────────────────────────────

def extract(ocr_text: str, keys: list[dict], client: OllamaClient) -> list[dict]:

    print("\n" + "═" * 62)
    print("  STEP 1 / 3 — Router Agent  (mapping keys → pages)")
    print("═" * 62)
    routing_map = router_agent.run(ocr_text, keys, client)
    for r in routing_map:
        print(f"  {r['keyName'][:52]:53s} page={r.get('page')}  section={r.get('section')!r}")

    route_by_key = {r["keyName"]: r for r in routing_map}
    results: list[dict] = []

    for key_def in keys:
        key_name = key_def["keyName"]
        key_desc = key_def.get("keyNameDescription", "")
        route    = route_by_key.get(key_name, {})
        page     = route.get("page")
        section  = route.get("section")
        alias    = route.get("alias")

        print(f"\n  KEY  : {key_name}")
        print(f"  Route: page={page}  section={section!r}  alias={alias!r}")

        # ── Step 2 ────────────────────────────────────────────────────────────
        print("  [2/3] Table Specialist Agent…", end=" ", flush=True)
        extracted = table_agent.run(
            ocr_text=ocr_text,
            key_name=key_name,
            key_description=key_desc,
            page=page,
            section=section,
            alias=alias,
            client=client,
        )
        print(f"raw={extracted.get('raw_cell')!r}  "
              f"row={extracted.get('row_label')!r}  "
              f"col={extracted.get('column_label')!r}")

        # ── Step 3 ────────────────────────────────────────────────────────────
        print("  [3/3] Validation & Scoring Agent…", end=" ", flush=True)
        validated = validation_agent.run(
            key_name=key_name,
            extracted=extracted,
            ocr_text=ocr_text,
            page=page,
            client=client,
        )
        score  = validated.get("score", 0)
        flag   = "✓" if score >= 0.6 else "⚠"
        print(f"{flag} value={validated.get('value')!r}  score={score}  {validated.get('reason','')}")

        results.append({
            "keyName":            key_name,
            "keyNameDescription": key_desc,
            "page":               page,
            "value":              validated.get("value"),
            "score":              validated.get("score"),
            "reason":             validated.get("reason"),
            "_debug": {
                "section":      section,
                "alias":        alias,
                "row_label":    extracted.get("row_label"),
                "column_label": extracted.get("column_label"),
                "raw_cell":     extracted.get("raw_cell"),
            }
        })

        time.sleep(0.2)   # small pause between keys

    return results


# ── CLI ───────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Local multi-agent financial JSON extractor (Ollama, no API key)"
    )
    parser.add_argument("--ocr",   required=True, help="Path to full_report.txt")
    parser.add_argument("--keys",  required=True, help="Path to keys JSON file")
    parser.add_argument("--out",   default="results.json", help="Output JSON path")
    parser.add_argument("--model", default="auto",
                        help="Ollama model name (default: auto-detect best available)")
    args = parser.parse_args()

    client = check_ollama(args.model)

    ocr_text = Path(args.ocr).read_text(encoding="utf-8")
    raw_keys = json.loads(Path(args.keys).read_text(encoding="utf-8"))
    if isinstance(raw_keys, dict) and "keys" in raw_keys:
        raw_keys = raw_keys["keys"]

    results = extract(ocr_text, raw_keys, client)

    out_path = Path(args.out)
    out_path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"\n{'═' * 62}")
    print(f"  ✓ Saved {len(results)} results → {out_path}")
    print()
    for r in results:
        flag = "✓" if (r["score"] or 0) >= 0.6 else "⚠"
        print(f"  {flag}  {r['keyName'][:48]:49s} value={str(r['value'])[:15]:16s} score={r['score']}")
    print("═" * 62)


if __name__ == "__main__":
    main()
