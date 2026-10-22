# FAIR assessment tools (self-hosted) for the RAISE benchmarker

Four automated FAIR assessment tools, each in Docker, all taking a DOI (or URL) as input. Everything runs locally and is reachable only from this PC.

| Tool | Version | Port | Score per test | Total | Folder |
|---|---|---|---|---|---|
| F-UJI | v4.0.1, metrics v0.8 | `1071` | points + maturity 0–3 | earned / 26 × 100 | [`fuji-setup/`](fuji-setup/README.md) |
| FAIR EVA | `dfdacbc` + oai_pmh `01e515a` | `9090` | 0–100, weighted 20/15/10 | Σ(points·w) / Σw | [`fair-eva-setup/`](fair-eva-setup/README.md) |
| FAIR-Checker | v1.3.4 | `5000` | 0 / 1 / 2 | sum / 24 × 100 | [`fair-checker-setup/`](fair-checker-setup/README.md) |
| FAIR Enough | `0f16714` + tests `dad29ef` | `8100` (tests `8101`) | 0 / 1 | passed / 22 × 100 | [`fair-enough-setup/`](fair-enough-setup/README.md) |

## Start everything

Requirements: Git and Docker (Docker Desktop running).

```powershell
cd tools
.\start.bat           # Windows
./start.sh            # Linux / macOS / Git Bash
```

The script:
1. runs each `<tool>-setup/start.(bat|sh) --prepare`, which clones the tool's source at the pinned version if missing and creates its `.env` if missing;
2. stops any per-tool stack started with a per-tool script (the containers have fixed names);
3. runs `docker compose up -d --build` with [`docker-compose.yml`](docker-compose.yml), which only `include`s the four per-tool compose files;
4. waits until all four APIs answer.

First build: 10–15 minutes. Later starts reuse the images.

```powershell
docker compose ps        # status
docker compose logs -f fair-checker
docker compose down      # stop all (data volumes are kept; add -v to delete them)
```

**Before the first run:** put a BioPortal API key in `fair-checker-setup/.env` (`BIOPORTAL_APIKEY=...`). Without it, FAIR-Checker's F2B, I2 and R13 always score 2. See [`fair-checker-setup/README.md`](fair-checker-setup/README.md).

**LOV is down (since after 2026-10-20, checked 2026-10-22):** FAIR-Checker answers HTTP 500 for every DOI until it is back. Problems, options and how to check: [`fair-checker-setup/README.md`](fair-checker-setup/README.md#lov-outage-2026-10-22).

**One tool only:** `cd <tool>-setup` and run its own `start.bat` / `start.sh`. Don't run a single tool and the full set at the same time (same container names); `tools/start.bat` stops per-tool stacks automatically, but not the other way round: run `docker compose down` here first.

## Same DOI in all four (Zenodo `10.5281/zenodo.8435696`, 2026-10-20)

| | F-UJI | FAIR-Checker | FAIR EVA | FAIR Enough |
|---|---|---|---|---|
| FAIR | 88.46 % | 70.83 % | 68.33 % | 63.64 % |
| Time | ~9 s | ~61 s | ~34 s | ~10 s |

Each tool's test script (`<tool>-setup/test-*.ps1 -Doi ...`) prints its scores and saves the JSON in `<tool>-setup/results/`.

## What we changed, per tool

Only what was needed to run each tool as its authors intended; no change to any metric's logic. Details and sources are in each tool's README.

| Tool | Changes |
|---|---|
| F-UJI | Own image: Java/Tika in a separate container (upstream image removes Java), Chromium added, random API password |
| FAIR EVA | `pandas<3` (pandas 3 silently breaks F2-01M); hard-coded Chrome 39 user-agent replaced (Zenodo answers 403 to it) |
| FAIR-Checker | Exact dependency versions frozen (no upstream lock file); server on 0.0.0.0 with debugger off; MongoDB 6.0; skip one file whose name ends with a space (Windows) |
| FAIR Enough | Tests service dependencies resolved as of 2023-06-30 (with today's versions it does not start); local collection `raise-local-data` with the same 22 tests; MongoDB 5.0; one-line fair-test fix so each response carries only its own logs (upstream shares one logger across all requests, +~1 MB per evaluation; scores unaffected) |

## Layout

```
tools/
├── docker-compose.yml   includes the four <tool>-setup/docker-compose.yml
├── start.bat / start.sh
├── fuji-setup/  fair-eva-setup/  fair-checker-setup/  fair-enough-setup/    committed
└── fuji/  fair-eva/  fair-eva-plugin-oai-pmh/  fair-checker/  fair-enough/  fair-enough-metrics/
                                    upstream sources, cloned by the scripts, git-ignored
```

Each Dockerfile has a `<Dockerfile>.dockerignore` next to it: the build context is the whole `tools/` folder, so these keep each build to the sources it needs.
