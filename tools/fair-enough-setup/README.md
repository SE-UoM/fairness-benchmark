# FAIR Enough (self-hosted) for the RAISE FAIR benchmarker

Local FAIR Enough: the API with MongoDB, plus the **22 FAIR tests** as a local service. Collection: `raise-local-data`. Each test scores 0/1, and the total is passed / 22.

## Quick start

Requirements: Git and Docker (Docker Desktop running).

```powershell
cd tools\fair-enough-setup
.\start.bat           # Windows
./start.sh            # Linux / macOS / Git Bash
```

The start script:
1. clones `fair-enough` and `fair-enough-metrics` at pinned commits if they are missing (both git-ignored);
2. creates `.env` with a random `SECRET_KEY` (MongoDB password) if it is missing;
3. runs `docker compose up -d --build` (first build ≈ 5 min);
4. waits until the API serves the `raise-local-data` collection and prints the URLs.

Stop: `docker compose down`. MongoDB data is kept in the `fair-enough-mongo-data` volume (`docker compose down -v` deletes it). To start all four tools together, see [`../README.md`](../README.md).

## Versions

| Part | Version | Notes |
|---|---|---|
| [MaastrichtU-IDS/fair-enough](https://github.com/MaastrichtU-IDS/fair-enough) (API) | `0f16714` (2023-07-17, last commit) | No releases. Built with upstream's own `Dockerfile` and `poetry.lock`, unchanged |
| [MaastrichtU-IDS/fair-enough-metrics](https://github.com/MaastrichtU-IDS/fair-enough-metrics) (tests) | `dad29ef` (2022-11-23, last commit) | No releases |
| [fair-test](https://pypi.org/project/fair-test/0.1.4/) (test library) | `0.1.4` from PyPI (2023-01-13) | Latest release; one-line [log fix](#log-fix-fair-test) |
| Dependencies of the tests service | as of **2023-06-30** | See "Differences from upstream" |
| MongoDB | `5.0` | |

## Layout

```
tools/
├── fair-enough/              API source (git-ignored, cloned by start script)
├── fair-enough-metrics/      tests source (git-ignored, cloned by start script)
└── fair-enough-setup/        committed: our Docker setup
    ├── start.bat / start.sh  clone if needed + .env + docker compose up
    ├── docker-compose.yml    mongodb + backend (API) + tests
    ├── Dockerfile.tests      tests service, dependencies as of 2023-06-30
    ├── prestart.sh           backend startup: upstream init + seed_collection.py
    ├── seed_collection.py    creates the raise-local-data collection
    ├── .env.example          SECRET_KEY; .env is git-ignored
    ├── test-fair-enough.ps1  run one DOI/URL, save JSON to results/
    └── results/
```

## Endpoints

- `POST http://127.0.0.1:8100/evaluations` with `{"subject": "<DOI URL or URL>", "collection": "raise-local-data"}`: returns `score`, `score_max`, `score_percent` and each test's JSON-LD result under `contains`. No login needed.
- `GET http://127.0.0.1:8100/collections/raise-local-data`: the collection.
- Swagger: `http://127.0.0.1:8100/docs`.
- Tests service: `http://127.0.0.1:8101/docs`, single test with `POST /tests/<id>` and `{"subject": "..."}`.
- Only reachable from this PC.

**Always use `raise-local-data`.** Upstream's own collections (`fair-enough-data`, `fair-enough-metadata`, `fair-evaluator-maturity-indicators`, `rare-disease-maturity-indicators`) also exist in the database, but they send every test to the public servers.

## Run an assessment

```powershell
powershell -ExecutionPolicy Bypass -File test-fair-enough.ps1 -Doi 10.5281/zenodo.8435696
powershell -ExecutionPolicy Bypass -File test-fair-enough.ps1 -Url https://example.org/dataset
```

Prints FAIR Enough's own `score_percent`, F/A/I/R from the test-id prefixes (the API has no per-principle totals), each test's 0/1, and any test that errored. FAIR Enough counts errors as 0.

## Differences from upstream

| | Upstream | Ours |
|---|---|---|
| Tests service dependencies | Unpinned (`fair-test>=0.0.7`, `rdflib`, `pyshacl`, …). A build today gets 2026 versions: pydantic 2 removed `BaseSettings`, which fair-test 0.1.4 imports, so the service does not start; current `hatchling` also refuses to build the package | All dependencies resolved **as of 2023-06-30** with `uv --exclude-newer` (fair-test 0.1.4, pydantic 1.10.9, fastapi 0.98.0, rdflib 6.3.2, pyshacl 0.23.0, extruct 0.14.0). 2023-06-30 is the day before pydantic 2.0, i.e. the newest environment fair-test 0.1.4 was written for. Python 3.9 as upstream. Not installed as a package; runs as `main:app` |
| Where tests run | Collections point to `https://w3id.org/fair-enough/metrics/tests/...` (public servers) | `raise-local-data`: the same 22 tests, read from upstream's `fair-enough-data` in `app/db.py`, pointing to `http://tests:8000/tests/...` |
| MongoDB | `mongo` (latest, 8.x) | `mongo:5.0`, the newest supported by the API's locked pymongo 3.12 / motor 2.5 |
| API | Upstream `Dockerfile` + `poetry.lock` | Same, unchanged. Only `prestart.sh` is replaced (mounted) to also run `seed_collection.py` |
| fair-test logs | `MetadataHarvester` declares `logs: FairTestLogger = FairTestLogger()`: one logger shared by every harvester in the process, and every test copies it into its result. Each response carries the logs of **all earlier evaluations** since the service started, other DOIs included | One line patched in the installed fair-test (`Dockerfile.tests`): `field(default_factory=FairTestLogger)`, so each harvester gets its own logger. See [Log fix](#log-fix-fair-test) |

No change to FAIR Enough's tests or scoring. The only code change is the fair-test log fix below, which touches logs only.

### Log fix (fair-test)

**Why:** without it the tool cannot run over many DOIs. Measured 2026-10-22, the same Kaggle DOI three times in a row: the response grew 1.27 MB → 2.60 MB → 3.36 MB (~+1 MB per evaluation), and its logs contained lines about the Zenodo DOI evaluated earlier. After a few hundred DOIs every response would be hundreds of MB, and the tests service's memory grows with it.

**What changed:** in `fair_test/metadata_harvester.py` (fair-test 0.1.4), `logs: FairTestLogger = FairTestLogger()` → `logs: FairTestLogger = field(default_factory=FairTestLogger)`. `MetadataHarvester` is a `@dataclass`, so the old default was one object created at import and shared; `default_factory` creates one per harvester. The build fails if the line is not found.

**Effect on scores: none.** The logger only collects messages; no test reads it to decide a score. Checked 2026-10-22 before and after the fix: all 22 test scores identical for `10.34740/kaggle/ds/697352` (11/22, 50.0 %) and `10.5281/zenodo.8435696` (14/22, 63.64 %). After the fix every response stays the same size (~53 KB and ~100 KB) and mentions only its own DOI.

**Upstream:** still the shared default in fair-test's `main` branch ([`metadata_harvester.py`](https://github.com/MaastrichtU-IDS/fair-test/blob/main/src/fair_test/metadata_harvester.py), checked 2026-10-22). `results/10.5281_zenodo.8435696.json` was saved before the fix, so its logs include other evaluations; its scores are unaffected.

## First test (Zenodo, `10.5281/zenodo.8435696`)

**FAIR 63.64 %** (14/22): F 75, A 40, I 57.14, R 100. ~10 s.

F-UJI: 88.46 %, FAIR-Checker: 70.83 %, FAIR EVA: 68.33 % for the same DOI.

## Known limitations kept as-is

| Item | Effect |
|---|---|
| **i2-fair-vocabularies-known always errors** | The test downloads `https://lov.linkeddata.es/dataset/lov/api/v2/vocabulary/list`, which returns **404 (HTML)** as of 2026-10-20 (the whole LOV website and REST API return 404, only its SPARQL endpoint answers). The test does not handle it, the service returns HTTP 500, and FAIR Enough records `Error: Expecting value...` = **0 for every dataset**. Re-check before batch runs |
| **f4-searchable passes for every DataCite DOI that has a description** | The test first looks the DOI up in the DataCite API and passes as soon as it is found; it never gets to the Google/Bing search. All Zenodo DOIs are in DataCite → f4 = 1 for the whole corpus. But the test reads `descriptions[0]` without checking, so a DataCite record with an empty `descriptions` list fails with `list index out of range` and falls through to the search: e.g. Kaggle `10.34740/kaggle/ds/697352` (measured 2026-10-22) scores f4 = 0 although it is in DataCite. For other resources the test falls back to Google/Bing search, which needs API keys; we pass none (the [Bing Search API was retired on 2025-08-11](https://learn.microsoft.com/en-us/lifecycle/announcements/bing-search-api-retirement)), so those always fail f4 |
| **Errors count as 0** | A test that fails to run is stored as the string `"Error: ..."` and counts as 0; `test-fair-enough.ps1` lists them separately |
| **Binary tests** | Each test is 0/1, and a test that succeeds several times still scores 1 (extra successes are a "bonus" that is not counted) |
| **No R1.1, R1.2, R1.3 tests** | The licence tests are tagged R1 |

## Notes

- The API runs 20 tests in parallel with a 100 s timeout per test, and does not verify TLS (`verify=False`).
- Every evaluation is stored in the local MongoDB.

## Sources

Code links point to the pinned commits: API [`0f16714`](https://github.com/MaastrichtU-IDS/fair-enough/tree/0f167142be7cc3b3c03dea5ec8002b181a5b0a73), tests [`dad29ef`](https://github.com/MaastrichtU-IDS/fair-enough-metrics/tree/dad29ef1f99f5e01a76799d909e538565ae2ed4e).

**Publications and specifications**

- Emonet, V., Çelebi, R., Yang, J., Dumontier, M. (2022). *Towards an extensible FAIRness assessment of FAIR Digital Objects.* Research Ideas and Outcomes 8: e94988 (conference abstract). https://doi.org/10.3897/rio.8.e94988. There is no full paper on FAIR Enough.
- Wilkinson, M.D. et al. (2019). *Evaluating FAIR maturity through a scalable, automated, community-governed framework.* Scientific Data 6, 174. Defines the Gen2 maturity indicators these tests implement.
- pydantic 2.0 migration guide, `BaseSettings` moved to `pydantic-settings`: https://docs.pydantic.dev/latest/migration/#basesettings-has-moved-to-pydantic-settings
- uv `--exclude-newer` (resolve as of a date): https://docs.astral.sh/uv/reference/cli/#uv-pip-install--exclude-newer

**Setup**

| Claim | Source |
|---|---|
| Upstream's collections point to the public tests | [`backend/app/db.py` L82](https://github.com/MaastrichtU-IDS/fair-enough/blob/0f167142be7cc3b3c03dea5ec8002b181a5b0a73/backend/app/db.py#L82) (`fair-enough-data`, `w3id.org/fair-enough/metrics/tests/...`) |
| MongoDB image unpinned | [`docker-compose.yml` L5](https://github.com/MaastrichtU-IDS/fair-enough/blob/0f167142be7cc3b3c03dea5ec8002b181a5b0a73/docker-compose.yml#L5) (`image: mongo`) |
| API builds with Poetry 1.3.2 and the lock file | [`backend/Dockerfile` L9](https://github.com/MaastrichtU-IDS/fair-enough/blob/0f167142be7cc3b3c03dea5ec8002b181a5b0a73/backend/Dockerfile#L9); `backend/poetry.lock` (pymongo 3.12.0, motor 2.5.1) |
| Tests service dependencies unpinned | [`pyproject.toml` L19](https://github.com/MaastrichtU-IDS/fair-enough-metrics/blob/dad29ef1f99f5e01a76799d909e538565ae2ed4e/pyproject.toml#L19) (`fair-test>=0.0.7`); fair-test 0.1.4 on PyPI: all dependencies unpinned |
| fair-test 0.1.4 needs pydantic 1 | `fair_test/config.py` L1 in the [0.1.4 wheel](https://pypi.org/project/fair-test/0.1.4/#files): `from pydantic import BaseSettings`. Measured by us (2026-10-20): with today's versions (pydantic 2.14) the service fails to start with `PydanticImportError`; with pydantic 2.0.3 (resolved as of 2023-07-18) the same |

**Scoring and limitations**

| Claim | Source |
|---|---|
| Total = passed / number of tests | [`backend/app/api/evaluations.py` L89](https://github.com/MaastrichtU-IDS/fair-enough/blob/0f167142be7cc3b3c03dea5ec8002b181a5b0a73/backend/app/api/evaluations.py#L89) and [L131](https://github.com/MaastrichtU-IDS/fair-enough/blob/0f167142be7cc3b3c03dea5ec8002b181a5b0a73/backend/app/api/evaluations.py#L131) |
| Failed tests stored as `"Error: ..."` | [`backend/app/api/evaluations.py` L289](https://github.com/MaastrichtU-IDS/fair-enough/blob/0f167142be7cc3b3c03dea5ec8002b181a5b0a73/backend/app/api/evaluations.py#L289) |
| 20 parallel workers, 100 s timeout, `verify=False` | [`backend/app/api/evaluations.py` L61](https://github.com/MaastrichtU-IDS/fair-enough/blob/0f167142be7cc3b3c03dea5ec8002b181a5b0a73/backend/app/api/evaluations.py#L61), [L258](https://github.com/MaastrichtU-IDS/fair-enough/blob/0f167142be7cc3b3c03dea5ec8002b181a5b0a73/backend/app/api/evaluations.py#L258) |
| Score capped at 1 per test | `fair_test/fair_test_evaluation.py` `success()` in fair-test 0.1.4 (`if self.score >= 1: bonus`) |
| i2-known downloads the LOV list without error handling | [`metrics/i2_fair_vocabularies_known.py` L27](https://github.com/MaastrichtU-IDS/fair-enough-metrics/blob/dad29ef1f99f5e01a76799d909e538565ae2ed4e/metrics/i2_fair_vocabularies_known.py#L27) and [L60](https://github.com/MaastrichtU-IDS/fair-enough-metrics/blob/dad29ef1f99f5e01a76799d909e538565ae2ed4e/metrics/i2_fair_vocabularies_known.py#L60) (`requests.get(lov_api).json()`) |
| LOV REST API returns 404 | Measured by us (2026-10-20), from the PC and the container: `/api/v2/vocabulary/list`, `/api`, `/dataset/lov/` → 404 HTML; `/sparql` → 200 |
| f4 passes when the DOI is in DataCite | [`metrics/f4_searchable.py` L48](https://github.com/MaastrichtU-IDS/fair-enough-metrics/blob/dad29ef1f99f5e01a76799d909e538565ae2ed4e/metrics/f4_searchable.py#L48) (DataCite API) and [L92](https://github.com/MaastrichtU-IDS/fair-enough-metrics/blob/dad29ef1f99f5e01a76799d909e538565ae2ed4e/metrics/f4_searchable.py#L92) (`eval.success`); `descriptions[0]` read unchecked at [L88](https://github.com/MaastrichtU-IDS/fair-enough-metrics/blob/dad29ef1f99f5e01a76799d909e538565ae2ed4e/metrics/f4_searchable.py#L88); Google/Bing keys at [L151](https://github.com/MaastrichtU-IDS/fair-enough-metrics/blob/dad29ef1f99f5e01a76799d909e538565ae2ed4e/metrics/f4_searchable.py#L151), [L187](https://github.com/MaastrichtU-IDS/fair-enough-metrics/blob/dad29ef1f99f5e01a76799d909e538565ae2ed4e/metrics/f4_searchable.py#L187) |
