# Financial Document Extraction Pipeline

Full end-to-end pipeline: **PDF → OCR → Structured JSON**
Runs on any machine. Uses Groq's free API — your RTX 2050 is not needed for inference.

---

## Project Structure

```
financial_pipeline/
│
├── run_pipeline.py              ← MAIN ENTRY POINT — run this
│
├── extractor/                   ← Multi-agent extraction system
│   ├── llm_client.py            ← Groq API wrapper (free, no GPU needed)
│   ├── chunker.py               ← Splits long documents into chunks
│   ├── orchestrator.py          ← Wires the 3 agents together
│   └── agents/
│       ├── router_agent.py      ← Agent 1: maps keys → pages/sections
│       ├── table_agent.py       ← Agent 2: extracts values from ASCII tables
│       └── validation_agent.py  ← Agent 3: validates + scores results
│
├── ocr_engine/
│   └── analyzer.py              ← Paste your deepdoctection code here
│
├── inputs/
│   ├── keys.json                ← Your extraction keys (edit this)
│   └── full_report.txt          ← Put your OCR output here
│
├── outputs/                     ← Results saved here automatically
│
├── setup.sh                     ← Run once to install + configure
└── requirements.txt
```

---

## Setup (run once)

```bash
cd financial_pipeline
bash setup.sh
```

This installs packages and saves your Groq API key permanently.

**Get your free Groq key:** https://console.groq.com
(No credit card, no payment — 14,400 free requests/day)

---

## Usage

### Option A — You already have the OCR text file
```bash
python run_pipeline.py \
    --ocr  inputs/full_report.txt \
    --keys inputs/keys.json
```

### Option B — Start from a PDF
```bash
python run_pipeline.py \
    --pdf  my_agreement.pdf \
    --keys inputs/keys.json
```

### Options
```
--ocr    Path to existing OCR text file (skips OCR step)
--pdf    Path to input PDF (runs OCR first)
--keys   Path to keys JSON file (required)
--out    Output directory (default: outputs/)
--model  Groq model to use (default: llama-3.3-70b-versatile)
```

---

## Keys JSON Format

Edit `inputs/keys.json` to define what to extract:

```json
[
  {
    "keyName": "ABR Loan Rate (Utilization < 25%)",
    "keyNameDescription": "Interest rate for ABR loans when utilization < 25%",
    "page": "",
    "value": "",
    "score": ""
  }
]
```

**Tips for good descriptions:**
- For ratios: mention "expressed as X.XX to 1.00, NOT a percentage"
- For table values: mention the table name if you know it
- For covenants: say "found in financial covenants section"

---

## Output Format

Results saved to `outputs/results_TIMESTAMP.json` and `outputs/results_latest.json`:

```json
[
  {
    "keyName": "ABR Loan Rate (Utilization < 25%)",
    "keyNameDescription": "...",
    "page": 1,
    "value": "0.50%",
    "score": 1.0,
    "reason": "Confirmed verbatim at ABR Loans × < 25%",
    "_debug": {
      "section": "Borrowing Base Utilization Grid",
      "row_label": "ABR Loans",
      "column_label": "< 25%",
      "raw_cell": "0.50%"
    }
  }
]
```

### Score meaning
| Score | Meaning |
|---|---|
| 1.0 | Confirmed verbatim in source |
| 0.8 | Minor normalisation applied |
| 0.6 | Inferred from context |
| 0.4 | Best guess |
| 0.0 | Not found |

---

## Connecting your deepdoctection OCR

Open `ocr_engine/analyzer.py` and paste your existing OCR code into the `analyze_document()` function. The output must write a text file with page markers:

```
--- Page 1 ---
... page content with ASCII tables ...

--- Page 2 ---
... page content ...
```

---

## Available Groq Models (all free)

| Model | Best for |
|---|---|
| `llama-3.3-70b-versatile` | Default — strongest overall |
| `mixtral-8x7b-32768` | Great at structured JSON |
| `llama-3.1-8b-instant` | Fastest — use if rate limited |

Switch model:
```bash
python run_pipeline.py --ocr inputs/full_report.txt --keys inputs/keys.json \
    --model mixtral-8x7b-32768
```

---

## Why not local models (Ollama)?

| | Groq API | Local Ollama phi3.5 |
|---|---|---|
| VRAM used | 0 MB | 2,200 MB |
| Model size | 70B params | 3.8B params |
| Speed | ~3 sec/key | ~60 sec/key |
| Router accuracy | ✅ Reliable | ⚠ Truncates at 6+ keys |
| Internet needed | Yes | No |
| Cost | Free | Free |

Use Groq unless your documents are confidential and cannot leave your machine.
