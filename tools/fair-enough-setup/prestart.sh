#! /usr/bin/env bash
# Replaces upstream's backend/prestart.sh (mounted by docker-compose.yml).
# The base image (tiangolo/uvicorn-gunicorn-fastapi) runs it before starting the API.

# Upstream step, kept as-is: creates its 4 collections (they point to the public test services)
python /app/app/initial_data.py

# Our step: create the raise-local-data collection pointing to the local tests service
python /app/seed_collection.py
