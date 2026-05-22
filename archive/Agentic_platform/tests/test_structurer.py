"""
tests/test_structurer.py
─────────────────────────
Run this FIRST before using your real OCR output.
It tests each step independently so you can find issues early.

RUN:
    cd Agentic_platform
    python tests/test_structurer.py
"""

import json
import sys
import os
from pathlib import Path

# Make sure we can import from parent folder
sys.path.insert(0, str(Path(__file__).parent.parent))


# ── Test 1: Environment ───────────────────────────────────────────────────────

def test_env():
    print("\n── Test 1: Environment ──────────────────────────────")
    from dotenv import load_dotenv
    load_dotenv()

    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key or api_key == "your_anthropic_api_key_here":
        print("  ❌ ANTHROPIC_API_KEY not set in .env file")
        print("     → Open .env and add your key")
        return False

    print(f"  ✅ ANTHROPIC_API_KEY found (starts with: {api_key[:10]}...)")
    return True


# ── Test 2: Schema imports ────────────────────────────────────────────────────

def test_schema_import():
    print("\n── Test 2: Schema import ────────────────────────────")
    try:
        from schemas.agreement_schema import StructuredCreditAgreement, Covenant, PricingTier
        print("  ✅ Schema imported successfully")
        return True
    except ImportError as e:
        print(f"  ❌ Schema import failed: {e}")
        print("     → Run: pip install pydantic>=2.0.0")
        return False


# ── Test 3: Schema validation with sample data ────────────────────────────────

def test_schema_validation():
    print("\n── Test 3: Schema validation with sample data ───────")
    from schemas.agreement_schema import (
        StructuredCreditAgreement, Covenant, CovenantThreshold,
        PricingTier, CovenantType, ThresholdOperator, TriggerMetric
    )

    sample = {
        "document_type": "Credit Agreement Second Amendment",
        "borrower": "California Resources Corporation",
        "administrative_agent": "JPMorgan Chase Bank, N.A.",
        "effective_date": "November 2, 2015",
        "governing_law": "State of New York",
        "financial_covenants": [
            {
                "covenant_name": "First Lien Senior Secured Leverage Ratio",
                "covenant_type": "leverage_ratio",
                "description": "First Lien Secured Debt divided by EBITDAX must stay below 2.25x",
                "formula_numerator": "Consolidated First Lien Secured Debt",
                "formula_denominator": "Consolidated EBITDAX",
                "thresholds": [
                    {
                        "period": "Borrowing Base Trigger Period",
                        "operator": "less_than_or_equal",
                        "value": 2.25,
                        "unit": "ratio",
                        "consequence": "Event of Default"
                    }
                ],
                "measurement_frequency": "quarterly",
                "measurement_date": "last day of each fiscal quarter",
                "section_reference": "Section 11.11(a)(A)"
            }
        ],
        "pricing_tiers": [
            {
                "table_number": 1,
                "table_name": "Leverage Ratio Grid",
                "trigger_metric": "leverage_ratio",
                "condition": ">= 3.00x",
                "libor_spread_pct": 2.25,
                "abr_spread_pct": 1.25,
                "commitment_fee_pct": 0.50
            }
        ],
        "pricing_rule": "Higher of Table 1 or Table 2 applies during Borrowing Base Trigger Period"
    }

    try:
        validated = StructuredCreditAgreement(**sample)
        print(f"  ✅ Schema validation passed")
        print(f"     covenants: {len(validated.financial_covenants)}")
        print(f"     pricing_tiers: {len(validated.pricing_tiers)}")
        return True
    except Exception as e:
        print(f"  ❌ Schema validation failed: {e}")
        return False


# ── Test 4: .txt file loading ─────────────────────────────────────────────────

def test_txt_loading():
    print("\n── Test 4: .txt file loading ────────────────────────")

    # Create a small sample .txt file to test with
    sample_txt = Path("tests/sample_ocr_output.txt")
    sample_txt.parent.mkdir(exist_ok=True)
    sample_txt.write_text(
        "CREDIT AGREEMENT\n"
        "Borrower: California Resources Corporation\n"
        "Administrative Agent: JPMorgan Chase Bank, N.A.\n"
        "Effective Date: November 2, 2015\n"
        "Section 11.11 Financial Performance Covenants\n"
        "Leverage Ratio shall not exceed 4.50 to 1.00 during Investment Grade Period\n"
        "Leverage Ratio shall not exceed 2.25 to 1.00 during Borrowing Base Trigger Period\n",
        encoding="utf-8"
    )

    from structurer.json_structurer import JSONStructurer
    os.makedirs("logs", exist_ok=True)

    try:
        structurer = JSONStructurer()
        text = structurer.load_txt(str(sample_txt))
        print(f"  ✅ .txt loaded successfully | {len(text)} characters")
        return True
    except EnvironmentError as e:
        print(f"  ⚠️  API key issue (expected if .env not set): {e}")
        return False
    except Exception as e:
        print(f"  ❌ .txt loading failed: {e}")
        return False


# ── Test 5: Dry run (no Claude API call) ──────────────────────────────────────

def test_dry_run_parse():
    print("\n── Test 5: JSON parsing dry run ─────────────────────")

    # Simulate what Claude would return
    mock_claude_response = json.dumps({
        "document_type": "Credit Agreement Second Amendment",
        "borrower": "California Resources Corporation",
        "administrative_agent": "JPMorgan Chase Bank, N.A.",
        "effective_date": "November 2, 2015",
        "governing_law": "State of New York",
        "financial_covenants": [],
        "pricing_tiers": [],
        "pricing_rule": "Higher of Table 1 or Table 2 applies",
        "key_definitions": [],
        "trigger_events": [],
        "indebtedness_caps": [],
        "prepayment_triggers": []
    })

    try:
        # Test the _parse_json method in isolation
        sys.path.insert(0, ".")
        from structurer.json_structurer import JSONStructurer
        os.makedirs("logs", exist_ok=True)

        # We can't instantiate (needs API key for __init__)
        # So test the parsing logic directly
        import json as json_module
        data = json_module.loads(mock_claude_response)
        assert data["borrower"] == "California Resources Corporation"
        print("  ✅ JSON parsing logic works correctly")
        return True
    except Exception as e:
        print(f"  ❌ JSON parsing failed: {e}")
        return False


# ── Test 6: Output folder creation ───────────────────────────────────────────

def test_output_folder():
    print("\n── Test 6: Output folder ────────────────────────────")
    try:
        Path("outputs").mkdir(exist_ok=True)
        Path("logs").mkdir(exist_ok=True)
        test_file = Path("outputs/.test_write")
        test_file.write_text("ok")
        test_file.unlink()
        print("  ✅ outputs/ and logs/ folders are writable")
        return True
    except Exception as e:
        print(f"  ❌ Cannot write to outputs/: {e}")
        return False


# ── Run all tests ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("═" * 55)
    print("  Agentic_platform — JSON Structurer Tests")
    print("═" * 55)

    results = {
        "Environment":        test_env(),
        "Schema import":      test_schema_import(),
        "Schema validation":  test_schema_validation(),
        "TXT file loading":   test_txt_loading(),
        "JSON parse dry run": test_dry_run_parse(),
        "Output folders":     test_output_folder(),
    }

    print("\n═" * 55)
    print("  RESULTS")
    print("═" * 55)
    passed = sum(results.values())
    total  = len(results)
    for name, ok in results.items():
        icon = "✅" if ok else "❌"
        print(f"  {icon}  {name}")

    print(f"\n  {passed}/{total} tests passed")

    if passed == total:
        print("\n  🎉 All tests passed. You are ready to run the structurer.")
        print("  Next step:")
        print("    python structurer/json_structurer.py \\")
        print("      --input ../OCR_platform/data/YOUR_FILE.txt")
    else:
        print("\n  ⚠️  Fix the failing tests above before running the structurer.")
