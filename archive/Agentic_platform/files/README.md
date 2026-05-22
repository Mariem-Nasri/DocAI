# Financial Extractor — Local Edition (No API Key)

Runs entirely offline on your **RTX 2050** using [Ollama](https://ollama.com).
Zero cost. No internet connection needed after setup.

---

## 1. Install Ollama

```bash
# Linux / WSL2
curl -fsSL https://ollama.com/install.sh | sh

# Windows
# Download installer from https://ollama.com/download/windows
```

---

## 2. Pull a model

| Model | VRAM | Quality | Recommended? |
|---|---|---|---|
| `qwen2.5:7b-instruct-q4_K_M` | ~4.1 GB | ⭐⭐⭐⭐⭐ Best | ✅ Primary |
| `phi3.5:mini-instruct` | ~2.2 GB | ⭐⭐⭐⭐ Very good | ✅ Safe fallback |
| `qwen2.5:3b-instruct-q4_K_M` | ~1.9 GB | ⭐⭐⭐ Good | If 7b causes OOM |
| `mistral:7b-instruct-q4_K_M` | ~4.1 GB | ⭐⭐⭐⭐ Good | Alternative |

```bash
# Start Ollama server (keep this terminal open)
ollama serve

# In another terminal — pull your model
ollama pull qwen2.5:7b-instruct-q4_K_M

# Optional fallback
ollama pull phi3.5:mini-instruct
```

> **RTX 2050 tip:** If you see "out of memory" errors, use the fallback:
> `python orchestrator.py --model phi3.5:mini-instruct ...`

---

## 3. Install Python deps

```bash
pip install -r requirements.txt
```

---

## 4. Run

```bash
# Auto-detect best available model
python orchestrator.py \
    --ocr  full_report.txt \
    --keys keys.json \
    --out  results.json

# Specify model explicitly
python orchestrator.py \
    --ocr   full_report.txt \
    --keys  keys.json \
    --model qwen2.5:7b-instruct-q4_K_M
```

---

## Project structure

```
financial_extractor_local/
├── orchestrator.py          ← main entry point
├── llm_client.py            ← Ollama wrapper (replaces Anthropic SDK)
├── chunker.py               ← splits long docs to fit context window
├── agents/
│   ├── router_agent.py      ← Agent 1: maps keys → pages/sections
│   ├── table_agent.py       ← Agent 2: extracts values from ASCII tables
│   └── validation_agent.py  ← Agent 3: normalises + scores results
├── sample_keys.json
├── sample_ocr.txt
└── requirements.txt
```

---

## How long context is handled

Your RTX 2050 has 4 GB VRAM. At Q4 quantization, Qwen2.5-7B can fit
roughly **8 192 tokens** in context including the response.

The `chunker.py` module automatically:
1. Splits the OCR text by page markers (`--- Page N ---`).
2. Narrows to the relevant page/section using the Router Agent's output.
3. If the section is still too long, splits into 6 000-token overlapping chunks
   with 500-token overlap so table headers are never lost at a boundary.

For a typical 50-page credit agreement (~150k characters), only 1–2 chunks
per key are sent to the LLM — keeping inference fast.

---

## Output format

```json
[
  {
    "keyName": "ABR Loan Rate (Utilization < 25%)",
    "keyNameDescription": "...",
    "page": 1,
    "value": "0.75%",
    "score": 1.0,
    "reason": "Confirmed verbatim at ABR Loans × < 25%",
    "_debug": {
      "section": "Borrowing Base Utilization Grid",
      "alias": "ABR Loans",
      "row_label": "ABR Loans",
      "column_label": "< 25%",
      "raw_cell": ".75%"
    }
  }
]
```

### Score legend
| Score | Meaning |
|---|---|
| 1.0 | Confirmed verbatim in OCR |
| 0.8 | Minor normalisation (whitespace, missing %) |
| 0.6 | Inferred from context |
| 0.4 | Best guess, OCR quality poor |
| 0.0 | Not found |
