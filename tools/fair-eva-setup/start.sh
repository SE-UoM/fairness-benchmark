#!/usr/bin/env bash
# Starts the local FAIR EVA (Linux / macOS / Git Bash).
#  1. clones the FAIR EVA core and the oai_pmh plugin (pinned commits) if missing
#  2. builds and starts the container, then waits for the API
set -euo pipefail

CORE_REPO="https://github.com/IFCA-Advanced-Computing/FAIR_eva.git"
CORE_SHA="dfdacbc59d1b62259bb0893afc9bc6d862ac4430"
PLUGIN_REPO="https://github.com/IFCA-Advanced-Computing/fair-eva-plugin-oai-pmh.git"
PLUGIN_SHA="01e515a31c9e8b7972f389fb8eaa40b499d11994"
API="http://127.0.0.1:9090/v1.0/endpoints"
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
ensure_repo ../fair-eva "$CORE_REPO" "$CORE_SHA"
ensure_repo ../fair-eva-plugin-oai-pmh "$PLUGIN_REPO" "$PLUGIN_SHA"

# --prepare: only clone sources and create .env (used by tools/start.sh)
if [ "${1:-}" = "--prepare" ]; then echo "[prepare] $(pwd) ready"; exit 0; fi

# --- 2. Container ------------------------------------------------------------
echo "[docker] Building and starting (first build takes 1-2 minutes)"
docker compose up -d --build

echo "[wait] Waiting for the FAIR EVA API"
for _ in $(seq 1 60); do
    if curl -sf -o /dev/null -m 3 "$API"; then
        echo
        echo "FAIR EVA is running."
        echo "  API:     http://127.0.0.1:9090/v1.0/rda/rda_all"
        echo "  Swagger: http://127.0.0.1:9090/v1.0/ui/"
        echo "  Stop:    docker compose down"
        exit 0
    fi
    sleep 2
done
echo "[error] FAIR EVA did not answer within 2 minutes. Last log lines:"
docker compose logs --tail 30 fair-eva
exit 1
