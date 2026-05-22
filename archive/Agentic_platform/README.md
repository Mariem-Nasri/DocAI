# Agentic_platform — JSON Structurer

Converts the plain `.txt` output from `OCR_platform/data/` into a
structured JSON file that all downstream agents consume.

---

## Project layout inside Agentic_platform

```
Agentic_platform/
├── .env                          ← your API key goes here (never commit this)
├── .env.example                  ← template — copy to .env
├── requirements.txt
│
├── structurer/
│   ├── __init__.py
│   └── json_structurer.py        ← MAIN FILE — reads .txt, calls Claude, saves JSON
│
├── schemas/
│   ├── __init__.py
│   └── agreement_schema.py       ← Pydantic data models (defines JSON structure)
│
├── outputs/                      ← structured JSON files land here
│   └── structured_agreement.json ← agents read from this file
│
├── logs/
│   └── structurer.log            ← full log of every run
│
└── tests/
    └── test_structurer.py        ← run this first to check everything works
```

---

## How to set up (step by step)

### Step 1 — Navigate into Agentic_platform

```bash
cd ~/DEEPDOCTECTION_PROJECT/Agentic_platform
```

### Step 2 — Create and activate virtual environment

```bash
python -m venv .venv
source .venv/bin/activate
```

### Step 3 — Install dependencies

```bash
pip install -r requirements.txt
```

### Step 4 — Set up your API key

```bash
# Copy the template
cp .env.example .env

# Edit it and add your Anthropic API key
nano .env
```

Your `.env` should look like:
```
ANTHROPIC_API_KEY=sk-ant-...your real key here...
MODEL=claude-sonnet-4-20250514
```

### Step 5 — Create required folders

```bash
mkdir -p outputs logs
```

### Step 6 — Run the tests first

```bash
python tests/test_structurer.py
```

You should see all 6 tests pass before continuing.

### Step 7 — Run the structurer on your OCR output

```bash
python structurer/json_structurer.py \
  --input ../OCR_platform/data/LOAN1.txt
```

Or with a custom output path:
```bash
python structurer/json_structurer.py \
  --input ../OCR_platform/data/LOAN1.txt \
  --output outputs/LOAN1_structured.json
```

### Step 8 — Check the output

```bash
# See the full structured JSON
cat outputs/structured_agreement.json | python -m json.tool | head -100

# Count what was extracted
python -c "
import json
with open('outputs/structured_agreement.json') as f:
    d = json.load(f)
print('Covenants:    ', len(d.get('financial_covenants', [])))
print('Pricing tiers:', len(d.get('pricing_tiers', [])))
print('Definitions:  ', len(d.get('key_definitions', [])))
print('Trigger events:', len(d.get('trigger_events', [])))
"
```

---

## What the structurer extracts

| Field | Description |
|-------|-------------|
| `financial_covenants` | Every covenant with thresholds, formulas, section refs |
| `pricing_tiers` | All rows from Tables 1 & 2 (leverage + utilization grids) |
| `pricing_rule` | Which table takes priority and when |
| `borrowing_base` | Amount, advance rates, redetermination schedule |
| `key_definitions` | EBITDAX, Leverage Ratio, Liquidity, etc. |
| `trigger_events` | Borrowing Base Trigger Events and consequences |
| `indebtedness_caps` | Permitted debt limits (e.g. $2.25B second lien cap) |
| `prepayment_triggers` | Mandatory prepayment events |
| `collateral_requirements` | PV-9 coverage %, equity pledge percentages |
| `intercreditor_summary` | Standstill period, waterfall, purchase option |
| `liquidity_thresholds` | $750M thresholds and when they apply |

---

## How it connects to the rest of the system

```
OCR_platform/data/LOAN1.txt
         ↓
[json_structurer.py]   ← you are here
         ↓
Agentic_platform/outputs/structured_agreement.json
         ↓
[Agent 2: Covenant Monitor]
[Agent 3: Pricing & Cashflow]
[Agent 4: Credit Risk]
[Agent 6: Scenario Analysis]
[Agent 7: Reporter]
```

All agents import from `outputs/structured_agreement.json`.
You only need to run the structurer ONCE per document.

---

## Troubleshooting

| Error | Fix |
|-------|-----|
| `ANTHROPIC_API_KEY not found` | Add your key to `.env` |
| `FileNotFoundError` | Check the path to your .txt file |
| `JSON parse error` | Retry — Claude occasionally returns malformed JSON on long docs |
| `Low text density warning` | Your OCR may have failed — check the .txt file content |
| `Schema validation warning` | Non-critical — check outputs/structured_agreement.json manually |
