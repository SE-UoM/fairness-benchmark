#!/usr/bin/env bash
# Starts the local F-UJI (Linux / macOS / Git Bash).
#  1. clones F-UJI $FUJI_VERSION into ../fuji if it is missing
#  2. creates .env with a random password if it is missing
#  3. builds and starts the containers, then waits for the API
set -euo pipefail

FUJI_VERSION="v4.0.1"
FUJI_REPO="https://github.com/pangaea-data-publisher/fuji.git"
API="http://127.0.0.1:1071/fuji/api/v1/ui/"
cd "$(dirname "$0")"

command -v git >/dev/null    || { echo "[error] git is not installed"; exit 1; }
command -v docker >/dev/null || { echo "[error] docker is not installed"; exit 1; }
docker info >/dev/null 2>&1  || { echo "[error] Docker is not running"; exit 1; }

# --- 1. F-UJI source -------------------------------------------------------
if [ ! -d ../fuji/.git ]; then
    echo "[fuji] Cloning F-UJI $FUJI_VERSION into ../fuji"
    git -c advice.detachedHead=false clone --depth 1 --branch "$FUJI_VERSION" "$FUJI_REPO" ../fuji
else
    cur="$(git -C ../fuji describe --tags --exact-match 2>/dev/null || true)"
    if [ "$cur" = "$FUJI_VERSION" ]; then
        echo "[fuji] Found F-UJI $cur in ../fuji"
    else
        echo "[warning] ../fuji is not at $FUJI_VERSION (found '${cur}'). Delete ../fuji to re-clone the pinned version."
    fi
fi

# --- 2. .env ---------------------------------------------------------------
if [ ! -f .env ]; then
    # || true: head closes the pipe after 24 bytes, tr dies of SIGPIPE, and pipefail + set -e
    # would end the script silently (seen on Linux)
    pw="$(LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 24 || true)"
    printf 'FUJI_USER=raise\nFUJI_PASSWORD=%s\n' "$pw" > .env
    echo "[env] Created .env with a random password"
fi

# --prepare: only clone sources and create .env (used by tools/start.sh)
if [ "${1:-}" = "--prepare" ]; then echo "[prepare] $(pwd) ready"; exit 0; fi

# --- 3. Containers -----------------------------------------------------------
echo "[docker] Building and starting (first build takes about 5 minutes)"
docker compose up -d --build

echo "[wait] Waiting for the F-UJI API"
for _ in $(seq 1 90); do
    if curl -sf -o /dev/null -m 3 "$API"; then
        echo
        echo "F-UJI is running."
        echo "  API:     http://127.0.0.1:1071/fuji/api/v1/evaluate  (login in .env)"
        echo "  Swagger: $API"
        echo "  Stop:    docker compose down"
        exit 0
    fi
    sleep 2
done
echo "[error] F-UJI did not answer within 3 minutes. Last log lines:"
docker compose logs --tail 30 fuji
exit 1
