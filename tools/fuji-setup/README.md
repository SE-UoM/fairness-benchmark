# F-UJI (self-hosted) for the RAISE FAIR benchmarker

Local F-UJI **v4.0.1** (FAIRsFAIR metrics v0.8) in Docker, with a separate Apache Tika container for data-file analysis.

## Quick start

Requirements: Git and Docker (Docker Desktop running).

```powershell
cd tools\fuji-setup
.\start.bat           # Windows
./start.sh            # Linux / macOS / Git Bash
```

The start script:
1. clones F-UJI v4.0.1 into `tools/fuji/` if it is missing (that folder is in `.gitignore`, it is never committed);
2. creates `.env` with a random API password if it is missing;
3. runs `docker compose up -d --build` (first build ≈ 5 min, later runs reuse the cache);
4. waits until the API answers and prints the URLs.

Stop: `docker compose down`. To start all four tools together, see [`../README.md`](../README.md).

## Layout

```
tools/
├── fuji/            upstream clone, tag v4.0.1 (git-ignored, created by start script)
└── fuji-setup/      committed: our Docker setup
    ├── start.bat / start.sh  clone if needed + .env + docker compose up
    ├── Dockerfile            builds raise/fuji:4.0.1 (adds Chromium)
    ├── docker-compose.yml    fuji + tika
    ├── config/server.ini     listens on 0.0.0.0, default metrics v0.8, bundled SPDX list
    ├── config/users.py       API login read from .env
    ├── .env.example          template; .env itself is git-ignored
    ├── test-fuji.ps1         run one DOI, save JSON to results/
    ├── results/              JSON outputs
    └── logs/                 F-UJI logs (git-ignored)
```

To change the F-UJI version: edit `FUJI_VERSION` in both start scripts, delete `tools/fuji/`, run the start script again.

## Endpoints

- API: `http://127.0.0.1:1071/fuji/api/v1/evaluate` (HTTP Basic, credentials in `.env`)
- Swagger UI: `http://127.0.0.1:1071/fuji/api/v1/ui/`
- Only reachable from this PC (port bound to 127.0.0.1).
- After editing `config/server.ini`: `docker compose restart fuji`.

## Run an assessment

```powershell
powershell -ExecutionPolicy Bypass -File test-fuji.ps1 -Doi 10.5281/zenodo.8435696
powershell -ExecutionPolicy Bypass -File test-fuji.ps1 -Doi 10.5281/zenodo.8435696 -NoHeadless
```

Prints FAIR / F / A / I / R % and saves the full response to `results\<doi>.json`.
Request sent: `metric_version=metrics_v0.8`, `use_datacite=true`, `use_headless=true`, `test_debug=true`.

## Differences from the upstream Docker image

| | Upstream `Dockerfile` | Ours |
|---|---|---|
| Java / Tika (file format analysis) | Java installed and removed in the same step, so Tika can't run | Separate `apache/tika:3.1.0.0` container (`TIKA_SERVER_ENDPOINT`) |
| Chromium (`use_headless`) | Not installed | Installed via Playwright |
| Login | `marvel:wonderwoman` | Random password in `.env` |
| Port | Open on all interfaces | `127.0.0.1` only |
| Default metrics in `server.ini` | v0.5 | v0.8 (still always pass `metric_version`) |

## Notes

- **Windows PowerShell's `Invoke-WebRequest` gets HTTP 400** from F-UJI with a valid body; `curl.exe` works. `test-fuji.ps1` uses `curl.exe`.
- `use_headless` defaults to **false** in the API; send it explicitly.
- `Total LD vocabs imported : 0` at startup is normal: the vocabulary index (≈9,575 namespaces) loads on the first request.
- **FsF-I2-01M scores 0 on Zenodo records.** F-UJI excludes schema.org as a "default" namespace, and the DataCite schema is not in its vocabulary registry. Expect I2 to be constant across a Zenodo-only corpus.
- `.gitattributes` keeps `start.sh` with LF and `start.bat` with CRLF line endings; otherwise the scripts break.
- Tested: `10.5281/zenodo.8435696` → FAIR 88.46 % (F 85.71, A 100, I 66.67, R 100) in ~9–11 s, same result after a fresh clone.

## Sources

Code links point to tag [`v4.0.1`](https://github.com/pangaea-data-publisher/fuji/tree/7bc65525efdca9aaaaef3bc9f96dd27a5101bb0a) (commit `7bc6552`).

**Publications and specifications**

- Devaraju, A., Huber, R. (2021). *An automated solution for measuring the progress toward FAIR research data.* Patterns 2(11), 100370. https://doi.org/10.1016/j.patter.2021.100370
- Huber, R. (2025). *FAIRsFAIR Data Object Assessment Metrics* v0.8. Zenodo. https://doi.org/10.5281/zenodo.15045911. The metric set we use (`metrics_v0.8`).

**Differences from the upstream Docker image**

| Claim | Source |
|---|---|
| Java installed and removed in the same step | [`Dockerfile` L13](https://github.com/pangaea-data-publisher/fuji/blob/7bc65525efdca9aaaaef3bc9f96dd27a5101bb0a/Dockerfile#L13) (install) and [L15](https://github.com/pangaea-data-publisher/fuji/blob/7bc65525efdca9aaaaef3bc9f96dd27a5101bb0a/Dockerfile#L15) (`apt-get remove --purge -y default-jre-headless`) |
| F-UJI uses Tika for data files | [`fuji_server/harvester/data_harvester.py` L14](https://github.com/pangaea-data-publisher/fuji/blob/7bc65525efdca9aaaaef3bc9f96dd27a5101bb0a/fuji_server/harvester/data_harvester.py#L14), `tika~=3.1.0` in [`pyproject.toml` L40](https://github.com/pangaea-data-publisher/fuji/blob/7bc65525efdca9aaaaef3bc9f96dd27a5101bb0a/pyproject.toml#L40) |
| Chromium needed for `use_headless` | [`fuji_server/helper/browser_manager.py` L24](https://github.com/pangaea-data-publisher/fuji/blob/7bc65525efdca9aaaaef3bc9f96dd27a5101bb0a/fuji_server/helper/browser_manager.py#L24) |
| Default login `marvel:wonderwoman` | [`fuji_server/config/users.py` L6](https://github.com/pangaea-data-publisher/fuji/blob/7bc65525efdca9aaaaef3bc9f96dd27a5101bb0a/fuji_server/config/users.py#L6) |
| `server.ini` says v0.5, code defaults to v0.8 | [`fuji_server/config/server.ini` L5](https://github.com/pangaea-data-publisher/fuji/blob/7bc65525efdca9aaaaef3bc9f96dd27a5101bb0a/fuji_server/config/server.ini#L5), [`fuji_server/controllers/fair_check.py` L200](https://github.com/pangaea-data-publisher/fuji/blob/7bc65525efdca9aaaaef3bc9f96dd27a5101bb0a/fuji_server/controllers/fair_check.py#L200) |
| Tika server image | [`apache/tika:3.1.0.0`](https://hub.docker.com/r/apache/tika) |

**Notes**

| Claim | Source |
|---|---|
| `use_headless` defaults to false in the API | [`fuji_server/controllers/fair_object_controller.py` L50](https://github.com/pangaea-data-publisher/fuji/blob/7bc65525efdca9aaaaef3bc9f96dd27a5101bb0a/fuji_server/controllers/fair_object_controller.py#L50) |
| Vocabulary index loads on first use, not at startup | [`fuji_server/helper/preprocessor.py` L424](https://github.com/pangaea-data-publisher/fuji/blob/7bc65525efdca9aaaaef3bc9f96dd27a5101bb0a/fuji_server/helper/preprocessor.py#L424) and [L480](https://github.com/pangaea-data-publisher/fuji/blob/7bc65525efdca9aaaaef3bc9f96dd27a5101bb0a/fuji_server/helper/preprocessor.py#L480); index size measured by us inside the container (2026-10-20): 9,575 namespaces |
| I2 excludes default namespaces such as schema.org | [`fuji_server/evaluators/fair_evaluator_semantic_vocabulary.py` L163–176](https://github.com/pangaea-data-publisher/fuji/blob/7bc65525efdca9aaaaef3bc9f96dd27a5101bb0a/fuji_server/evaluators/fair_evaluator_semantic_vocabulary.py#L163-L176); DataCite schema not in the index, measured by us (2026-10-20) |
| Rate limit in `server.ini` is not enforced | [`fuji_server/__main__.py` L52](https://github.com/pangaea-data-publisher/fuji/blob/7bc65525efdca9aaaaef3bc9f96dd27a5101bb0a/fuji_server/__main__.py#L52) (Limiter commented out) |
| Hard-coded maximum scores for two rd-alliance.org URLs | [`fuji_server/controllers/fair_check.py` L660](https://github.com/pangaea-data-publisher/fuji/blob/7bc65525efdca9aaaaef3bc9f96dd27a5101bb0a/fuji_server/controllers/fair_check.py#L660) |
| `Invoke-WebRequest` → HTTP 400, `curl.exe` → 200 with the same body | Measured by us (2026-10-20), Windows PowerShell 5.1 |
