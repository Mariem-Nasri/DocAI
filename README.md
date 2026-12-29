# 📄 DocAI

**AI-powered field extraction from scanned financial agreements, using OCR and a multi-agent LLM pipeline.**

![Python](https://img.shields.io/badge/Python-3.10-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![Ollama](https://img.shields.io/badge/LLM-Ollama-black)

Graduation project (2025–2026), ESPRIT, completed during an internship at VERMEG.

## Table of contents
[Problem](#-the-problem) · [Features](#-key-features) · [Architecture](#-architecture) · [Agents](#-the-agents) · [OCR benchmark](#-ocr-benchmark) · [Security](#-security-and-data-flow) · [Monitoring](#-monitoring) · [Getting started](#-getting-started) · [Roadmap](#-limitations-and-roadmap)

## 🎯 The problem

ISDA contracts, loan agreements and credit facilities often arrive as scans. Operators read them and copy fields by hand, which takes from 20 minutes to over an hour per document and is prone to error. DocAI turns a scan into structured, reviewable JSON.

## ✨ Key features

- **Text and table extraction** from scanned documents with GLM-OCR
- **Five specialised agents** that locate, extract and validate each field
- **Source highlighting** on the original PDF
- **Confidence score** for each value, with manual correction
- **JSON and CSV export**
- **Role-based access** (banking, insurance, admin) with Keycloak SSO
- **Full observability** with Prometheus, Loki and Grafana

## 🏗 Architecture

```mermaid
flowchart LR
    U[User] --> N[Nginx]
    N --> F[React frontend]
    N --> B[FastAPI backend]
    U --> K[Keycloak SSO]
    B --> K
    B --> DB[(PostgreSQL)]
    B --> O[GLM-OCR cloud API]
    B --> L[Ollama local LLM]
    P[Prometheus] --> B
    G[Grafana] --> P
    G --> LK[Loki logs]
```

## 🤖 The agents

```mermaid
flowchart TD
    A[Scanned PDF] --> B[GLM-OCR]
    B --> C[Document Map Agent]
    C --> D[Description Agent, if no description is given]
    D --> E{Where is the field?}
    C --> E
    E -->|Table| F[Table Extractor Agent]
    E -->|Paragraph| G[Terms Agent]
    F -->|Empty result| G
    F --> H[Validator Agent]
    G --> H
    H --> I[JSON with scores and highlights]
```

| Agent | Role |
|---|---|
| **Document Map** | Indexes the document once, so other agents read only the relevant pages |
| **Description** | Finds the field's definition in the document |
| **Table Extractor** | Parses HTML tables and interprets covenant rules |
| **Terms** | Extracts values from paragraph text |
| **Validator** | Checks format, normalises values and scores confidence |

All agents use `qwen2.5:7b-instruct-q4_K_M` through Ollama. Fields are processed one at a time to fit a 4 GB GPU.

## 📊 OCR benchmark

Evaluated on five scanned documents. Reference transcripts were generated with LightOn OCR 2, not annotated by hand, so scores measure agreement with that reference.

**Character Error Rate (%), lower is better**

```mermaid
xychart-beta
    x-axis ["Hybrid pipeline", "DeepDoctection", "GLM-OCR"]
    y-axis "CER (%)" 0 --> 50
    bar [23.43, 16.12, 7.32]
```

**Word Error Rate (%), lower is better**

```mermaid
xychart-beta
    x-axis ["Hybrid pipeline", "DeepDoctection", "GLM-OCR"]
    y-axis "WER (%)" 0 --> 50
    bar [45.58, 20.53, 9.24]
```

| Approach | CER (%) | WER (%) | TEDS (higher is better) |
|---|---|---|---|
| DocTR + TATR + YOLOv11 | 23.43 | 45.58 | 0.296 |
| DeepDoctection | 16.12 | 20.53 | 0.304 |
| **GLM-OCR (API)** | **7.32** | **9.24** | **0.754** |

## 🔐 Security and data flow

- Login uses the OAuth2 Authorization Code Flow with PKCE.
- New accounts require administrator approval.
- LLM extraction runs locally with Ollama.
- **OCR uses the z.ai cloud API, so document pages leave the local machine.** Do not process confidential documents without authorisation.

## 📈 Monitoring

Prometheus tracks document throughput, errors, OCR and pipeline duration, cache hits, token use and cost. Loki collects container logs, and Grafana shows both on one dashboard.

## 🚀 Getting started

**Requirements:** Docker with Compose, Ollama and a z.ai API key.

```bash
git clone https://github.com/Mariem-Nasri/DocAI.git
cd DocAI
ollama pull qwen2.5:7b-instruct-q4_K_M
# configure your API key and environment variables
docker compose up -d
```

| Service | Address |
|---|---|
| Application | http://localhost |
| API | http://localhost:8000 |
| Keycloak | http://localhost:8080 |
| Grafana | http://localhost:3001 |

## 🧭 Limitations and roadmap

- [ ] Run OCR on-premise on higher-memory GPUs
- [ ] Evaluate against manually annotated ground truth
- [ ] Fine-tune a vision-language model on domain documents
- [ ] Improve routing and prompts from past results
- [ ] Validate values against external reference data

## 👩‍💻 Author

**Mariem Nasri** · [GitHub](https://github.com/Mariem-Nasri) · [LinkedIn](https://linkedin.com/in/mariem-nasri-623789298)

Academic supervisor: Amine Bouzouita · Company supervisor: Achref Hamdi
