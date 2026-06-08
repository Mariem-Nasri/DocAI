#!/usr/bin/env bash
# start.sh — launch DocAI locally (backend + frontend)
set -e

PROJ="$(cd "$(dirname "$0")" && pwd)"
LOG_DIR="$PROJ/data/logs"
mkdir -p "$LOG_DIR"

# ── Colour helpers ─────────────────────────────────────────────────────────────
GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; NC='\033[0m'
ok()   { echo -e "${GREEN}[ok]${NC}  $*"; }
warn() { echo -e "${YELLOW}[!!]${NC}  $*"; }
die()  { echo -e "${RED}[ERR]${NC} $*"; exit 1; }

echo ""
echo "  DocAI — local startup"
echo "  ─────────────────────────────────────────────"

# ── 1. Load environment ────────────────────────────────────────────────────────
ENV_FILE="$PROJ/backend/.env"
if [ -f "$ENV_FILE" ]; then
    # Export vars from .env, skipping comments and blank lines
    set -o allexport
    # shellcheck disable=SC1090
    source "$ENV_FILE"
    set +o allexport
    ok "Loaded env from backend/.env"
else
    warn "No backend/.env found — backend may fail to connect to DB/Keycloak"
fi

# Override Docker-internal hostnames with localhost equivalents for local mode
export KEYCLOAK_URL="${KEYCLOAK_EXTERNAL_URL:-http://localhost:8080}"
export OLLAMA_HOST="http://localhost:11434"

# ── 2. Check PostgreSQL ────────────────────────────────────────────────────────
if pg_isready -h "${DB_HOST:-localhost}" -p "${DB_PORT:-5432}" -q 2>/dev/null; then
    ok "PostgreSQL is running  (${DB_HOST:-localhost}:${DB_PORT:-5432})"
else
    die "PostgreSQL is not running. Start it with: sudo service postgresql start"
fi

# ── 3. Stop Docker backend/frontend to free ports ─────────────────────────────
# Docker's iptables rules intercept port traffic even after local processes are killed.
# We stop just the conflicting containers; DB, Keycloak, and other services stay up.
if command -v docker &>/dev/null && docker compose -f "$PROJ/docker/docker-compose.yml" ps --quiet backend 2>/dev/null | grep -q .; then
    warn "Stopping Docker backend (port 8000 conflict)…"
    docker compose -f "$PROJ/docker/docker-compose.yml" stop backend 2>/dev/null && ok "Docker backend stopped"
fi
if command -v docker &>/dev/null && docker compose -f "$PROJ/docker/docker-compose.yml" ps --quiet frontend 2>/dev/null | grep -q .; then
    warn "Stopping Docker frontend (port 3000 conflict)…"
    docker compose -f "$PROJ/docker/docker-compose.yml" stop frontend 2>/dev/null && ok "Docker frontend stopped"
fi

# Kill any remaining local processes on those ports (pkill catches --reload child processes too)
pkill -f "uvicorn main:app" > /dev/null 2>&1 && warn "Killed stale uvicorn on :8000"
fuser -k 3000/tcp > /dev/null 2>&1 && warn "Killed stale process on :3000"
sleep 1

# ── 4. Backend ─────────────────────────────────────────────────────────────────
echo ""
echo "  Starting backend..."
cd "$PROJ/backend"
PYTHONPATH="$PROJ/backend:$PROJ/pipeline:$PROJ/ocr" \
    TOKENIZERS_PARALLELISM=false \
    HF_HUB_DISABLE_PROGRESS_BARS=1 \
    TRANSFORMERS_VERBOSITY=error \
    uvicorn main:app --reload --host 0.0.0.0 --port 8000 \
    > "$LOG_DIR/backend.log" 2>&1 &
BACKEND_PID=$!
echo $BACKEND_PID > "$LOG_DIR/backend.pid"

# Wait for backend to be ready (up to 20 s)
for i in $(seq 1 20); do
    sleep 1
    if curl -s http://localhost:8000/api/health > /dev/null 2>&1; then
        ok "Backend ready  →  http://localhost:8000/api/docs  (PID $BACKEND_PID)"
        break
    fi
    if [ $i -eq 20 ]; then
        warn "Backend didn't respond after 20s — check $LOG_DIR/backend.log"
    fi
done

# ── 5. Frontend ────────────────────────────────────────────────────────────────
echo ""
echo "  Starting frontend..."
cd "$PROJ/frontend"
npm run dev > "$LOG_DIR/frontend.log" 2>&1 &
FRONTEND_PID=$!
echo $FRONTEND_PID > "$LOG_DIR/frontend.pid"

# Wait for Vite dev server (up to 20 s)
for i in $(seq 1 20); do
    sleep 1
    if curl -s http://localhost:3000 > /dev/null 2>&1; then
        ok "Frontend ready →  http://localhost:3000        (PID $FRONTEND_PID)"
        break
    fi
    if [ $i -eq 20 ]; then
        warn "Frontend didn't respond after 20s — check $LOG_DIR/frontend.log"
    fi
done

# ── Done ───────────────────────────────────────────────────────────────────────
echo ""
echo "  ─────────────────────────────────────────────"
echo "  App:     http://localhost:3000"
echo "  API:     http://localhost:8000/api/docs"
echo "  Logs:    $LOG_DIR/"
echo "  Stop:    ./stop.sh"
echo "  ─────────────────────────────────────────────"
echo ""
