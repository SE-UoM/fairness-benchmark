# FAIR-Checker (self-hosted) for the RAISE FAIR benchmarker

Local FAIR-Checker **v1.3.4** (12 metrics, 0/1/2 each) in Docker, with MongoDB.

## Quick start

Requirements: Git and Docker (Docker Desktop running).

```powershell
cd tools\fair-checker-setup
.\start.bat           # Windows
./start.sh            # Linux / macOS / Git Bash
```

The start script:
1. clones FAIR-Checker v1.3.4 into `tools/fair-checker/` if it is missing (git-ignored), with sparse checkout (see Notes);
2. creates `.env` from `.env.example` if it is missing, and warns if the BioPortal API key is empty;
3. runs `docker compose up -d --build` (first build ≈ 5 min);
4. waits until the API answers and prints the URLs.

Stop: `docker compose down`. MongoDB data is kept in the `fair-checker-mongo-data` volume (`docker compose down -v` deletes it). To start all four tools together, see [`../README.md`](../README.md).

**BioPortal API key (required):** get a free key at https://bioportal.bioontology.org/accounts/new (Account settings → API key), put it in `.env` as `BIOPORTAL_APIKEY=...` (no quotes), then `docker compose up -d` (`restart` does not re-read `.env`). **Without it, F2B, I2 and R13 always score 2**: a term only counts as unknown when OLS, LOV *and* BioPortal all answer "no", and without a key BioPortal answers 401, which FAIR-Checker treats as "unreachable", never "no". The same happens to any term whenever one of the three registries is down.

## Version

| Repo | Version | Why |
|---|---|---|
| [IFB-ElixirFr/FAIR-checker](https://github.com/IFB-ElixirFr/FAIR-checker) | tag `v1.3.4` (`b8868db`, 2026-09-08) | Latest release, citable. Decision 2026-10-20 |

`main` has 49 unreleased commits after v1.3.4 (25 Sep – 1 Oct 2026) that change scoring: F2B/I2/R13 also query AgroPortal and EarthPortal and `skos:Concept`; F1B gives weak points for PURLs; metadata harvesting changed; thread-safety fix for SPARQL parsing. We don't use them. **Send requests one at a time** (v1.3.4 lacks the thread-safety fix).

## Layout

```
tools/
├── fair-checker/            upstream clone, tag v1.3.4 (git-ignored, created by start script)
└── fair-checker-setup/      committed: our Docker setup
    ├── start.bat / start.sh clone if needed + .env + docker compose up
    ├── Dockerfile           builds raise/fair-checker:1.3.4
    ├── docker-compose.yml   fair-checker + mongo:6.0 (shared network)
    ├── run_web.py           starts the same app on 0.0.0.0, debugger off
    ├── constraints.txt      exact dependency versions (79 packages)
    ├── .env.example         BIOPORTAL_APIKEY template; .env is git-ignored
    ├── test-fair-checker.ps1  run one DOI/URL, save JSON to results/
    └── results/
```

## Endpoints

- `GET http://127.0.0.1:5000/api/check/legacy/metrics_all?url=<DOI or URL>` → JSON list of 12 `{metric, score, target_uri, eval_time, recommendation, comment}`
- `GET http://127.0.0.1:5000/api/check/metrics_all?url=...` → same as JSON-LD (DQV)
- `GET http://127.0.0.1:5000/api/check/metric_<TAG>?url=...` → one metric
- Swagger UI: `http://127.0.0.1:5000/swagger`
- No login: the port is bound to 127.0.0.1 only.

## Run an assessment

```powershell
powershell -ExecutionPolicy Bypass -File test-fair-checker.ps1 -Doi 10.5281/zenodo.8435696
powershell -ExecutionPolicy Bypass -File test-fair-checker.ps1 -Url https://example.org/dataset
```

Prints the 12 scores and the total, using FAIR-Checker's own web-UI formula: sum / (2 × 12) × 100 (the API returns no total). Per F/A/I/R: the same formula over that principle's metrics.

## Differences from upstream

| | Upstream | Ours |
|---|---|---|
| Image | `Dockerfile` marked "TO BE UPDATED" (Ubuntu 18.04, files that no longer exist) | `python:3.12-slim` + git + Chromium (Playwright) |
| Dependencies | No lock file (Poetry, `package-mode = false`) | Installed from `pyproject.toml`, pinned by `constraints.txt` (`pip freeze` of the first working build) |
| Server | `python app.py --web` → host `127.0.0.1`, `debug=True` | `run_web.py`: same `app` object, host `0.0.0.0`, debug off |
| MongoDB | `MongoClient()` with no address → `localhost:27017` | `mongo:6.0` container; FAIR-Checker shares its network (`network_mode: service:mongo`) so `localhost` reaches it |
| Config | `FAIR_CHECKER_ENV` | `development` (production config points result URLs to the public site) |

No change to FAIR-Checker's code or metrics.

## First test (Zenodo, `10.5281/zenodo.8435696`)

| | FAIR | F / A / I / R | F2B, I2, R13 |
|---|---|---|---|
| **With BioPortal key** (valid setup) | **70.83 %** | 75 / 100 / 33.33 / 83.33 | 1, 1, 1 |
| Without key (invalid) | 83.33 % | 87.5 / 100 / 50 / 100 | 2, 2, 2 |

With the key: `F1A:2 F1B:2 F2A:1 F2B:1 A11:2 A12:2 I1:1 I2:1 I3:0 R11:2 R12:2 R13:1`, ~61 s. The strong check fails on `schema:identifierType` and `schema:periodical`, which none of OLS, LOV or BioPortal knows (from the container log; FAIR-Checker does not put this in the result).

F-UJI: 88.46 %, FAIR EVA: 68.33 % for the same DOI.

## Known limitations kept as-is

| Item | Effect |
|---|---|
| **I3 off-by-one** | Description and message say "at least 3 different domains", code requires `> 3`. This record has exactly 3 → I3 = 0 ("Less than 3 different domains were found in metadata (3)") |
| **Duplicate metrics** | I1 = F2A, I2 = F2B, R13 = F2B (same code). Only 9 independent signals out of 12 |
| **Cache** | Scores are cached 60 s and harvested RDF 10 min per URL. A repeated request within that window is not a new assessment, and cached metrics come back **without their name** (`metric` empty). `test-fair-checker.ps1` fills names from the fixed order and warns. For repeated runs: wait > 10 min, or `docker compose restart fair-checker` |
| **Registries** | F2B/I2/R13 query OLS → LOV → BioPortal only (not AgroPortal/EarthPortal, which `main` added later) |
| **Unreachable registry = known** | A term counts as unknown only if all three registries answer False; an error or timeout returns None and the term passes. Missing BioPortal key → F2B/I2/R13 always 2. A registry outage during a batch run inflates those three metrics for the affected records. Check the container log for `Cound not connect` |
| **Unknown terms not in the result** | Which terms failed F2B is only in the container log (`docker logs raise-fair-checker`), not in the JSON `comment` |
| **One failing metric fails the whole request** | When an exception escapes a metric, `evaluate()` logs it and returns nothing; `/legacy/metrics_all` then crashes on `None.get_metrics()` and answers **HTTP 500**, so all 12 scores of that DOI are lost. Exceptions are not cached, so a retry runs the metric again. This is what happens while LOV is down, see [LOV outage](#lov-outage-2026-10-22) |
| **Registry answers cached 7 days** | Every OLS / LOV / BioPortal answer per term is cached on disk for 168 h, including `None` ("unreachable"). A registry that was unreachable for a term keeps counting that term as known for a week, even after it is back. `docker compose down` + `up` (new container) clears the cache; `restart` does not |

## LOV outage (2026-10-22)

**Status: resolved 2026-10-23, FAIR-Checker unchanged (option 1).** LOV answers again. Its SPARQL endpoint moved to `https://lov.linkeddata.es/dataset/sparql`; the old URL FAIR-Checker calls redirects there (301), `requests` follows the redirect, and the answers are correct (`true` for `schema:Dataset`, `false` for an invented term). Checked the same day: the Zenodo reference scores `2 2 1 1 2 2 1 1 0 2 2 1`, identical to 2026-10-20, and `10.34740/kaggle/ds/697352` is assessed without error. Nothing was cached as "unreachable" during the outage (the connection errors were exceptions, which are not cached). The section stays because LOV can fail again.

LOV ([Linked Open Vocabularies](https://lov.linkeddata.es/), one of the three registries F2B/I2/R13 query) is unreachable since some time after 2026-10-20. Measured 2026-10-22, from this PC, from the FAIR-Checker container and from an outside network: the TCP connection opens and the server drops it before TLS completes (`curl` exit 35, `SSLEOFError` in Python). The whole `linkeddata.es` domain and `oeg.fi.upm.es` (the Ontology Engineering Group at Universidad Politécnica de Madrid, who run LOV) fail the same way; `www.upm.es` answers. On 2026-10-20 LOV's website and REST API already returned 404 but its SPARQL endpoint, the one FAIR-Checker uses, answered 200 (see [`../fair-enough-setup/README.md`](../fair-enough-setup/README.md#known-limitations-kept-as-is)). No announcement found; the only report is GitHub issue [pyvandenbussche/lov#84](https://github.com/pyvandenbussche/lov/issues/84) ("LOV website is down", 2026-06-30, no answer).

### Problem 1: LOV unreachable → every DOI fails

`ask_LOV` handles an LOV *answer* that isn't 200 (returns `None`), but not a connection error: `requests.get` raises, the exception escapes F2B, and the whole request returns HTTP 500 ([One failing metric fails the whole request](#known-limitations-kept-as-is)). The strong F2B check asks all three registries about every class and property in the metadata ([`inspect_onto_reg`](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/metrics/util.py#L447-L475)), so every DOI with any metadata reaches LOV unless the answer is still cached: on 2026-10-22 both `10.34740/kaggle/ds/697352` (`schema:Dataset`) and the reference `10.5281/zenodo.8435696` (`schema:CreativeWork`) returned 500. So **FAIR-Checker cannot assess anything while LOV is down.**

### Problem 2: if FAIR-Checker carries on without LOV, F2B/I2/R13 are inflated for a week

If the connection error were caught and returned as `None` (what `ask_LOV`'s own docstring promises: "None if registry is unreachable"), two existing behaviours combine:
- **Unreachable = known:** the strong F2B check counts a term as unknown only if OLS, LOV *and* BioPortal all answer "no"; `None` is not "no", so the term passes. F2B, and I2 and R13 which reuse it, score higher than with LOV up (for the Zenodo reference: 1 → 2 each, as measured without a BioPortal key on 2026-10-20).
- **Cached 7 days:** that `None` is cached per term for 168 h, so the inflation continues for a week after LOV is back unless the container is recreated.

### Options

| | 1. Change nothing (in effect) | 2. Patch `ask_LOV` to catch connection errors |
|---|---|---|
| While LOV is down | No FAIR-Checker data. `run_analysis.py --tool fair_checker` stops at the baseline (the reference DOI returns 500) with a clear error; nothing is saved | FAIR-Checker runs and returns all 12 scores |
| Score quality | Correct once LOV is back | F2B, I2, R13 inflated for every DOI assessed while LOV is down, and for 7 days after for the terms already looked up |
| If LOV fails during a run | Affected DOIs get error rows (HTTP 500) and are retried on the next run; the reference check also fails and pauses the run | The reference's F2B/I2/R13 rise to 2, so the reference check discards the batch and pauses the run, but the `None` answers are already cached |
| Code change | None | One `try/except` in the installed `metrics/util.py`, documented like the other changes |

**Before a run**, check that LOV answers (should print `200`; `-L` follows the redirect to the new endpoint):

```powershell
curl.exe -s -L -o NUL -m 30 -w "%{http_code}`n" "https://lov.linkeddata.es/dataset/lov/sparql?query=ASK+%7B+%3Chttp%3A%2F%2Fschema.org%2FDataset%3E+%3Fp+%3Fo+%7D"
```

## Notes

- **Sparse checkout:** upstream contains `static/images/IFB-HAUT-COULEUR-GRAND.png ` (name ends with a space). Windows cannot create it, and Git for Windows refuses it even before sparse rules apply, so the start scripts skip it and run that one checkout with `-c core.protectNTFS=false`. The file is an unused logo; the other 11,147 files are checked out.
- `start.bat` runs with delayed expansion, so the `!` in the sparse pattern is written `^!`.
- PowerShell 5.1 `ConvertFrom-Json` returns a JSON array as one object; `test-fair-checker.ps1` unrolls it.

## Sources

Code links point to tag [`v1.3.4`](https://github.com/IFB-ElixirFr/FAIR-checker/tree/b8868dbc9481cb6dbe349299f231f32ac7429acb).

**Publication**

- Gaignard, A., Rosnet, T., De Lamotte, F., Lefort, V., Devignes, M.-D. (2023). *FAIR-Checker: supporting digital resource findability and reuse with Knowledge Graphs and Semantic Web standards.* Journal of Biomedical Semantics 14, 7. https://doi.org/10.1186/s13326-023-00289-5

**Setup**

| Claim | Source |
|---|---|
| Server hard-codes 127.0.0.1 and `debug=True` | [`app.py` L2104](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/app.py#L2104) |
| App reads its version with `git.Repo(".")` | [`app.py` L322](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/app.py#L322) |
| MongoDB client with no address | [`metrics/Evaluation.py` L185](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/metrics/Evaluation.py#L185) |
| MongoDB 6.0 in the maintainers' environment | [`fc-mongodb-environment.yaml` L33](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/fc-mongodb-environment.yaml#L33) |
| No lock file / Poetry without package | [`pyproject.toml` L53](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/pyproject.toml#L53) (`package-mode = false`); no `poetry.lock` in the repo |
| BioPortal API key | [`config.py` L12](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/config.py#L12), used in [`metrics/util.py` L289](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/metrics/util.py#L289); 401 without it, seen in our logs (2026-10-20) |
| File name ending with a space | `static/images/IFB-HAUT-COULEUR-GRAND.png ` in the v1.3.4 tree; Windows checkout error `invalid path`, measured by us (2026-10-20) |
| Unreleased changes after v1.3.4 | [compare v1.3.4…cd2a3cf](https://github.com/IFB-ElixirFr/FAIR-checker/compare/v1.3.4...cd2a3cf), e.g. commit `f83ddd3` "enhance F2B_Impl to include AgroPortal and EarthPortal" |

**Scoring and limitations**

| Claim | Source |
|---|---|
| Unreachable registry returns None | `ask_BioPortal` [`metrics/util.py` L311](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/metrics/util.py#L311) (`return None` when status ≠ 200); same for OLS [L339](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/metrics/util.py#L339) and LOV [L367](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/metrics/util.py#L367) |
| A term is unknown only if all registries say False | `inspect_onto_reg` [`metrics/util.py` L447–454](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/metrics/util.py#L447-L454) (classes) and [L469–475](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/metrics/util.py#L469-L475) (properties): `all_false_rule = [... is False, ...]`; measured by us (2026-10-20): same record, F2B/I2/R13 = 2 without key, 1 with key |
| Registries queried: OLS → LOV → BioPortal | [`metrics/F2B_Impl.py` L62–70](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/metrics/F2B_Impl.py#L62-L70) |
| I3 requires more than 3 domains | [`metrics/I3_Impl.py` L50](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/metrics/I3_Impl.py#L50) (`len(domains) > 3`) vs description [L22](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/metrics/I3_Impl.py#L22) ("at least 3") |
| Duplicate metrics | [`metrics/I1_Impl.py` L24](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/metrics/I1_Impl.py#L24), [`metrics/I2_Impl.py` L24](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/metrics/I2_Impl.py#L24), [`metrics/R13_Impl.py` L24](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/metrics/R13_Impl.py#L24) ("Delegated to F2A/F2B") |
| Score cache 60 s | [`metrics/AbstractFAIRMetrics.py` L8](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/metrics/AbstractFAIRMetrics.py#L8); cache branch returns without setting the metric name, [L115–125](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/metrics/AbstractFAIRMetrics.py#L115-L125); observed by us (2026-10-20): 9 of 12 names empty on a repeat request |
| Harvested RDF cache 10 min | [`metrics/WebResource.py` L26](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/metrics/WebResource.py#L26) |
| A metric's exception fails the whole request | `evaluate()` catches, logs and returns nothing: [`metrics/AbstractFAIRMetrics.py` L145–146](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/metrics/AbstractFAIRMetrics.py#L145-L146); the route then calls `result.get_metrics()`: [`app.py` L570](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/app.py#L570). Measured by us (2026-10-22): HTTP 500, `AttributeError: 'NoneType' object has no attribute 'get_metrics'` in the container log |
| LOV connection errors not caught | `ask_LOV` [`metrics/util.py` L344–368](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/metrics/util.py#L344-L368): `requests.get(...)` with no `try` (and no timeout); docstring "None if registry is unreachable" |
| Registry answers cached 168 h | `@dcache.memoize(expire=ttl_cache_seconds)` on `ask_OLS` / `ask_LOV` / `ask_BioPortal` ([`metrics/util.py` L276, L315, L343](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/metrics/util.py#L343)); `ttl_cache_seconds` from `config.Config` `CACHE_CONTROLLED_VOCAB_TIMER = 168` hours ([`config.py` L20–22](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/config.py#L20-L22)) |
| LOV down | Measured by us (2026-10-22, see [LOV outage](#lov-outage-2026-10-22)); [pyvandenbussche/lov#84](https://github.com/pyvandenbussche/lov/issues/84) |
| Score stored as a string | [`metrics/Evaluation.py` L124–125](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/metrics/Evaluation.py#L124-L125) |
| Total = sum / (2 × n) × 100 | Web UI, [`templates/check.html` L299](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/templates/check.html#L299) (`aggregated_score*100/(2*n)`) |
