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

# ── 1. Check PostgreSQL ────────────────────────────────────────────────────────
if pg_isready -h localhost -p 5432 -q 2>/dev/null; then
    ok "PostgreSQL is running"
else
    die "PostgreSQL is not running. Start it with: sudo service postgresql start"
fi

# ── 2. Check / start Ollama ────────────────────────────────────────────────────
if curl -s http://localhost:11434/api/tags > /dev/null 2>&1; then
    ok "Ollama is running"
else
    warn "Ollama not detected — starting it in background..."
    ollama serve > "$LOG_DIR/ollama.log" 2>&1 &
    sleep 3
    if curl -s http://localhost:11434/api/tags > /dev/null 2>&1; then
        ok "Ollama started"
    else
        warn "Ollama failed to start — LLM agents will not work (GLM-OCR still works)"
    fi
fi

# ── 3. Free ports if occupied ──────────────────────────────────────────────────
fuser -k 8000/tcp > /dev/null 2>&1 && warn "Killed stale process on :8000"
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

# Wait for backend to be ready (up to 15 s)
for i in $(seq 1 15); do
    sleep 1
    if curl -s http://localhost:8000/api/health > /dev/null 2>&1; then
        ok "Backend ready  →  http://localhost:8000/api/docs  (PID $BACKEND_PID)"
        break
    fi
    if [ $i -eq 15 ]; then
        warn "Backend didn't respond after 15s — check $LOG_DIR/backend.log"
    fi
done

# ── 5. Frontend ────────────────────────────────────────────────────────────────
echo ""
echo "  Starting frontend..."
cd "$PROJ/frontend"
npm run dev > "$LOG_DIR/frontend.log" 2>&1 &
FRONTEND_PID=$!
echo $FRONTEND_PID > "$LOG_DIR/frontend.pid"

# Wait for Vite dev server
for i in $(seq 1 15); do
    sleep 1
    if curl -s http://localhost:3000 > /dev/null 2>&1; then
        ok "Frontend ready →  http://localhost:3000        (PID $FRONTEND_PID)"
        break
    fi
    if [ $i -eq 15 ]; then
        warn "Frontend didn't respond after 15s — check $LOG_DIR/frontend.log"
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
