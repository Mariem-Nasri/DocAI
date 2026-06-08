#!/usr/bin/env bash
# stop.sh — stop DocAI local services

PROJ="$(cd "$(dirname "$0")" && pwd)"
LOG_DIR="$PROJ/data/logs"

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; NC='\033[0m'
ok()   { echo -e "${GREEN}[ok]${NC}  $*"; }
warn() { echo -e "${YELLOW}[!!]${NC}  $*"; }

echo ""
echo "  DocAI — stopping services"
echo "  ─────────────────────────────────────────────"

stop_pid_file() {
    local name="$1"
    local pidfile="$2"
    if [ -f "$pidfile" ]; then
        local pid
        pid=$(cat "$pidfile")
        if kill -0 "$pid" 2>/dev/null; then
            kill "$pid" 2>/dev/null && ok "$name stopped (PID $pid)"
        else
            warn "$name PID $pid was already gone"
        fi
        rm -f "$pidfile"
    else
        warn "No PID file for $name — trying port kill..."
    fi
}

stop_pid_file "Backend"  "$LOG_DIR/backend.pid"
stop_pid_file "Frontend" "$LOG_DIR/frontend.pid"

# Belt-and-suspenders: kill by port in case PID files are missing
fuser -k 8000/tcp > /dev/null 2>&1 && ok "Cleared port 8000"
fuser -k 3000/tcp > /dev/null 2>&1 && ok "Cleared port 3000"

# Restore Docker backend/frontend if they were stopped by start.sh
if command -v docker &>/dev/null; then
    if ! docker compose -f "$PROJ/docker/docker-compose.yml" ps --quiet backend 2>/dev/null | grep -q .; then
        warn "Restarting Docker backend…"
        docker compose -f "$PROJ/docker/docker-compose.yml" start backend 2>/dev/null && ok "Docker backend restarted"
    fi
    if ! docker compose -f "$PROJ/docker/docker-compose.yml" ps --quiet frontend 2>/dev/null | grep -q .; then
        warn "Restarting Docker frontend…"
        docker compose -f "$PROJ/docker/docker-compose.yml" start frontend 2>/dev/null && ok "Docker frontend restarted"
    fi
fi

echo ""
echo "  All services stopped."
echo "  ─────────────────────────────────────────────"
echo ""
