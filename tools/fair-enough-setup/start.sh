#!/usr/bin/env bash
# Starts the local FAIR Enough (Linux / macOS / Git Bash): API + MongoDB + tests service.
#  1. clones fair-enough and fair-enough-metrics (pinned commits) if missing
#  2. creates .env with a random SECRET_KEY if it is missing
#  3. builds and starts the containers, then waits for the API and the collection
set -euo pipefail

APP_REPO="https://github.com/MaastrichtU-IDS/fair-enough.git"
APP_SHA="0f167142be7cc3b3c03dea5ec8002b181a5b0a73"
TESTS_REPO="https://github.com/MaastrichtU-IDS/fair-enough-metrics.git"
TESTS_SHA="dad29ef1f99f5e01a76799d909e538565ae2ed4e"
API="http://127.0.0.1:8100/collections/raise-local-data"
cd "$(dirname "$0")"

command -v git >/dev/null    || { echo "[error] git is not installed"; exit 1; }
command -v docker >/dev/null || { echo "[error] docker is not installed"; exit 1; }
docker info >/dev/null 2>&1  || { echo "[error] Docker is not running"; exit 1; }

ensure_repo() {  # dir url sha
    local dir="$1" url="$2" sha="$3"
    if [ ! -d "$dir/.git" ]; then
        echo "[src] Cloning $url into $dir"
        git clone --quiet "$url" "$dir"
        git -C "$dir" -c advice.detachedHead=false checkout --quiet "$sha"
    else
        local cur; cur="$(git -C "$dir" rev-parse HEAD 2>/dev/null || true)"
        if [ "$cur" = "$sha" ]; then
            echo "[src] Found $dir at ${cur:0:7}"
        else
            echo "[warning] $dir is at ${cur:0:7}, expected ${sha:0:7}. Delete the folder to re-clone the pinned commit."
        fi
    fi
}

# --- 1. Sources ------------------------------------------------------------
ensure_repo ../fair-enough "$APP_REPO" "$APP_SHA"
ensure_repo ../fair-enough-metrics "$TESTS_REPO" "$TESTS_SHA"

# --- 2. .env ---------------------------------------------------------------
if [ ! -f .env ]; then
    # || true: head closes the pipe after 32 bytes, tr dies of SIGPIPE, and pipefail + set -e
    # would end the script silently (seen on Linux)
    pw="$(LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 32 || true)"
    printf 'SECRET_KEY=%s\n' "$pw" > .env
    echo "[env] Created .env with a random SECRET_KEY"
fi

# --prepare: only clone sources and create .env (used by tools/start.sh)
if [ "${1:-}" = "--prepare" ]; then echo "[prepare] $(pwd) ready"; exit 0; fi

# --- 3. Containers -----------------------------------------------------------
echo "[docker] Building and starting (first build takes a few minutes)"
docker compose up -d --build

echo "[wait] Waiting for the FAIR Enough API and the raise-local-data collection"
for _ in $(seq 1 90); do
    if curl -sf -o /dev/null -m 3 "$API"; then
        echo
        echo "FAIR Enough is running."
        echo '  API:      POST http://127.0.0.1:8100/evaluations  {"subject": "...", "collection": "raise-local-data"}'
        echo "  Swagger:  http://127.0.0.1:8100/docs"
        echo "  Tests:    http://127.0.0.1:8101/docs"
        echo "  Stop:     docker compose down"
        exit 0
    fi
    sleep 2
done
echo "[error] FAIR Enough did not answer within 3 minutes. Last log lines:"
docker compose logs --tail 30 backend
exit 1
