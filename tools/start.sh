#!/usr/bin/env bash
# Starts all four FAIR tools (Linux / macOS / Git Bash): F-UJI, FAIR EVA, FAIR-Checker, FAIR Enough.
#  1. runs each <tool>-setup/start.sh --prepare (clone sources, create .env)
#  2. stops per-tool stacks started with the per-tool scripts (same container names)
#  3. builds and starts everything with tools/docker-compose.yml, then waits for all APIs
set -euo pipefail
cd "$(dirname "$0")"

command -v git >/dev/null    || { echo "[error] git is not installed"; exit 1; }
command -v docker >/dev/null || { echo "[error] docker is not installed"; exit 1; }
docker info >/dev/null 2>&1  || { echo "[error] Docker is not running"; exit 1; }

# --- 1. Prepare each tool --------------------------------------------------
for t in fuji-setup fair-eva-setup fair-checker-setup fair-enough-setup; do
    echo; echo "=== $t"
    bash "$t/start.sh" --prepare
done

# --- 2. Stop per-tool stacks ---------------------------------------------------
echo
for p in raise-fuji raise-fair-eva raise-fair-checker raise-fair-enough; do
    if [ -n "$(docker ps -aq --filter "label=com.docker.compose.project=$p")" ]; then
        echo "[docker] Stopping per-tool stack $p"
        docker compose -p "$p" down >/dev/null 2>&1 || true
    fi
done

# --- 3. Start everything ---------------------------------------------------------
echo "[docker] Building and starting all tools (first build takes 10-15 minutes)"
docker compose up -d --build

wait_for() {  # name url service
    for _ in $(seq 1 90); do
        if curl -sf -o /dev/null -m 3 "$2"; then echo "  [ok] $1"; return 0; fi
        sleep 2
    done
    echo "[error] $1 did not answer within 3 minutes. Last log lines:"
    docker compose logs --tail 30 "$3"
    exit 1
}

echo "[wait] Waiting for the four APIs"
wait_for "F-UJI"        "http://127.0.0.1:1071/fuji/api/v1/ui/"              fuji
wait_for "FAIR EVA"     "http://127.0.0.1:9090/v1.0/endpoints"               fair-eva
wait_for "FAIR-Checker" "http://127.0.0.1:5000/swagger.json"                 fair-checker
wait_for "FAIR Enough"  "http://127.0.0.1:8100/collections/raise-local-data" backend

echo
echo "All four tools are running:"
echo "  F-UJI         http://127.0.0.1:1071/fuji/api/v1/ui/   (login in fuji-setup/.env)"
echo "  FAIR EVA      http://127.0.0.1:9090/v1.0/ui/"
echo "  FAIR-Checker  http://127.0.0.1:5000/swagger"
echo "  FAIR Enough   http://127.0.0.1:8100/docs   (collection raise-local-data)"
echo "  Stop:         docker compose down"
