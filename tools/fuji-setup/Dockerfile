# F-UJI v4.0.1 for the RAISE FAIR benchmarker.
# Differences from the upstream Dockerfile:
#  - Chromium is installed, so use_headless=true works for JavaScript landing pages.
#  - No Java here: file parsing goes to the separate Apache Tika container
#    (TIKA_SERVER_ENDPOINT in docker-compose.yml). Upstream installs Java and
#    removes it again in the same step, which silently disables file analysis.
# Build context is the parent "tools" folder (see docker-compose.yml).
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

WORKDIR /usr/src/app

COPY fuji/README.md fuji/pyproject.toml ./
COPY fuji/fuji_server ./fuji_server

RUN pip install --no-cache-dir . \
 && python -m playwright install --with-deps chromium \
 && rm -rf /var/lib/apt/lists/*

EXPOSE 1071
ENV PYTHONPATH="/usr/src/app"
CMD ["python3", "-m", "fuji_server", "-c", "/usr/src/app/fuji_server/config/server.ini"]
