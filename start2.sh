#!/usr/bin/env bash
# start2.sh — Docker backend + frontend, vLLM OCR on host, Ollama LLM
#             Same Docker stack as start.sh but GLM-OCR routed to local vLLM.
set -e

PROJ="$(cd "$(dirname "$0")" && pwd)"
LOG_DIR="$PROJ/data/logs"
mkdir -p "$LOG_DIR"

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; NC='\033[0m'
ok()   { echo -e "${GREEN}[ok]${NC}  $*"; }
warn() { echo -e "${YELLOW}[!!]${NC}  $*"; }
die()  { echo -e "${RED}[ERR]${NC} $*"; exit 1; }

echo ""
echo "  DocAI — Docker stack  (vLLM OCR + Ollama LLM)"
echo "  ─────────────────────────────────────────────"

export VLLM_MODEL="${VLLM_MODEL:-THUDM/glm-4v-9b}"
export VLLM_PORT="${VLLM_PORT:-8001}"

warn "GLM_MODE=vllm  →  host:${VLLM_PORT}  (${VLLM_MODEL})"

# ── 1. Kill any stale local processes on conflicting ports ────────────────────
pkill -f "uvicorn main:app" > /dev/null 2>&1 && warn "Killed stale uvicorn"
fuser -k 3000/tcp > /dev/null 2>&1 && warn "Killed stale process on :3000"
fuser -k 8000/tcp > /dev/null 2>&1 && warn "Killed stale process on :8000"

# ── 2. Start vLLM on the host ────────────────────────────────────────────────
echo ""
echo "  Starting vLLM (${VLLM_MODEL}) on port ${VLLM_PORT}…"
if curl -s "http://localhost:${VLLM_PORT}/health" > /dev/null 2>&1; then
    ok "vLLM already running on :${VLLM_PORT}"
else
    python3 -m vllm.entrypoints.openai.api_server \
        --model          "${VLLM_MODEL}" \
        --port           "${VLLM_PORT}" \
        --dtype          auto \
        --max-model-len  4096 \
        --trust-remote-code \
        > "$LOG_DIR/vllm.log" 2>&1 &
    echo $! > "$LOG_DIR/vllm.pid"

    for i in $(seq 1 36); do
        sleep 5
        if curl -s "http://localhost:${VLLM_PORT}/health" > /dev/null 2>&1; then
            ok "vLLM ready  →  http://localhost:${VLLM_PORT}  (PID $(cat "$LOG_DIR/vllm.pid"))"
            break
        fi
        [ "$i" -eq 36 ] && warn "vLLM not ready after 3 min — check $LOG_DIR/vllm.log"
    done
fi

# ── 3. Start Ollama on host (native GPU, fastest) ─────────────────────────────
echo ""
echo "  Starting Ollama on host…"
if curl -s http://localhost:11434/api/tags > /dev/null 2>&1; then
    ok "Ollama already running on :11434"
else
    ollama serve > /dev/null 2>&1 &
    for i in $(seq 1 20); do
        sleep 2
        if curl -s http://localhost:11434/api/tags > /dev/null 2>&1; then
            ok "Ollama ready  →  http://localhost:11434"
            break
        fi
        [ "$i" -eq 20 ] && warn "Ollama not responding — check: ollama serve"
    done
fi

# ── 4. Bring up Docker stack with vLLM overlay ────────────────────────────────
echo ""
echo "  Starting Docker services (vLLM overlay)…"
docker compose \
    -f "$PROJ/docker/docker-compose.yml" \
    -f "$PROJ/docker/docker-compose.vllm.yml" \
    up -d db keycloak backend frontend \
    prometheus loki promtail grafana node-exporter cadvisor
ok "Containers starting…"

# ── 5. Wait for backend ───────────────────────────────────────────────────────
echo ""
echo "  Waiting for backend…"
for i in $(seq 1 40); do
    sleep 3
    if curl -s http://localhost:8000/api/health > /dev/null 2>&1; then
        ok "Backend ready  →  http://localhost:8000/api/docs"
        break
    fi
    [ "$i" -eq 40 ] && warn "Backend didn't respond after 120s — check: docker compose -f docker/docker-compose.yml logs backend"
done

# ── 6. Wait for frontend ──────────────────────────────────────────────────────
for i in $(seq 1 20); do
    sleep 2
    if curl -s http://localhost:3000 > /dev/null 2>&1; then
        ok "Frontend ready →  http://localhost:3000"
        break
    fi
    [ "$i" -eq 20 ] && warn "Frontend didn't respond after 40s"
done

# ── 7. Wait for Grafana ───────────────────────────────────────────────────────
for i in $(seq 1 15); do
    sleep 2
    if curl -s http://localhost:3001 > /dev/null 2>&1; then
        ok "Grafana ready  →  http://localhost:3001"
        break
    fi
    [ "$i" -eq 15 ] && warn "Grafana didn't respond after 30s — check: docker compose -f docker/docker-compose.yml logs grafana"
done

# ── Done ───────────────────────────────────────────────────────────────────────
echo ""
echo "  ─────────────────────────────────────────────"
echo "  App:        http://localhost:3000"
echo "  API:        http://localhost:8000/api/docs"
echo "  Grafana:    http://localhost:3001  (admin / \${GRAFANA_PASSWORD:-admin})"
echo "  Prometheus: http://localhost:9090"
echo "  OCR:        vLLM local  (${VLLM_MODEL}  :${VLLM_PORT})"
echo "  LLM:        Ollama (host)"
echo "  vLLM log:   $LOG_DIR/vllm.log"
echo "  Stop:       ./stop2.sh"
echo "  ─────────────────────────────────────────────"
echo ""
