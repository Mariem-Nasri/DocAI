"""
extractor/orchestrator.py
──────────────────────────
Wires together the three agents: Router → Table → Validation.
Called by run_pipeline.py.
"""

import time
from llm_client import OllamaClient
from agents import router_agent, table_agent, validation_agent


def extract(ocr_text: str, keys: list[dict], client: OllamaClient) -> list[dict]:
    """
    Run the full multi-agent extraction pipeline.

    Args:
        ocr_text : Full OCR text of the document
        keys     : List of {keyName, keyNameDescription, ...}
        client   : Initialized OllamaClient (Groq backend)
    Returns:
        List of result dicts with value, score, reason, _debug
    """

    # ── Agent 1: Router ───────────────────────────────────────────────────────
    print("\n  [1/3] Router Agent — mapping keys to pages...")
    routing_map  = router_agent.run(ocr_text, keys, client)
    route_by_key = {r["keyName"]: r for r in routing_map}

    for r in routing_map:
        print(f"    {r['keyName'][:50]:51s} page={r.get('page')}  section={str(r.get('section',''))[:30]!r}")

    results = []

    for key_def in keys:
        key_name = key_def["keyName"]
        key_desc = key_def.get("keyNameDescription", "")
        route    = route_by_key.get(key_name, {})
        page     = route.get("page")
        section  = route.get("section")
        alias    = route.get("alias")

        print(f"\n  KEY : {key_name}")

        # ── Agent 2: Table Specialist ──────────────────────────────────────────
        print("  [2/3] Table Specialist...", end=" ", flush=True)
        extracted = table_agent.run(
            ocr_text=ocr_text,
            key_name=key_name,
            key_description=key_desc,
            page=page,
            section=section,
            alias=alias,
            client=client,
        )
        print(f"raw={extracted.get('raw_cell')!r}  row={extracted.get('row_label')!r}  col={extracted.get('column_label')!r}")

        # ── Agent 3: Validation ────────────────────────────────────────────────
        print("  [3/3] Validation...", end=" ", flush=True)
        validated = validation_agent.run(
            key_name=key_name,
            extracted=extracted,
            ocr_text=ocr_text,
            page=page,
            client=client,
        )
        score = validated.get("score", 0)
        flag  = "✓" if score >= 0.6 else "⚠"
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

        time.sleep(0.3)  # respect Groq rate limits

    return results
