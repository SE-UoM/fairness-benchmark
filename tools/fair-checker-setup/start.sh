#!/usr/bin/env bash
# Starts the local FAIR-Checker (Linux / macOS / Git Bash).
#  1. clones FAIR-Checker $FC_VERSION into ../fair-checker if it is missing
#  2. creates .env from .env.example if it is missing (BioPortal API key)
#  3. builds and starts the containers (FAIR-Checker + MongoDB), then waits for the API
set -euo pipefail

FC_VERSION="v1.3.4"
FC_REPO="https://github.com/IFB-ElixirFr/FAIR-checker.git"
API="http://127.0.0.1:5000/swagger.json"
cd "$(dirname "$0")"

command -v git >/dev/null    || { echo "[error] git is not installed"; exit 1; }
command -v docker >/dev/null || { echo "[error] docker is not installed"; exit 1; }
docker info >/dev/null 2>&1  || { echo "[error] Docker is not running"; exit 1; }

# --- 1. FAIR-Checker source --------------------------------------------------
if [ ! -d ../fair-checker/.git ]; then
    echo "[src] Cloning FAIR-Checker $FC_VERSION into ../fair-checker"
    # Sparse checkout: upstream has a file whose name ends with a space
    # (static/images/IFB-HAUT-COULEUR-GRAND.png), which Windows cannot create. Unused by the code.
    git -c advice.detachedHead=false clone --no-checkout --depth 1 --branch "$FC_VERSION" "$FC_REPO" ../fair-checker
    git -C ../fair-checker sparse-checkout set --no-cone '/*' '!/static/images/IFB-HAUT-COULEUR-GRAND.png*'
    # core.protectNTFS=false (this command only): Git for Windows / Git Bash rejects the name
    # while reading the file list, before the sparse rule skips it. No effect on Linux/macOS.
    git -C ../fair-checker -c core.protectNTFS=false -c advice.detachedHead=false checkout --quiet
else
    cur="$(git -C ../fair-checker describe --tags --exact-match 2>/dev/null || true)"
    if [ "$cur" = "$FC_VERSION" ]; then
        echo "[src] Found FAIR-Checker $cur in ../fair-checker"
    else
        echo "[warning] ../fair-checker is not at $FC_VERSION (found '${cur}'). Delete the folder to re-clone the pinned version."
    fi
fi

# --- 2. .env and constraints ------------------------------------------------
if [ ! -f .env ]; then
    cp .env.example .env
    echo "[env] Created .env from .env.example"
fi
[ -f constraints.txt ] || : > constraints.txt
key="$(grep -E '^BIOPORTAL_APIKEY=' .env | cut -d= -f2- || true)"
if [ -z "$key" ]; then
    echo "[warning] BIOPORTAL_APIKEY is empty in .env: F2B, I2 and R13 will always score 2 (invalid results)."
    echo "          Get a free key at https://bioportal.bioontology.org/accounts/new and add it to .env"
fi

# --prepare: only clone sources and create .env (used by tools/start.sh)
if [ "${1:-}" = "--prepare" ]; then echo "[prepare] $(pwd) ready"; exit 0; fi

# --- 3. Containers -----------------------------------------------------------
echo "[docker] Building and starting (first build takes about 5 minutes)"
docker compose up -d --build

echo "[wait] Waiting for the FAIR-Checker API"
for _ in $(seq 1 90); do
    if curl -sf -o /dev/null -m 3 "$API"; then
        echo
        echo "FAIR-Checker is running."
        echo "  API:     http://127.0.0.1:5000/api/check/legacy/metrics_all?url=<DOI or URL>"
        echo "  Swagger: http://127.0.0.1:5000/swagger"
        echo "  Stop:    docker compose down"
        exit 0
    fi
    sleep 2
done
echo "[error] FAIR-Checker did not answer within 3 minutes. Last log lines:"
docker compose logs --tail 30 fair-checker
exit 1
