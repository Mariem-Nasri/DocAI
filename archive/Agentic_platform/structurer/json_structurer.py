"""
json_structurer.py
──────────────────
Reads the plain .txt file produced by OCR_platform/data/
and converts it into a structured JSON file that all agents will consume.

USAGE:
    python structurer/json_structurer.py --input ../OCR_platform/data/your_file.txt

OUTPUT:
    Agentic_platform/outputs/structured_agreement.json
"""

import anthropic
import json
import os
import argparse
import logging
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv

from schemas.agreement_schema import StructuredCreditAgreement

# ── Setup ────────────────────────────────────────────────────────────────────
load_dotenv()
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("logs/structurer.log")
    ]
)
logger = logging.getLogger(__name__)


# ── Prompts ──────────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are a specialized financial legal document parser with deep expertise 
in credit agreements, loan documentation, and banking law.

Your ONLY job is to extract financial terms, covenants, pricing grids, 
definitions, and key provisions from credit agreement text and return 
them as a precise, complete JSON object.

STRICT RULES:
1. Return ONLY valid JSON — absolutely no markdown, no backticks, no explanation text
2. Extract EVERY financial covenant with exact threshold values as numbers
3. Capture ALL rows of ALL pricing grids exactly as written
4. Always include exact section references (e.g. "Section 11.11(a)")
5. If a value cannot be determined from the text, use null — NEVER guess or invent
6. Preserve exact dollar amounts as numbers (e.g. 3000000000, not "3 billion")
7. Preserve exact percentage values as numbers (e.g. 2.25, not "2.25%")
8. Capture BOTH Investment Grade Period AND Borrowing Base Trigger Period variants of each covenant
9. If the document is an amendment, still extract the final amended values
"""

USER_PROMPT_TEMPLATE = """Extract and structure ALL financial information from the credit agreement 
text below. Return a single valid JSON object matching this exact schema.

SCHEMA:
{{
  "document_type": "string (e.g. 'Credit Agreement Second Amendment')",
  "borrower": "string",
  "administrative_agent": "string",
  "effective_date": "string",
  "governing_law": "string",
  "original_agreement_date": "string or null",

  "parties": [
    {{
      "role": "string (borrower | admin_agent | syndication_agent | lender | letter_of_credit_issuer | swingline_lender)",
      "name": "string",
      "additional_roles": ["string"]
    }}
  ],

  "financial_covenants": [
    {{
      "covenant_name": "string",
      "covenant_type": "string (leverage_ratio | interest_coverage | asset_coverage | liquidity | cash_balance | restricted_payments | indebtedness_cap | other)",
      "description": "string (plain English explanation)",
      "formula_numerator": "string or null",
      "formula_denominator": "string or null",
      "thresholds": [
        {{
          "period": "string (e.g. 'Investment Grade Period' or 'Borrowing Base Trigger Period')",
          "operator": "string (less_than_or_equal | greater_than_or_equal | less_than | greater_than | equal)",
          "value": "number",
          "unit": "string (ratio | dollars | percent)",
          "consequence": "string or null"
        }}
      ],
      "measurement_frequency": "string (e.g. 'quarterly')",
      "measurement_date": "string (e.g. 'last day of each fiscal quarter')",
      "section_reference": "string",
      "cure_period_days": "number or null",
      "notes": "string or null"
    }}
  ],

  "pricing_tiers": [
    {{
      "table_number": "number (1 or 2)",
      "table_name": "string (e.g. 'Leverage Ratio Grid' or 'Borrowing Base Utilization Grid')",
      "trigger_metric": "string (leverage_ratio | bb_utilization)",
      "condition": "string (e.g. '>= 3.00x' or '>= 90%')",
      "libor_spread_pct": "number",
      "abr_spread_pct": "number",
      "commitment_fee_pct": "number"
    }}
  ],

  "pricing_rule": "string (describes which table takes priority and when)",

  "borrowing_base": {{
    "amount_dollars": "number",
    "effective_date": "string",
    "next_redetermination_date": "string or null",
    "redetermination_schedule": "string",
    "advance_rates": {{
      "proved_developed_producing_pct": "number",
      "proved_non_producing_pct": "number",
      "proved_undeveloped_pct": "number",
      "hedge_agreements_pct": "number or null"
    }}
  }},

  "key_definitions": [
    {{
      "term": "string",
      "definition": "string (concise, from the document)",
      "section_reference": "string",
      "related_terms": ["string"]
    }}
  ],

  "trigger_events": [
    {{
      "event_name": "string",
      "trigger_conditions": ["string"],
      "consequences": ["string"],
      "reversal_conditions": ["string"]
    }}
  ],

  "indebtedness_caps": [
    {{
      "category": "string",
      "max_amount_dollars": "number or null",
      "max_amount_description": "string or null",
      "conditions": ["string"],
      "section_reference": "string"
    }}
  ],

  "prepayment_triggers": [
    {{
      "trigger_event": "string",
      "prepayment_amount_formula": "string",
      "applies_to_loan_type": "string",
      "section_reference": "string"
    }}
  ],

  "collateral_requirements": {{
    "trigger_period_only": "boolean",
    "equity_pledge_domestic_pct": "number or null",
    "equity_pledge_foreign_pct": "number or null",
    "oil_gas_pv9_coverage_min_pct": "number or null",
    "oil_gas_pv9_coverage_max_pct": "number or null",
    "notes": "string or null"
  }},

  "intercreditor_summary": {{
    "standstill_period_days": "number or null",
    "payment_waterfall": ["string (ordered list, first paid first)"],
    "second_lien_cap_dollars": "number or null",
    "purchase_option_exists": "boolean",
    "dip_financing_limit_dollars": "number or null"
  }},

  "key_dates": {{
    "amendment_effective_date": "string or null",
    "maturity_date": "string or null",
    "first_redetermination_date": "string or null",
    "next_scheduled_redetermination": "string or null"
  }},

  "liquidity_thresholds": [
    {{
      "threshold_dollars": "number",
      "applies_when": "string",
      "section_reference": "string"
    }}
  ]
}}

─────────────────────────────────────────────
CREDIT AGREEMENT TEXT:
─────────────────────────────────────────────
{text}
"""


# ── Core Class ───────────────────────────────────────────────────────────────

class JSONStructurer:
    """
    Reads a plain .txt file from OCR_platform/data/
    and produces a validated structured JSON file.
    """

    def __init__(self):
        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise EnvironmentError(
                "ANTHROPIC_API_KEY not found. "
                "Make sure it is set in your .env file."
            )
        self.client = anthropic.Anthropic(api_key=api_key)
        self.model  = os.getenv("MODEL", "claude-sonnet-4-20250514")
        logger.info(f"JSONStructurer initialized | model: {self.model}")


    # ── Step 1: Load the .txt file ────────────────────────────────────────────

    def load_txt(self, txt_path: str) -> str:
        """
        Reads the plain .txt file that OCR_platform drops into data/
        Returns the raw text string.
        """
        path = Path(txt_path)
        if not path.exists():
            raise FileNotFoundError(f"OCR output file not found: {txt_path}")
        if path.suffix.lower() != ".txt":
            raise ValueError(f"Expected a .txt file, got: {path.suffix}")

        with open(path, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()

        char_count = len(text)
        logger.info(f"Loaded OCR output: {path.name} | {char_count:,} characters")

        if char_count < 500:
            logger.warning(
                f"Very short text ({char_count} chars). "
                "OCR may have failed or file may be empty."
            )

        return text


    # ── Step 2: Chunk if needed ────────────────────────────────────────────────

    def _prepare_text(self, raw_text: str, max_chars: int = 170_000) -> str:
        """
        Claude's context window can handle ~200K tokens.
        For a 97-page credit agreement this usually fits in one call.
        If text is longer, we truncate and log a warning.
        """
        if len(raw_text) <= max_chars:
            return raw_text

        logger.warning(
            f"Text length {len(raw_text):,} exceeds {max_chars:,} chars. "
            f"Truncating to first {max_chars:,} chars. "
            "For very long documents, consider splitting by section."
        )
        return raw_text[:max_chars]


    # ── Step 3: Call Claude ────────────────────────────────────────────────────

    def _call_claude(self, text: str) -> str:
        """
        Sends the credit agreement text to Claude and gets raw JSON back.
        """
        user_message = USER_PROMPT_TEMPLATE.format(text=text)

        logger.info("Sending to Claude API for JSON extraction...")
        logger.info(f"Prompt length: {len(user_message):,} characters")

        response = self.client.messages.create(
            model      = self.model,
            max_tokens = 8096,
            system     = SYSTEM_PROMPT,
            messages   = [{"role": "user", "content": user_message}]
        )

        raw = response.content[0].text
        logger.info(
            f"Claude responded | "
            f"input_tokens: {response.usage.input_tokens} | "
            f"output_tokens: {response.usage.output_tokens}"
        )
        return raw


    # ── Step 4: Clean and parse JSON ──────────────────────────────────────────

    def _parse_json(self, raw: str) -> dict:
        """
        Cleans Claude's response and parses it to a Python dict.
        Handles edge cases where Claude accidentally adds markdown.
        """
        cleaned = raw.strip()

        # Strip accidental markdown code fences
        if cleaned.startswith("```"):
            lines   = cleaned.split("\n")
            lines   = [l for l in lines if not l.strip().startswith("```")]
            cleaned = "\n".join(lines)

        # Strip any leading label like "json" or "JSON:"
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].strip()

        try:
            data = json.loads(cleaned)
            logger.info("JSON parsed successfully")
            return data
        except json.JSONDecodeError as e:
            logger.error(f"JSON parse error: {e}")
            logger.error(f"Problematic output (first 500 chars): {cleaned[:500]}")
            raise ValueError(
                f"Claude returned invalid JSON: {e}\n"
                "Check logs/structurer.log for the full output."
            )


    # ── Step 5: Validate against schema ───────────────────────────────────────

    def _validate(self, data: dict) -> StructuredCreditAgreement:
        """
        Validates the parsed JSON against our Pydantic schema.
        Logs warnings for missing optional fields.
        """
        try:
            validated = StructuredCreditAgreement(**data)
            logger.info(
                f"Validation passed | "
                f"covenants: {len(validated.financial_covenants)} | "
                f"pricing_tiers: {len(validated.pricing_tiers)} | "
                f"definitions: {len(validated.key_definitions)}"
            )
            return validated
        except Exception as e:
            logger.warning(f"Schema validation warning: {e}")
            logger.warning("Continuing with unvalidated data — check outputs carefully.")
            return data  # return raw dict if validation fails


    # ── Step 6: Save output ───────────────────────────────────────────────────

    def _save(self, data, output_path: str) -> str:
        """
        Saves the structured JSON to outputs/ folder.
        Also saves a timestamped backup copy.
        """
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)

        # Save main file
        if hasattr(data, "model_dump"):
            save_data = data.model_dump()
        else:
            save_data = data

        # Add metadata
        save_data["_metadata"] = {
            "structured_at": datetime.now().isoformat(),
            "model_used": self.model,
            "source": "OCR_platform/data/"
        }

        with open(out, "w", encoding="utf-8") as f:
            json.dump(save_data, f, indent=2, ensure_ascii=False)

        # Save timestamped backup
        ts      = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup  = out.parent / f"structured_agreement_{ts}.json"
        with open(backup, "w", encoding="utf-8") as f:
            json.dump(save_data, f, indent=2, ensure_ascii=False)

        logger.info(f"Saved structured JSON → {out}")
        logger.info(f"Backup saved → {backup}")
        return str(out)


    # ── Main public method ────────────────────────────────────────────────────

    def structure(
        self,
        txt_path:    str,
        output_path: str = "outputs/structured_agreement.json"
    ) -> dict:
        """
        Full pipeline:
          1. Load .txt from OCR_platform/data/
          2. Prepare / truncate if needed
          3. Send to Claude
          4. Parse JSON response
          5. Validate against schema
          6. Save to outputs/
          7. Return the structured dict

        Args:
            txt_path:    Path to the .txt file in OCR_platform/data/
            output_path: Where to save the structured JSON

        Returns:
            dict: The structured credit agreement data
        """
        logger.info("═" * 60)
        logger.info("JSON STRUCTURER — START")
        logger.info(f"Input:  {txt_path}")
        logger.info(f"Output: {output_path}")
        logger.info("═" * 60)

        # 1. Load
        raw_text  = self.load_txt(txt_path)

        # 2. Prepare
        text      = self._prepare_text(raw_text)

        # 3. Call Claude
        raw_json  = self._call_claude(text)

        # 4. Parse
        data      = self._parse_json(raw_json)

        # 5. Validate
        validated = self._validate(data)

        # 6. Save
        self._save(validated, output_path)

        # 7. Return
        if hasattr(validated, "model_dump"):
            return validated.model_dump()
        return validated


# ── CLI Entry Point ───────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Convert OCR .txt output to structured JSON for credit agreement agents"
    )
    parser.add_argument(
        "--input",
        required=True,
        help="Path to the .txt file from OCR_platform/data/ (e.g. ../OCR_platform/data/LOAN1.txt)"
    )
    parser.add_argument(
        "--output",
        default="outputs/structured_agreement.json",
        help="Where to save the structured JSON (default: outputs/structured_agreement.json)"
    )
    args = parser.parse_args()

    structurer = JSONStructurer()
    result     = structurer.structure(
        txt_path    = args.input,
        output_path = args.output
    )

    print("\n✅ Structuring complete!")
    print(f"   Covenants extracted  : {len(result.get('financial_covenants', []))}")
    print(f"   Pricing tiers        : {len(result.get('pricing_tiers', []))}")
    print(f"   Key definitions      : {len(result.get('key_definitions', []))}")
    print(f"   Trigger events       : {len(result.get('trigger_events', []))}")
    print(f"   Output saved to      : {args.output}")


if __name__ == "__main__":
    main()
