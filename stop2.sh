#!/usr/bin/env bash
# stop2.sh — stop Docker services + host vLLM started by start2.sh
set -e

PROJ="$(cd "$(dirname "$0")" && pwd)"
LOG_DIR="$PROJ/data/logs"

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; NC='\033[0m'
ok()   { echo -e "${GREEN}[ok]${NC}  $*"; }
warn() { echo -e "${YELLOW}[!!]${NC}  $*"; }

echo ""
echo "  DocAI — stopping vLLM stack"
echo "  ─────────────────────────────────────────────"

# Stop Docker backend + frontend
docker compose -f "$PROJ/docker/docker-compose.yml" stop backend frontend 2>/dev/null \
    && ok "Docker backend + frontend stopped"

# Stop vLLM on the host
if [ -f "$LOG_DIR/vllm.pid" ]; then
    pid=$(cat "$LOG_DIR/vllm.pid")
    if kill -0 "$pid" 2>/dev/null; then
        kill "$pid" 2>/dev/null && ok "vLLM stopped (PID $pid)"
    else
        warn "vLLM (PID $pid) was already gone"
    fi
    rm -f "$LOG_DIR/vllm.pid"
else
    pkill -f "vllm.entrypoints" > /dev/null 2>&1 && ok "Killed vLLM process" || warn "No vLLM process found"
fi

ok "Keycloak + DB still running"

echo ""
echo "  Done."
echo "  ─────────────────────────────────────────────"
echo ""
