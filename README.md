# DocAI

AI assistant for dynamic field extraction from documents (contracts, invoices, loan agreements, etc.). OCRs scanned PDFs, runs an LLM agent pipeline to extract structured fields/terms/tables, and serves results through a React frontend.

## Structure

```
backend/        FastAPI app — auth, document upload, routing to the pipeline, Postgres models
frontend/       React + Vite UI
pipeline/       LLM agent pipeline — field/term/table extraction, financial analysis (amortization, IRR, NPV)
experiments/    OCR engine benchmarks and trial implementations (Doctr, TrOcr, Tesseract, GLM-OCR) — not used in production
docker/         docker-compose stack: backend, frontend, Postgres, Keycloak, nginx, Prometheus/Grafana/Loki monitoring
keycloak/       Realm export imported by the Keycloak container
docs/           Standalone docs (monitoring setup, Keycloak sign-in flow)
data/           Runtime data: uploads, OCR cache, logs, plus committed test fixtures (data/gt, data/output samples)
to_review/      Staging area for code flagged as dead/unused, kept around for one more look before deletion
```

## Running it

Two supported paths, both documented in the scripts themselves:

- **Docker** — `./start.sh` (full stack) or `./start2.sh` (GLM-OCR routed to a local vLLM + Ollama on host). Stop with the matching `stop*.sh`.
- **Local (no Docker rebuild)** — `./start_local.sh` / `./stop_local.sh`. Runs backend via `uvicorn` and frontend via `vite` directly. There is also a `docai-backend.service` systemd unit for running the backend bare-metal as a persistent service.

`start_sequential.sh` is a variant of the Docker startup using fixed sleep delays instead of health-check-based sequencing.

## Requirements files

`backend/requirements.txt` and `pipeline/requirements.txt` are separate because `pipeline/` is also exercised by standalone CLI scripts. The Docker backend image installs both (the backend imports the pipeline package at runtime via `pipeline_runner.py`), so if you add a new pipeline dependency, it needs to land in `pipeline/requirements.txt` and the image needs to be rebuilt for the backend to pick it up.

## Testing & CI

There is currently **no automated test suite** (no `tests/` directory in `backend/`, `pipeline/`, or `frontend/`) and **no CI pipeline** (no `.github/workflows/`). Verification today is manual: running the app via `start_local.sh`/`start.sh` and checking behavior by hand.

What adding these would look like, if/when prioritized:
- **Tests** — `backend/tests/` with `pytest` against the FastAPI routes (auth, document upload, extraction endpoints) using a test Postgres DB or SQLite; `pipeline/tests/` for the agent functions (these are mostly pure functions over text/JSON, easy to unit test without hitting an LLM by mocking `llm_client`); `frontend` could use `vitest` for component tests.
- **CI** — a `.github/workflows/ci.yml` that runs on every push/PR: install deps, run the test suites above, and optionally lint (`ruff`/`eslint`). Doesn't need to touch Docker or deploy anything — just catch regressions before they reach `main`.

Neither is required to ship features, but as the agent pipeline grows, regressions in one agent silently breaking another extraction path become harder to catch by hand.

## OCR Engine Comparison — Tesseract vs DocTR

| | Tesseract | DocTR |
|---|---|---|
| **Type** | Rule-based OCR | Deep learning OCR |
| **Speed** | ✅ Fast (~2–5s/page) | ⚠️ Moderate (~5–10s/page) |
| **Text accuracy (clean docs)** | ✅ Good | ✅ Very good |
| **Text accuracy (scanned/noisy)** | ❌ Degrades with skew/noise | ✅ Robust |
| **Table structure** | ❌ Not recognized | ⚠️ Partial (words only, no cell structure) |
| **Word-level bounding boxes** | ✅ | ✅ |
| **Multi-language** | ✅ 100+ language packs | ⚠️ Limited |
| **GPU required** | ❌ CPU only | ⚠️ Optional (faster with GPU) |
| **Setup** | ✅ `apt install tesseract-ocr` | ⚠️ `pip install python-doctr` + dependencies |
| **Open source** | ✅ | ✅ |

**Points forts Tesseract:** très rapide, léger, facile à installer, large support de langues.  
**Points faibles Tesseract:** sensible au bruit et à l'inclinaison, pas de compréhension de la mise en page.

**Points forts DocTR:** robuste sur documents scannés, bonne précision texte, bounding boxes mot/ligne.  
**Points faibles DocTR:** plus lent, pas de reconstruction de tableaux, dépendances lourdes.
