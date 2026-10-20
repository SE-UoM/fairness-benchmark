# FAIR-Checker v1.3.4 for the RAISE FAIR benchmarker.
# Build context is the parent "tools" folder (see docker-compose.yml), which holds
#   tools/fair-checker/   upstream clone at tag v1.3.4 (cloned by start.bat / start.sh)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

# git: app.py imports GitPython and reads the version with git.Repo(".")
RUN apt-get update \
 && apt-get install -y --no-install-recommends git \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/fair-checker
COPY fair-checker/ ./
COPY fair-checker-setup/constraints.txt /tmp/constraints.txt

# Upstream has no lock file (Poetry, package-mode = false): install the
# dependency list from pyproject.toml. constraints.txt pins the exact versions
# of our first working build, so later builds don't silently pick up new
# releases. It is empty until it has been generated (see README).
RUN python -c "import tomllib; print('\n'.join(tomllib.load(open('pyproject.toml','rb'))['project']['dependencies']))" > /tmp/requirements.txt \
 && pip install --no-cache-dir -r /tmp/requirements.txt -c /tmp/constraints.txt \
 && python -m playwright install --with-deps chromium \
 && rm -rf /var/lib/apt/lists/*

COPY fair-checker-setup/run_web.py ./run_web.py

EXPOSE 5000
CMD ["python", "run_web.py"]
