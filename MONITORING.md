# Monitoring Setup

This project uses Prometheus + Grafana for metrics and Loki + Promtail for logs.

## What is monitored

- `docai_documents_processed_total{status="success"|"error"}`
  - counts completed pipeline runs and failed runs
- `docai_ocr_duration_seconds`
  - histogram of OCR execution time
- `docai_pipeline_duration_seconds`
  - histogram of full document processing time
- `docai_pipeline_step_duration_seconds{step}`
  - durations for key pipeline stages: `document_map`, `key_extraction`, `save_results`
- `docai_documents_in_progress`
  - gauge for the number of documents currently being processed
- `docai_ocr_cache_hits_total` / `docai_ocr_cache_misses_total`
  - cache hit/miss counts for OCR output reuse
- `docai_document_errors_total{stage="full_pipeline"}`
  - failure count for the pipeline run

## Components

- `backend/main.py`
  - exposes Prometheus metrics on `/metrics`
- `backend/pipeline_runner.py`
  - records custom application metrics at key pipeline stages
- `docker/prometheus.yml`
  - Prometheus scrape configuration for backend and node-exporter
- `docker/docker-compose.yml`
  - starts backend, Prometheus, Loki, Promtail, Grafana, and node-exporter
- `docker/promtail-config.yml`
  - reads Docker container logs and forwards them to Loki
- `docker/grafana/provisioning`
  - automatically configures Grafana datasources and dashboard provisioning
- `docker/grafana/dashboards/docai-monitoring-dashboard.json`
  - default dashboard for metrics and error log search

## Grafana dashboards

The dashboard includes:

- documents processed rate
- pipeline P95 latency
- OCR P95 latency
- OCR cache hit ratio
- active documents in progress
- backend error logs from Loki

## How to run it

From the repo root:

```bash
cd /home/mariem/deepdoctection_project/docker
docker compose up -d prometheus loki promtail grafana
```

If you want to start the full stack including the backend, frontend, and database:

```bash
docker compose up -d
```

## How to open Grafana

Open Grafana in your browser at:

- `http://localhost:3001`

Default login:

- Username: `admin`
- Password: `admin`

If you set `GRAFANA_PASSWORD` in your environment, use that value instead of `admin`.

## Notes

- Loki log collection is based on Docker container metadata and should capture service logs from containers started by the Compose stack.
- If you want to add new Grafana panels, update `docker/grafana/dashboards/docai-monitoring-dashboard.json` and restart Grafana.
