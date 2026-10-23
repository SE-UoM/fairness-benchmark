# FAIR EVA (self-hosted) for the RAISE FAIR benchmarker

Local FAIR EVA (41 RDA FAIR Data Maturity Model indicators) with the **oai_pmh** plugin, in Docker.

## Quick start

Requirements: Git and Docker (Docker Desktop running).

```powershell
cd tools\fair-eva-setup
.\start.bat           # Windows
./start.sh            # Linux / macOS / Git Bash
```

The start script:
1. clones the FAIR EVA core and the oai_pmh plugin at pinned commits if they are missing (both folders are in `.gitignore`);
2. runs `docker compose up -d --build` (first build ≈ 1–2 min);
3. waits until the API answers and prints the URLs.

Stop: `docker compose down`. To start all four tools together, see [`../README.md`](../README.md).

## Pinned versions

| Repo | Commit | Why |
|---|---|---|
| [IFCA-Advanced-Computing/FAIR_eva](https://github.com/IFCA-Advanced-Computing/FAIR_eva) | `dfdacbc` (2026-04-08) | Latest main. Release 4.0.0 is older and lacks the memory-leak fix (#282), which matters for long batch runs |
| [IFCA-Advanced-Computing/fair-eva-plugin-oai-pmh](https://github.com/IFCA-Advanced-Computing/fair-eva-plugin-oai-pmh) | `01e515a` (2025-10-03) | Latest; the plugin has no release tags |

To change: edit `CORE_SHA` / `PLUGIN_SHA` in both start scripts, delete the source folders, run the start script again.

## Layout

```
tools/
├── fair-eva/                   core (git-ignored, cloned by start script)
├── fair-eva-plugin-oai-pmh/    plugin (git-ignored, cloned by start script)
└── fair-eva-setup/             committed: our Docker setup
    ├── start.bat / start.sh    clone if needed + docker compose up
    ├── Dockerfile              builds raise/fair-eva:dfdacbc
    ├── docker-compose.yml
    ├── test-fair-eva.ps1       run one DOI, save JSON to results/, print weighted scores
    └── results/                JSON outputs
```

## Endpoints

- `POST http://127.0.0.1:9090/v1.0/rda/rda_all` (all 41 indicators)
- `POST http://127.0.0.1:9090/v1.0/rda/<indicator>` (one indicator, e.g. `rda_f1_01m`)
- `GET  http://127.0.0.1:9090/v1.0/endpoints` (installed plugins → `["oai_pmh"]`)
- Swagger UI: `http://127.0.0.1:9090/v1.0/ui/`
- No login: the port is bound to 127.0.0.1 only.

Request body (the DOI works directly as `id`; the plugin finds `oai:zenodo.org:<n>` itself):

```json
{ "id": "10.5281/zenodo.8435696", "repo": "oai_pmh", "api_endpoint": "https://zenodo.org/oai2d", "lang": "en" }
```

## Run an assessment

```powershell
powershell -ExecutionPolicy Bypass -File test-fair-eva.ps1 -Doi 10.5281/zenodo.8435696
powershell -ExecutionPolicy Bypass -File test-fair-eva.ps1 -Doi <doi> -Endpoint <other OAI-PMH base URL>
```

Prints the weighted score overall and per F/A/I/R, i.e. Σ(points × weight) / Σweight with weights 20/15/10 from the API. FAIR EVA's API returns no totals itself. The script also counts indicators that returned `[ERROR]` and excludes them, because their `points` value would be the previous indicator's. In this version such an entry never actually appears: an indicator that throws fails the whole request (see [Known limitations](#known-limitations-kept-as-is)).

## Differences from upstream

| | Upstream | Ours |
|---|---|---|
| Image | `Dockerfile` based on Ubuntu 20.04, references files that no longer exist | `python:3.12-slim`, core + plugin from the pinned local clones |
| Plugin install | Plugin depends on `fair_eva @ git+...main`, so pip resolution fails | Plugin installed with `--no-deps` on top of the pinned core |
| Server | `fair-eva` command listens on 127.0.0.1 only | `uvicorn fair_eva:app --host 0.0.0.0` inside the container |
| `static/` (FAIRsharing + IANA lists) | Looked up relative to the current folder | Copied into the container's working folder. Without it, I1-01D, R1.3-01M and R1.3-01D silently score 0 |
| pandas | Not pinned → pandas 3 gets installed, and `terms.found[k] = 1` in `api/utils.py` silently does nothing (Copy-on-Write), so F2-01M never finds any term | Pinned to `pandas<3` (2.3.3) |
| User-agent | `api/utils.py` sends a hard-coded 2014 Chrome 39 user-agent; **Zenodo answers 403** | Replaced at build time with `FAIR-EVA/dfdacbc (RAISE FAIR benchmark; +https://github.com/IFCA-Advanced-Computing/FAIR_eva)` (Zenodo answers 200). The build fails if the old string is not found |

These are the only changes to FAIR EVA's behaviour. The plugin's `config.ini` is used **as-is** (decision 2026-10-20), including its known problems below.

## Effect of the two fixes (Zenodo, `10.5281/zenodo.8435696`)

| | Upstream as-is | With the two fixes |
|---|---|---|
| FAIR | 53.33 % | **68.33 %** |
| F / A / I / R | 85.71 / 45.43 / 45.16 / 44.12 | 91.43 / 82.17 / 54.84 / 44.12 |
| Time | ~15 s | ~34 s (it now downloads the landing page and checks the data files) |

Indicators that changed (all others identical):

| Indicator | Before | After | Cause |
|---|---|---|---|
| F2-01M | 0 | 40 | pandas fix: `title`, `publisher`, `type`, `rights` are now found |
| A1-02M, A1-03M | 6.7 | 66.7 | user-agent fix: landing page now loads (200 instead of 403) |
| A1-03D, A1-04D, A1.1-01D | 0 | 100 | user-agent fix: data files are found on the landing page and are downloadable |
| I1-01D | 0 | 100 | user-agent fix: data files found, with known media types |

F-UJI gave 88.46 % for the same DOI.

## Known limitations kept as-is

Same value for every Zenodo record, so they add no variance between datasets. Report them, and consider excluding them in the agreement analysis.

| Indicator(s) | Value | Cause |
|---|---|---|
| F2-01M | max 40 | 6 of the plugin's 10 terms have qualifiers (`contributor.author`, `date.issued`, `relation.csic`, …), but the plugin never sets qualifiers when it parses `oai_dc`, so they can never match on any `oai_dc` repository |
| R1-01M, R1.3-01D, R1.3-02D | 0 | Typo in the plugin's `config.ini`: `['rigths','license']` |
| I1-02M, I1-02D | 0 | Zenodo's OAI-PMH endpoint does not expose an RDF metadata format to this plugin |
| A1-05D, R1.2-01M, R1.2-02M | 0 | Hard-coded in FAIR EVA's base class |
| A2-01M | 50 | Hard-coded |
| A1.2-01D, F4-01M | 100 | Hard-coded / always true once metadata is found |

Also kept as-is: **an indicator that throws fails the whole request.** FAIR EVA's `except` branch for indicators reuses the loop variable name for the exception and then fails itself with `KeyError`, so instead of an `[ERROR]` entry the DOI gets no result (see Sources).

And: **send requests one at a time.** Each request attaches its log collector to the plugin's shared logger ([`rda.py` L73–135](https://github.com/IFCA-Advanced-Computing/FAIR_eva/blob/dfdacbc59d1b62259bb0893afc9bc6d862ac4430/fair_eva/api/rda.py#L73-L135)), so simultaneous requests get each other's `evaluator_logs` (measured 2026-10-23 with two Zenodo DOIs: ~20 mentions of the other DOI in each response; none when run one after the other).

## Kaggle and Hugging Face DOIs

**FAIR EVA can't assess them with this setup.** Checked 2026-10-23 with `10.34740/kaggle/ds/697352` and `10.57967/hf/11054`. The analysis adapter exists but is not registered for this reason (see [`scripts/data_analysis/README.md`](../../scripts/data_analysis/README.md#fair-eva-adapter-only-not-registered)).

**Why:** the oai_pmh plugin first fetches the record's Dublin Core metadata from the OAI-PMH endpoint in `api_endpoint`. Zenodo's endpoint (`https://zenodo.org/oai2d`) only has Zenodo records: every identifier form the plugin tries gets 422, the metadata stays empty, and FAIR EVA answers **HTTP 400** `Error while initiating oai_pmh plugin: Problem accessing (meta)data from repository <https://zenodo.org/oai2d>`. No indicator runs.

**Other sources checked:**

| Source | Result |
|---|---|
| Kaggle's own OAI-PMH | None: `https://www.kaggle.com/oai?verb=Identify` → 404; no documentation of one |
| Hugging Face's own OAI-PMH | None: `https://huggingface.co/oai` is a user profile page. A [CLARIN forum thread](https://forum.clarin.eu/t/can-you-harvest-my-data-from-zenodo-dataverse-figshare-github-hugging-face/1490) says ML platforms like Hugging Face and Kaggle generally have no OAI-PMH endpoint (a forum post, not an official statement) |
| Other FAIR EVA plugins | Only for specific repositories (Digital.CSIC, DSpace 7, EPOS, GBIF, AI4OS). `signposting` exists only in the unmaintained `plugins.old/`, and neither Kaggle's nor Hugging Face's landing page has Signposting links (no `Link` header, no `<link rel=…>`) |
| FAIR EVA's endpoint discovery | `utils/smart_plugin.py` (web client only, not the API) looks the publisher up in the openarchives.org registry, which now returns an almost empty page |
| **DataCite's OAI-PMH** (`https://oai.datacite.org/oai`) | **Has both**: `GetRecord` with `identifier=doi:<doi>` returns the Dublin Core record (Kaggle in set `KAGGLE`; HF with publisher "Hugging Face"). But FAIR EVA still fails, see below |

**Why DataCite fails too:** the plugin tries five identifier forms in turn, and the third, `doi:<doi>`, is the one DataCite serves. The second, the bare DOI, makes DataCite answer HTTP 500 with an HTML page; the plugin parses every answer with `ET.fromstring` without a `try`, so it raises on that page and never reaches the third ([`plugin.py` L97–123](https://github.com/IFCA-Advanced-Computing/fair-eva-plugin-oai-pmh/blob/01e515a31c9e8b7972f389fb8eaa40b499d11994/fair_eva/plugin/oai_pmh/plugin.py#L97-L123)). Passing `doi:<doi>` as `id` doesn't help: the plugin normalizes it back to the bare DOI first (L71–76).

**Options (not decided):**
1. **DataCite + plugin fix:** `api_endpoint=https://oai.datacite.org/oai` and a patch so an identifier attempt whose answer isn't XML is skipped instead of aborting. Caveat: the metadata indicators then score DataCite's Dublin Core record, not Kaggle's/HF's own metadata (indicators that open the landing page or data files still follow the DOI). Needs testing on Kaggle, HF and the Zenodo reference.
2. **Leave FAIR EVA out** for this corpus.

## Sources

Code links point to the pinned commits: core [`dfdacbc`](https://github.com/IFCA-Advanced-Computing/FAIR_eva/tree/dfdacbc59d1b62259bb0893afc9bc6d862ac4430), plugin [`01e515a`](https://github.com/IFCA-Advanced-Computing/fair-eva-plugin-oai-pmh/tree/01e515a31c9e8b7972f389fb8eaa40b499d11994).

**Publications and specifications**

- Aguilar Gómez, F., Bernal, I. (2023). *FAIR EVA: Bringing institutional multidisciplinary repositories into the FAIR picture.* Scientific Data 10, 764. https://doi.org/10.1038/s41597-023-02652-8. Describes the 41 RDA indicators, the plugins and the weighted score Σ(Pᵢ·Wᵢ)/ΣWᵢ.
- RDA FAIR Data Maturity Model Working Group (2020). *FAIR Data Maturity Model. Specification and Guidelines* v1.0. https://doi.org/10.15497/rda00050. Defines the indicators FAIR EVA implements.
- pandas 3.0.0 release notes (21 Jan 2026), section "Consistent copy/view behaviour with Copy-on-Write": *"'chained assignment' (updating a DataFrame with multiple setitem steps) will stop working"*. https://pandas.pydata.org/docs/whatsnew/v3.0.0.html#consistent-copy-view-behaviour-with-copy-on-write

**Fix 1: pandas**

| Claim | Source |
|---|---|
| pandas is not pinned | [`pyproject.toml` L30](https://github.com/IFCA-Advanced-Computing/FAIR_eva/blob/dfdacbc59d1b62259bb0893afc9bc6d862ac4430/pyproject.toml#L30) (`"pandas"`), and `requirements.txt` (unpinned, last changed Nov 2025, before pandas 3.0) |
| The chained assignment that pandas 3 ignores | [`fair_eva/api/utils.py` L313](https://github.com/IFCA-Advanced-Computing/FAIR_eva/blob/dfdacbc59d1b62259bb0893afc9bc6d862ac4430/fair_eva/api/utils.py#L313) (`terms.found[k] = 1`) |
| Effect | Measured by us (2026-10-20), same record and config: pandas 3.0.6 → `title`, `publisher`, `type`, `rights` all `found = 0`; pandas 2.3.3 → all `found = 1` |

**Fix 2: user-agent**

| Claim | Source |
|---|---|
| Hard-coded Chrome 39 user-agent | [`fair_eva/api/utils.py` L433](https://github.com/IFCA-Advanced-Computing/FAIR_eva/blob/dfdacbc59d1b62259bb0893afc9bc6d862ac4430/fair_eva/api/utils.py#L433) in `find_dataset_file` ([L431](https://github.com/IFCA-Advanced-Computing/FAIR_eva/blob/dfdacbc59d1b62259bb0893afc9bc6d862ac4430/fair_eva/api/utils.py#L431)), [L482](https://github.com/IFCA-Advanced-Computing/FAIR_eva/blob/dfdacbc59d1b62259bb0893afc9bc6d862ac4430/fair_eva/api/utils.py#L482) in `metadata_human_accessibility` ([L477](https://github.com/IFCA-Advanced-Computing/FAIR_eva/blob/dfdacbc59d1b62259bb0893afc9bc6d862ac4430/fair_eva/api/utils.py#L477)) |
| Zenodo blocks it | Measured by us (2026-10-20), `GET http://doi.org/10.5281/zenodo.8435696` from the container: Chrome 39 UA → **403**; modern Chrome UA → 200; `FAIR-EVA/dfdacbc (...)` UA → 200 |

**Other changes in our setup**

| Claim | Source |
|---|---|
| Plugin requires the core from git `main` | [plugin `pyproject.toml` L26](https://github.com/IFCA-Advanced-Computing/fair-eva-plugin-oai-pmh/blob/01e515a31c9e8b7972f389fb8eaa40b499d11994/pyproject.toml#L26) |
| `fair-eva` command listens on 127.0.0.1 only | [`fair_eva/__init__.py` L37](https://github.com/IFCA-Advanced-Computing/FAIR_eva/blob/dfdacbc59d1b62259bb0893afc9bc6d862ac4430/fair_eva/__init__.py#L37) (`app.run(port=...)`, no host) |
| `static/` paths are relative to the working folder | [`fair_eva/config.ini` L10–15](https://github.com/IFCA-Advanced-Computing/FAIR_eva/blob/dfdacbc59d1b62259bb0893afc9bc6d862ac4430/fair_eva/config.ini#L10-L15) |
| Memory-leak fix after release 4.0.0 | Commit [`e6f542e`](https://github.com/IFCA-Advanced-Computing/FAIR_eva/commit/e6f542e) "Removing handler to avoid memory problems" (PR #282) |

**Scoring**

| Claim | Source |
|---|---|
| Weights 20 / 15 / 10 per indicator | `x-level` in [`fair_eva/fair-api.yaml`](https://github.com/IFCA-Advanced-Computing/FAIR_eva/blob/dfdacbc59d1b62259bb0893afc9bc6d862ac4430/fair_eva/fair-api.yaml#L112) |
| FAIR EVA's own total = Σ(points × weight) / Σweight | `calcpoints` in [`scripts/fair-eva.py` L121–147](https://github.com/IFCA-Advanced-Computing/FAIR_eva/blob/dfdacbc59d1b62259bb0893afc9bc6d862ac4430/scripts/fair-eva.py#L121-L147) |
| pass ≥ 75, indeterminate > 50 and < 75 | `test_status` in [`fair_eva/api/utils.py` L122](https://github.com/IFCA-Advanced-Computing/FAIR_eva/blob/dfdacbc59d1b62259bb0893afc9bc6d862ac4430/fair_eva/api/utils.py#L122) |
| `[ERROR]` indicators would keep the previous indicator's `points` | [`fair_eva/api/rda.py` L1493](https://github.com/IFCA-Advanced-Computing/FAIR_eva/blob/dfdacbc59d1b62259bb0893afc9bc6d862ac4430/fair_eva/api/rda.py#L1493) (`points` is not reset in the `except` branch) |
| An indicator that throws fails the whole request | The loop variable is `e` ([`rda.py` L1382](https://github.com/IFCA-Advanced-Computing/FAIR_eva/blob/dfdacbc59d1b62259bb0893afc9bc6d862ac4430/fair_eva/api/rda.py#L1382), `for e in documents["paths"]`) and the handler rebinds it (`except Exception as e`, [L1487](https://github.com/IFCA-Advanced-Computing/FAIR_eva/blob/dfdacbc59d1b62259bb0893afc9bc6d862ac4430/fair_eva/api/rda.py#L1487)), then reads `documents["paths"][e]["x-level"]` with the exception as key. Measured by us (2026-10-23): FAIR EVA's own `rda_all` with one indicator raising → `KeyError(RuntimeError(...))`, no `[ERROR]` entry |

**Known limitations kept as-is**

| Claim | Source |
|---|---|
| Qualified F2 terms in the plugin config | [plugin `config.ini` L18](https://github.com/IFCA-Advanced-Computing/fair-eva-plugin-oai-pmh/blob/01e515a31c9e8b7972f389fb8eaa40b499d11994/fair_eva/plugin/oai_pmh/config.ini#L18) |
| The plugin never sets a qualifier for `oai_dc` | [plugin `plugin.py` L234](https://github.com/IFCA-Advanced-Computing/fair-eva-plugin-oai-pmh/blob/01e515a31c9e8b7972f389fb8eaa40b499d11994/fair_eva/plugin/oai_pmh/plugin.py#L234) (`qualifier = None`) |
| `rigths` typo | [plugin `config.ini` L49](https://github.com/IFCA-Advanced-Computing/fair-eva-plugin-oai-pmh/blob/01e515a31c9e8b7972f389fb8eaa40b499d11994/fair_eva/plugin/oai_pmh/config.ini#L49) |
| Hard-coded indicators | `fair_eva/api/evaluator.py`: [F4-01M L532](https://github.com/IFCA-Advanced-Computing/FAIR_eva/blob/dfdacbc59d1b62259bb0893afc9bc6d862ac4430/fair_eva/api/evaluator.py#L532), [A1-05D L921](https://github.com/IFCA-Advanced-Computing/FAIR_eva/blob/dfdacbc59d1b62259bb0893afc9bc6d862ac4430/fair_eva/api/evaluator.py#L921), [A1.2-01D L1015](https://github.com/IFCA-Advanced-Computing/FAIR_eva/blob/dfdacbc59d1b62259bb0893afc9bc6d862ac4430/fair_eva/api/evaluator.py#L1015), [A2-01M L1047](https://github.com/IFCA-Advanced-Computing/FAIR_eva/blob/dfdacbc59d1b62259bb0893afc9bc6d862ac4430/fair_eva/api/evaluator.py#L1047) (`points = 50` at L1068), [R1.2-01M L1685](https://github.com/IFCA-Advanced-Computing/FAIR_eva/blob/dfdacbc59d1b62259bb0893afc9bc6d862ac4430/fair_eva/api/evaluator.py#L1685) |
