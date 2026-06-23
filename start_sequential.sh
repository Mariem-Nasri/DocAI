#!/usr/bin/env bash
# start_sequential.sh — launch DocAI using sequential startup with fixed sleep delays
set -e

PROJ="$(cd "$(dirname "$0")" && pwd)"

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; NC='\033[0m'
ok()   { echo -e "${GREEN}[ok]${NC}  $*"; }
warn() { echo -e "${YELLOW}[!!]${NC}  $*"; }

echo ""
echo "  DocAI — Sequential startup (sleep-based)"
echo "  ─────────────────────────────────────────────"

# ── 1. Kill any local dev processes that would conflict ───────────────────────
pkill -f "uvicorn main:app" > /dev/null 2>&1 && warn "Killed local uvicorn on :8000"
fuser -k 3000/tcp           > /dev/null 2>&1 && warn "Killed local process on :3000"
fuser -k 8000/tcp           > /dev/null 2>&1 && warn "Killed local process on :8000"

# ── 2. Start PostgreSQL — everything depends on it ────────────────────────────
echo ""
echo "  Starting PostgreSQL…"
docker compose -f "$PROJ/docker/docker-compose.yml" up -d db
echo "  Waiting 10s for PostgreSQL…"
sleep 10
ok "PostgreSQL ready  →  :5432"

# ── 4. Start Keycloak — needs time to boot JVM and import realm ───────────────
echo ""
echo "  Starting Keycloak…"
docker compose -f "$PROJ/docker/docker-compose.yml" up -d keycloak
echo "  Waiting 40s for Keycloak (JVM + realm import)…"
sleep 40
ok "Keycloak ready  →  http://localhost:8080"

# ── 5. Start Backend — depends on PostgreSQL ──────────────────────────────────
echo ""
echo "  Starting Backend…"
docker compose -f "$PROJ/docker/docker-compose.yml" up -d backend
echo "  Waiting 25s for Backend (DB migrations + model loading)…"
sleep 25
ok "Backend ready  →  http://localhost:8000/api/docs"

# ── 6. Start Frontend — depends on backend ────────────────────────────────────
echo ""
echo "  Starting Frontend…"
docker compose -f "$PROJ/docker/docker-compose.yml" up -d frontend
echo "  Waiting 15s for Frontend (Vite dev server)…"
sleep 15
ok "Frontend ready  →  http://localhost:3000"

# ── 7. Start Prometheus + exporters — depends on backend ──────────────────────
echo ""
echo "  Starting Prometheus + Node Exporter + cAdvisor…"
docker compose -f "$PROJ/docker/docker-compose.yml" up -d prometheus node-exporter cadvisor
echo "  Waiting 5s for Prometheus…"
sleep 5
ok "Prometheus ready  →  http://localhost:9090"

# ── 8. Start Loki — must be ready before Promtail and Grafana ─────────────────
echo ""
echo "  Starting Loki…"
docker compose -f "$PROJ/docker/docker-compose.yml" up -d loki
echo "  Waiting 5s for Loki…"
sleep 5
ok "Loki ready  →  :3100"

# ── 9. Start Promtail — depends on Loki ──────────────────────────────────────
echo ""
echo "  Starting Promtail…"
docker compose -f "$PROJ/docker/docker-compose.yml" up -d promtail
echo "  Waiting 3s for Promtail…"
sleep 3
ok "Promtail ready"

# ── 10. Start Grafana — depends on Prometheus + Loki ─────────────────────────
echo ""
echo "  Starting Grafana…"
docker compose -f "$PROJ/docker/docker-compose.yml" up -d grafana
echo "  Waiting 8s for Grafana…"
sleep 8
ok "Grafana ready  →  http://localhost:3001"

# ── Done ──────────────────────────────────────────────────────────────────────
echo ""
echo "  ─────────────────────────────────────────────"
echo "  App:        http://localhost:3000"
echo "  API:        http://localhost:8000/api/docs"
echo "  Keycloak:   http://localhost:8080"
echo "  Grafana:    http://localhost:3001"
echo "  Prometheus: http://localhost:9090"
echo "  Stop:       ./stop.sh"
echo "  ─────────────────────────────────────────────"
echo ""
