#!/usr/bin/env bash
# start.sh — launch DocAI (all services in Docker)
set -e

PROJ="$(cd "$(dirname "$0")" && pwd)"
COMPOSE="docker compose -f $PROJ/docker/docker-compose.yml"
LOG_DIR="$PROJ/data/logs"
mkdir -p "$LOG_DIR"

# ── Colour helpers ─────────────────────────────────────────────────────────────
GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; NC='\033[0m'
ok()   { echo -e "${GREEN}[ok]${NC}  $*"; }
warn() { echo -e "${YELLOW}[!!]${NC}  $*"; }
die()  { echo -e "${RED}[ERR]${NC} $*"; exit 1; }

echo ""
echo "  DocAI — Docker startup"
echo "  ─────────────────────────────────────────────"

# ── 1. Check Docker is running ─────────────────────────────────────────────────
docker info > /dev/null 2>&1 || die "Docker is not running. Start Docker Desktop or 'sudo service docker start'"
ok "Docker is running"

# ── 2. Build images if needed & start all services ────────────────────────────
echo ""
echo "  Building images and starting all containers..."
$COMPOSE up -d --build > "$LOG_DIR/docker-compose.log" 2>&1
ok "docker compose up done  →  see $LOG_DIR/docker-compose.log"

# ── 3. Wait for each service ───────────────────────────────────────────────────
echo ""

# PostgreSQL (db service — backend depends on it)
echo "  Waiting for PostgreSQL..."
for i in $(seq 1 20); do
    sleep 2
    if $COMPOSE exec -T db pg_isready -U admin -d docai > /dev/null 2>&1; then
        ok "PostgreSQL ready"
        break
    fi
    [ "$i" -eq 20 ] && warn "PostgreSQL didn't respond after 40s — check: docker logs docker-db-1"
done

# Keycloak
echo "  Waiting for Keycloak..."
for i in $(seq 1 20); do
    sleep 3
    if curl -s http://localhost:8080/health/ready > /dev/null 2>&1; then
        ok "Keycloak ready   →  http://localhost:8080"
        break
    fi
    [ "$i" -eq 20 ] && warn "Keycloak didn't respond after 60s — check: docker logs docker-keycloak-1"
done

# Backend
echo "  Waiting for Backend..."
for i in $(seq 1 20); do
    sleep 2
    if curl -s http://localhost:8000/api/health > /dev/null 2>&1; then
        ok "Backend ready    →  http://localhost:8000/api/docs"
        break
    fi
    [ "$i" -eq 20 ] && warn "Backend didn't respond after 40s — check: docker logs docker-backend-1"
done

# Frontend
echo "  Waiting for Frontend..."
for i in $(seq 1 15); do
    sleep 2
    if curl -s http://localhost:3000 > /dev/null 2>&1; then
        ok "Frontend ready   →  http://localhost:3000"
        break
    fi
    [ "$i" -eq 15 ] && warn "Frontend didn't respond after 30s — check: docker logs docker-frontend-1"
done

# Grafana
echo "  Waiting for Grafana..."
for i in $(seq 1 15); do
    sleep 2
    if curl -s http://localhost:3001/api/health > /dev/null 2>&1; then
        ok "Grafana ready    →  http://localhost:3001  (admin / ${GRAFANA_PASSWORD:-admin})"
        break
    fi
    [ "$i" -eq 15 ] && warn "Grafana didn't respond after 30s — check: docker logs docker-grafana-1"
done

# ── Done ───────────────────────────────────────────────────────────────────────
echo ""
echo "  ─────────────────────────────────────────────"
echo "  App:        http://localhost:3000"
echo "  API:        http://localhost:8000/api/docs"
echo "  Keycloak:   http://localhost:8080"
echo "  Grafana:    http://localhost:3001  (admin / ${GRAFANA_PASSWORD:-admin})"
echo "  Prometheus: http://localhost:9090"
echo "  Logs:       docker logs <container-name>"
echo "  Stop:       ./stop.sh"
echo "  ─────────────────────────────────────────────"
echo ""
