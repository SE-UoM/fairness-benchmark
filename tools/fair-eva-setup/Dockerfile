# FAIR EVA (core + oai_pmh plugin) for the RAISE FAIR benchmarker.
# Build context is the parent "tools" folder (see docker-compose.yml), which holds:
#   tools/fair-eva/                  core, cloned by start.bat / start.sh
#   tools/fair-eva-plugin-oai-pmh/   OAI-PMH plugin, cloned by start.bat / start.sh
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY fair-eva/ /src/fair-eva/
COPY fair-eva-plugin-oai-pmh/ /src/fair-eva-plugin-oai-pmh/

# Change 1 (environment): FAIR EVA does not pin pandas. With pandas 3
# (Copy-on-Write), `terms.found[k] = 1` in api/utils.py silently does nothing,
# so F2-01M finds no metadata term at all. pandas 2.x restores the intended behaviour.
#
# The plugin pins "fair_eva @ git+...main" as a dependency; --no-deps keeps the
# core we installed from the pinned local copy.
RUN pip install --no-cache-dir /src/fair-eva "pandas<3" \
 && pip install --no-cache-dir --no-deps /src/fair-eva-plugin-oai-pmh

# Change 2 (bug): api/utils.py sends a hard-coded 2014 Chrome 39 user-agent
# (metadata_human_accessibility, find_dataset_file). Zenodo answers 403 to it,
# which zeroes A1-02M / A1-03M and breaks the data-file search. Replace it with
# an honest user-agent (Zenodo answers 200). The build fails if the string is
# not found, e.g. after an upstream change.
ARG OLD_UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_10_1) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/39.0.2171.95 Safari/537.36"
ARG NEW_UA="FAIR-EVA/dfdacbc (RAISE FAIR benchmark; +https://github.com/IFCA-Advanced-Computing/FAIR_eva)"
RUN UTILS="$(python -c 'import fair_eva.api.utils as u; print(u.__file__)')" \
 && N="$(grep -cF "$OLD_UA" "$UTILS")" \
 && [ "$N" -ge 1 ] || { echo "Chrome 39 user-agent not found in $UTILS"; exit 1; } \
 && python - "$UTILS" "$OLD_UA" "$NEW_UA" <<'EOF'
import sys
path, old, new = sys.argv[1:]
src = open(path).read()
open(path, "w").write(src.replace(old, new))
print(f"user-agent replaced {src.count(old)}x in {path}")
EOF

# FAIR EVA opens static/ (FAIRsharing + IANA lists) relative to the working
# directory. Without it, I1-01D, R1.3-01M and R1.3-01D silently score 0.
WORKDIR /opt/fair-eva
RUN cp -r /src/fair-eva/static ./static \
 && cp -r /src/fair-eva/translations ./translations \
 && rm -rf /src

EXPOSE 9090
# The upstream "fair-eva" command only listens on 127.0.0.1; uvicorn on 0.0.0.0
# serves the same app inside the container.
CMD ["uvicorn", "fair_eva:app", "--host", "0.0.0.0", "--port", "9090"]
