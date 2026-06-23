#!/usr/bin/env bash
# stop.sh — stop Docker services started by start.sh
set -e

PROJ="$(cd "$(dirname "$0")" && pwd)"

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; NC='\033[0m'
ok()   { echo -e "${GREEN}[ok]${NC}  $*"; }
warn() { echo -e "${YELLOW}[!!]${NC}  $*"; }

echo ""
echo "  DocAI — stopping Docker services"
echo "  ─────────────────────────────────────────────"

docker compose -f "$PROJ/docker/docker-compose.yml" down 2>/dev/null \
    && ok "All containers stopped"

echo ""
echo "  Done.  All services stopped."
echo "  ─────────────────────────────────────────────"
echo ""
