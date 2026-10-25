# Data analysis: assess DOIs with FAIR tools

Reads DOIs from a CSV or Parquet file, assesses each one with a FAIR tool running locally (`tools/*-setup`), and saves one row per DOI to a CSV or Parquet file.

Tools available: `fuji` ([F-UJI](#f-uji---tool-fuji)), `fair_enough` ([FAIR Enough](#fair-enough---tool-fair_enough)) and `fair_checker` ([FAIR-Checker](#fair-checker---tool-fair_checker)). The tool must be running first; see [`tools/README.md`](../../tools/README.md).

## Run

```powershell
python scripts/data_analysis/run_analysis.py --tool fuji --run pilot `
    --input scripts/data_acquisition/data/interim/datasets_latest.parquet --limit 1000
```

| Option | Default | Meaning |
|---|---|---|
| `--tool` | required | Which tool(s) to run (`fuji`, `fair_enough`, `fair_checker`), or `all` (see [All tools in one run](#all-tools-in-one-run)) |
| `--input` | required | `.csv` or `.parquet` file with the DOIs |
| `--run` | required | Run name: results go to `scripts/data_analysis/data/<RUN>/<tool>.parquet` (with `--shard K/N`: `<tool>_shardKofN.parquet`). One folder per experiment keeps its tools, shards, logs and merged file together |
| `--output` | the `--run` file | Another result file, `.parquet` or `.csv`, picked by extension |
| `--doi-column` | `doi` | Column of `--input` holding the DOIs |
| `--limit` | all | Only the first N DOIs of the input (of the shard, with `--shard`) |
| `--shard` | all | `K/N`: only the K-th of N disjoint subsets of the input, K from 1 (see [Running on several machines](#running-on-several-machines)) |
| `--workers` | 8 | Assessments running at the same time (see [Choosing `--workers`](#choosing---workers)). Lowered automatically for tools that can't run in parallel (`fair_checker`: 1) |
| `--batch-size` | 100 | DOIs per reference check and per saved part |
| `--consolidate-only` | | Only merge saved parts into the output, assess nothing |
| `--merge` | | Afterwards, run [`merge_results.py`](merge_results.py) on the run (see below) |

**Progress.** A line is logged every 30 s while a batch runs, and after each saved batch:

```
2026-10-24 13:22:33,906 - INFO - fuji - batch 3/10 | 245/1000 DOIs (24.50%), 2 errors | 33.8 DOIs/min | ETA 0:22:20
```

The speed and ETA cover the current run only, from its first DOI.

**Resuming.** Run the same command again. DOIs that already have a result are skipped, and DOIs that only have an error row are assessed again. Each DOI ends up with exactly one row: the latest.

### All tools in one run

```powershell
python scripts/data_analysis/run_analysis.py --tool all --run zenodo --shard 3/4 --merge `
    --input scripts/data_acquisition/data/zenodo_latest.csv
```

`--tool all` (or several names, `--tool fuji fair_enough`) starts one process per tool, all at the same time, with the same options. Each is a normal single-tool run: its own output file, lock, reference check, resume and `--workers` (FAIR-Checker still capped at 1), so the slowest tool doesn't hold the others back. Every log line carries the tool name. Ctrl+C stops all of them; re-run the same command to resume. `--output` isn't allowed here, and `--merge` runs once, after all tools have stopped.

The tools share the machine's public IP, so they also share Zenodo's and DataCite's rate limits (see [Running on several machines](#running-on-several-machines)).

## Merge all tools into one file

`run_analysis.py` writes one file per tool. [`merge_results.py`](merge_results.py) joins them on `doi` into one CSV or Parquet file, one row per DOI:

```powershell
python scripts/data_analysis/merge_results.py --run pilot --drop-json
python scripts/data_analysis/merge_results.py fuji.parquet fair_enough.csv --output merged.parquet
```

| Option | Default | Meaning |
|---|---|---|
| `--run` | | Run folder under `scripts/data_analysis/data/`; required unless input files and `--output` are given |
| input files | `data/<RUN>/<tool>.parquet` and `data/<RUN>/<tool>_shard*.parquet` of every registered tool that has them | `.csv` or `.parquet` result files, one per tool, in the column order wanted. A quoted glob (`"fuji_shard*.parquet"`) stacks one tool's shards |
| `--output` | `scripts/data_analysis/data/<RUN>/all_results.csv` | `.csv` or `.parquet`, picked by extension |
| `--drop-json` | | Leave out the `<tool>_results` columns (the full responses, ~80 KB per DOI for F-UJI alone), which make a CSV of the whole corpus several GB |

- **Full outer join:** a DOI assessed by only some tools still gets a row, with the other tools' columns empty. Rows are sorted by `doi`.
- **No renaming needed:** every column except `doi` already carries its tool's prefix (F-UJI's `resolved_url` and `normalized_object_identifier` exist only there), so the merged file has the same column names as the per-tool files.
- **Shards are stacked first:** a tool's shard files become one table before the join. A DOI found in two files of the same tool (e.g. a full run and its shards both given) stops the merge, since the join would duplicate it.
- FAIR EVA isn't registered, so it's only included when its file is named.

## Running on several machines

Split the input into N disjoint shards and run one per machine (or per tool instance), each with the same input file:

```powershell
# machine 1 of 4                                    # machine 2 of 4, and so on
python scripts/data_analysis/run_analysis.py --tool fuji `
    --run zenodo --input scripts/data_acquisition/data/zenodo_latest.csv --shard 1/4
```

- **Which DOIs:** a DOI is in shard K when `md5(doi) mod N = K - 1`. md5 gives the same answer on every machine and DuckDB version, so the shards never overlap, and together they cover the input. On `zenodo_latest.csv`, 4 shards hold 163,474–164,229 DOIs each.
- **Each shard is its own run:** its own output (`data/<RUN>/<tool>_shardKofN.parquet`), lock and resume. Re-run the same command to resume a shard.
- **Collecting:** copy every machine's shard files into `scripts/data_analysis/data/<RUN>/` and run `merge_results.py --run <RUN>`; it stacks each tool's shards, then joins the tools.
- **Keep N fixed** for a whole analysis: shard 1/4 and shard 1/8 are different subsets.
- **Remote limits are shared:** machines behind the same public IP share Zenodo's and DataCite's rate limits, so more shards there mean more throttled (discarded) batches, not more speed. More shards help where the tool itself is the bottleneck: FAIR-Checker and FAIR EVA handle one request per instance, so run several instances, each with its own shard and `FAIR_CHECKER_URL` / `FAIR_EVA_URL`.

## How it works

The run has three stages, each its own module, plus one adapter per tool:

| Stage | Module | Does |
|---|---|---|
| Acquire | [`acquire.py`](acquire.py) | Reads the DOIs with DuckDB (only the selected rows reach Python), removes empty values and duplicates, applies `--limit`, and skips DOIs already done |
| Process | [`process.py`](process.py) | Assesses DOIs in batches, `--workers` at a time, with the reference check below. A DOI that fails gets an error row; the run continues |
| Save | [`save.py`](save.py) | Writes each verified batch to `<output>.parts/`, then merges everything into `<output>` at the end |
| Tool | [`tools/`](tools/) | One adapter per tool, implementing [`tools/base.py`](tools/base.py): `assess(doi)` calls the tool, `to_row(doi, raw)` turns its response into a row |

**Reference check.** Remote servers (Zenodo, DataCite, doi.org) can rate-limit the tool when we assess many DOIs at once. F-UJI doesn't report this as an error: a blocked page just looks like missing metadata, and the score drops. To catch it:
- Before the first DOI, the tool's reference DOI is assessed alone. Its score (for FAIR-Checker, which has no total: all 12 metric scores) is the run's **baseline**. If this fails (tool not running, wrong credentials), the run stops.
- Every batch also assesses the reference DOI, as its last job.
- **If the reference matches the baseline,** the batch is saved.
- **If it doesn't,** the whole batch is thrown away and the workers are halved (at least 1). It re-checks the reference alone every 60 s until it matches again, then redoes the batch. Each batch that passes doubles the workers again, up to `--workers`, so the run settles near the load the remote servers accept.
- The run stops after 10 failed re-checks, or after the same batch fails 3 times. Batches saved before that are kept.

What it doesn't catch:
- throttling that only hits repositories other than the reference DOI's (Zenodo for F-UJI)
- a batch throttled only at its start, if throttling ended before the reference ran

**Interrupting.**
- **Ctrl+C:** discards the current batch, which hasn't been verified yet, and merges what was saved. At most `--batch-size` DOIs of work are lost, and they're redone next run.
- **Hard kill:** leaves `<output>.parts/` (merged by the next run or `--consolidate-only`) and `<output>.lock`.

**Lock.** A run holds `<output>.lock` for as long as it runs, so two runs can't write the same output. If a run was killed, delete the lock file by hand. The error message names it.

## Choosing `--workers`

Measured on 2026-10-21 with F-UJI. The same 50 DOIs (`--limit 50` of `datasets_latest.parquet`), one batch each:

| Workers | Time | DOIs/min | Errors | Reference check |
|---|---|---|---|---|
| 1 | 376 s | 8.3 | 0 | passed |
| 2 | 186 s | 17.3 | 0 | passed |
| 4 | 123 s | 27.4 | 0 | passed |
| 8 | 103 s | 34.0 | 0 | passed |

- **Scores were identical at 2, 4 and 8 workers,** for every DOI and every `fuji_score_percent_*` column.
- **The 1-worker run differed on one DOI.** `10.57451/lhd.a.nb2pwr.49821.1` scored I1 0 instead of 100 (FAIR 57.69 instead of 65.38). That's a remote glitch, not concurrency: the parallel runs agree with each other and with the neighbouring DOIs of the same series.
- **The default is 8,** the fastest setting.
- **Caveat:** 48 of these 50 DOIs are from one repository (NIFS), so this doesn't show how Zenodo or DataCite react to 8 parallel requests. If they throttle, the reference check discards the batch and halves the workers until batches pass again.

## Notes

- **Prefer Parquet.** `fuji_results`, `fair_enough_results` and `fair_checker_results` hold the full response (~80 KB per DOI as JSON for F-UJI). Parquet compresses it heavily; CSV doesn't.
- **Results are a snapshot of the live web.** The tool reads the repository's pages as they are at run time, so the same DOI can score differently on another day. `fuji_assessed_at` records when each DOI was assessed.
- **Joining with the input:** every tool's output has `doi`, so join on it, e.g. in DuckDB: `SELECT * FROM 'datasets_latest.parquet' d JOIN 'data/pilot/fuji.parquet' f USING (doi)`.
- **Adding a tool:**
  1. Write `tools/<name>.py` implementing [`FairTool`](tools/base.py).
  2. Register it in [`tools/__init__.py`](tools/__init__.py).
  3. Add a `### Columns: <name>` section below. `tests/test_fuji.py` checks that every registered tool's columns are documented.

Tests: `pytest scripts/data_analysis/tests`

## F-UJI (`--tool fuji`)

- **API:** `http://127.0.0.1:1071/fuji/api/v1/evaluate` (override with the `FUJI_URL` environment variable). Credentials `FUJI_USER` / `FUJI_PASSWORD` come from `tools/fuji-setup/.env`.
- **Request:** `metric_version=metrics_v0.8`, `use_datacite=true`, `use_headless=true`, `test_debug=true` (the same as `tools/fuji-setup/test-fuji.ps1`), with a 900 s timeout.
- **Reference DOI:** `10.5281/zenodo.8435696`, compared on `fuji_score_percent_fair` (88.46 in our reference result).
- **What the fields mean:** [`tools/fuji-setup/results/fuji-results-details.md`](../../tools/fuji-setup/results/fuji-results-details.md).
- **Score column names:** `<K>` is an F-UJI summary key: a letter (`F`, `A`, `I`, `R`), a sub-principle such as `A1.1`, or `FAIR` overall. In the column name it is lowercased with `.` replaced by `_`.

**Error rows** have only `doi` and `fuji_error` set. That happens on a non-200 status, a timeout, a connection error, a body that isn't JSON, or a response without `summary`.

### Columns: fuji

| Column | Type | Meaning |
|---|---|---|
| `doi` | string | The DOI as read from the input |
| `normalized_object_identifier` | string | The identifier as F-UJI normalized it (`request.normalized_object_identifier`) |
| `resolved_url` | string | Where the DOI resolved to |
| `fuji_metric_specification` | string | DOI of the metric specification used |
| `fuji_metric_version` | string | Metric version (`0.8`) |
| `fuji_software_version` | string | F-UJI version (`4.0.1`) |
| `fuji_total_metrics` | number | Number of metrics assessed (17) |
| `fuji_assessed_at` | string | When F-UJI started the assessment (`start_timestamp`, UTC) |
| `fuji_score_earned_f` | number | Points earned under `F` |
| `fuji_score_earned_a` | number | Points earned under `A` |
| `fuji_score_earned_i` | number | Points earned under `I` |
| `fuji_score_earned_r` | number | Points earned under `R` |
| `fuji_score_earned_f1` | number | Points earned under `F1` |
| `fuji_score_earned_f2` | number | Points earned under `F2` |
| `fuji_score_earned_f3` | number | Points earned under `F3` |
| `fuji_score_earned_f4` | number | Points earned under `F4` |
| `fuji_score_earned_a1` | number | Points earned under `A1` |
| `fuji_score_earned_a1_1` | number | Points earned under `A1.1` |
| `fuji_score_earned_a1_2` | number | Points earned under `A1.2` |
| `fuji_score_earned_i1` | number | Points earned under `I1` |
| `fuji_score_earned_i2` | number | Points earned under `I2` |
| `fuji_score_earned_i3` | number | Points earned under `I3` |
| `fuji_score_earned_r1` | number | Points earned under `R1` |
| `fuji_score_earned_r1_1` | number | Points earned under `R1.1` |
| `fuji_score_earned_r1_2` | number | Points earned under `R1.2` |
| `fuji_score_earned_r1_3` | number | Points earned under `R1.3` |
| `fuji_score_earned_fair` | number | Points earned over all metrics |
| `fuji_score_percent_f` | number | Points earned / maximum × 100 for `F` |
| `fuji_score_percent_a` | number | Points earned / maximum × 100 for `A` |
| `fuji_score_percent_i` | number | Points earned / maximum × 100 for `I` |
| `fuji_score_percent_r` | number | Points earned / maximum × 100 for `R` |
| `fuji_score_percent_f1` | number | Points earned / maximum × 100 for `F1` |
| `fuji_score_percent_f2` | number | Points earned / maximum × 100 for `F2` |
| `fuji_score_percent_f3` | number | Points earned / maximum × 100 for `F3` |
| `fuji_score_percent_f4` | number | Points earned / maximum × 100 for `F4` |
| `fuji_score_percent_a1` | number | Points earned / maximum × 100 for `A1` |
| `fuji_score_percent_a1_1` | number | Points earned / maximum × 100 for `A1.1` |
| `fuji_score_percent_a1_2` | number | Points earned / maximum × 100 for `A1.2` |
| `fuji_score_percent_i1` | number | Points earned / maximum × 100 for `I1` |
| `fuji_score_percent_i2` | number | Points earned / maximum × 100 for `I2` |
| `fuji_score_percent_i3` | number | Points earned / maximum × 100 for `I3` |
| `fuji_score_percent_r1` | number | Points earned / maximum × 100 for `R1` |
| `fuji_score_percent_r1_1` | number | Points earned / maximum × 100 for `R1.1` |
| `fuji_score_percent_r1_2` | number | Points earned / maximum × 100 for `R1.2` |
| `fuji_score_percent_r1_3` | number | Points earned / maximum × 100 for `R1.3` |
| `fuji_score_percent_fair` | number | Points earned / maximum × 100 over all metrics; the headline FAIR score |
| `fuji_maturity_f` | number | Maturity 0–3 for `F` |
| `fuji_maturity_a` | number | Maturity 0–3 for `A` |
| `fuji_maturity_i` | number | Maturity 0–3 for `I` |
| `fuji_maturity_r` | number | Maturity 0–3 for `R` |
| `fuji_maturity_f1` | number | Maturity 0–3 for `F1` |
| `fuji_maturity_f2` | number | Maturity 0–3 for `F2` |
| `fuji_maturity_f3` | number | Maturity 0–3 for `F3` |
| `fuji_maturity_f4` | number | Maturity 0–3 for `F4` |
| `fuji_maturity_a1` | number | Maturity 0–3 for `A1` |
| `fuji_maturity_a1_1` | number | Maturity 0–3 for `A1.1` |
| `fuji_maturity_a1_2` | number | Maturity 0–3 for `A1.2` |
| `fuji_maturity_i1` | number | Maturity 0–3 for `I1` |
| `fuji_maturity_i2` | number | Maturity 0–3 for `I2` |
| `fuji_maturity_i3` | number | Maturity 0–3 for `I3` |
| `fuji_maturity_r1` | number | Maturity 0–3 for `R1` |
| `fuji_maturity_r1_1` | number | Maturity 0–3 for `R1.1` |
| `fuji_maturity_r1_2` | number | Maturity 0–3 for `R1.2` |
| `fuji_maturity_r1_3` | number | Maturity 0–3 for `R1.3` |
| `fuji_maturity_fair` | number | Mean maturity of `F`, `A`, `I`, `R` (can be fractional, e.g. 2.5) |
| `fuji_results` | string | The full F-UJI response as JSON |
| `fuji_error` | string | Empty on success, otherwise why the assessment failed |

## FAIR Enough (`--tool fair_enough`)

- **API:** `http://127.0.0.1:8100/evaluations` (override with the `FAIR_ENOUGH_URL` environment variable). No login.
- **Request:** `{"subject": "https://doi.org/<doi>", "collection": "raise-local-data"}` (the same as `tools/fair-enough-setup/test-fair-enough.ps1`), with a 900 s timeout. Always `raise-local-data`: FAIR Enough's other collections send every test to public servers.
- **Reference DOI:** `10.5281/zenodo.8435696`, compared on `fair_enough_total` (63.64 in our reference result).
- **What it scores:** 22 tests, each 0 or 1. The API returns only the overall score, no F/A/I/R totals ([`evaluations.py`](https://github.com/MaastrichtU-IDS/fair-enough/blob/0f167142be7cc3b3c03dea5ec8002b181a5b0a73/backend/app/api/evaluations.py#L129-L131)). Each test's result and log are in `fair_enough_results` under `contains`. Known issues with single tests: [`tools/fair-enough-setup/README.md`](../../tools/fair-enough-setup/README.md#known-limitations-kept-as-is).
- **A test that errors counts as 0** (FAIR Enough stores it as the string `"Error: ..."` under `contains`), so it doesn't make the row an error row.

**Error rows** have only `doi` and `fair_enough_error` set. That happens on a status other than 200/201, a timeout, a connection error, a body that isn't JSON, or a response without `score_percent`.

### Columns: fair_enough

| Column | Type | Meaning |
|---|---|---|
| `doi` | string | The DOI as read from the input |
| `fair_enough_score` | number | Tests passed (`score`) |
| `fair_enough_max` | number | Tests run (`score_max`, 22) |
| `fair_enough_total` | number | `fair_enough_score` / `fair_enough_max` × 100 (`score_percent`); the headline FAIR score |
| `fair_enough_results` | string | The full FAIR Enough response as JSON |
| `fair_enough_error` | string | Empty on success, otherwise why the assessment failed |

## FAIR-Checker (`--tool fair_checker`)

> **Needs LOV.** While LOV (one of the vocabulary registries F2B/I2/R13 query) is unreachable, FAIR-Checker answers HTTP 500 for every DOI, the reference included, so the run stops at the baseline. This happened on 2026-10-22 and was over on 2026-10-23. Details and a one-line check before a run: [`tools/fair-checker-setup/README.md`](../../tools/fair-checker-setup/README.md#lov-outage-2026-10-22).

- **API:** `GET http://127.0.0.1:5000/api/check/legacy/metrics_all?url=https://doi.org/<doi>` (override with the `FAIR_CHECKER_URL` environment variable; the same as `tools/fair-checker-setup/test-fair-checker.ps1`), with a 900 s timeout. No login. ~35–60 s per DOI.
- **One request at a time.** FAIR-Checker 1.3.4 shares one object per metric between requests ([`app.py` L561–564](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/app.py#L561-L564)), so parallel requests mix up their results. `--workers` is lowered to 1.
- **What it scores:** 12 metrics, each 0, 1 (weak) or 2 (strong). The API returns no total, and none is computed here. Each metric's recommendation and log are in `fair_checker_results`. Duplicates: I1 = F2A, I2 = F2B, R13 = F2B (same code). Other known issues: [`tools/fair-checker-setup/README.md`](../../tools/fair-checker-setup/README.md#known-limitations-kept-as-is).
- **Metrics are mapped by position.** The API always returns them in the order below ([`FAIRMetricsFactory.py` L40–53](https://github.com/IFB-ElixirFr/FAIR-checker/blob/b8868dbc9481cb6dbe349299f231f32ac7429acb/metrics/FAIRMetricsFactory.py#L40-L53)), but results from its cache (same URL within 60 s) come back with an empty `metric` name. A name that is present and doesn't match its position makes the row an error row.
- **Reference DOI:** `10.5281/zenodo.8435696`, compared on all 12 metric columns (F1A…R13 = `2 2 1 1 2 2 1 1 0 2 2 1` in our reference result). Its harvested page is cached 10 min, so in a run shorter than that the reference check re-uses the same page and can't catch throttling.

**Error rows** have only `doi` and `fair_checker_error` set. That happens on a non-200 status (including the 500 FAIR-Checker answers when any one metric fails, e.g. while LOV is down), a timeout, a connection error, a body that isn't JSON, a response that isn't a list of 12 metrics, or a metric name in the wrong position.

### Columns: fair_checker

| Column | Type | Meaning |
|---|---|---|
| `doi` | string | The DOI as read from the input |
| `fair_checker_f1a_metric` | number | F1A "Unique IDs": 0 / 1 / 2 |
| `fair_checker_f1b_metric` | number | F1B "Persistent IDs": 0 / 1 / 2 |
| `fair_checker_f2a_metric` | number | F2A "Structured metadata": 0 / 1 / 2 |
| `fair_checker_f2b_metric` | number | F2B "Shared vocabularies for metadata": 0 / 1 / 2. Needs LOV |
| `fair_checker_a11_metric` | number | A1.1 "Open resolution protocol": 0 / 1 / 2 |
| `fair_checker_a12_metric` | number | A1.2 "Authorisation procedure or access rights": 0 / 1 / 2 |
| `fair_checker_i1_metric` | number | I1 "Machine readable format" (same code as F2A): 0 / 1 / 2 |
| `fair_checker_i2_metric` | number | I2 "Use shared ontologies" (same code as F2B): 0 / 1 / 2 |
| `fair_checker_i3_metric` | number | I3 "External links": 0 / 1 / 2 |
| `fair_checker_r11_metric` | number | R1.1 "Metadata includes license": 0 / 1 / 2 |
| `fair_checker_r12_metric` | number | R1.2 "Metadata includes provenance": 0 / 1 / 2 |
| `fair_checker_r13_metric` | number | R1.3 "Community standards" (same code as F2B): 0 / 1 / 2 |
| `fair_checker_results` | string | The full FAIR-Checker response (the list of 12 metrics) as JSON |
| `fair_checker_error` | string | Empty on success, otherwise why the assessment failed |

## FAIR EVA (adapter only, not registered)

> **Not available as `--tool` yet.** The adapter ([`tools/fair_eva.py`](tools/fair_eva.py)) is written and tested but not registered in [`tools/__init__.py`](tools/__init__.py), because FAIR EVA can't assess this corpus: it reads a record's metadata over OAI-PMH, and neither Kaggle nor Hugging Face has an OAI-PMH endpoint. With Zenodo's endpoint every Kaggle/HF DOI fails with HTTP 400 (`Problem accessing (meta)data from repository`). Details and the one route found (DataCite's OAI-PMH endpoint, which needs a plugin fix): [`tools/fair-eva-setup/README.md`](../../tools/fair-eva-setup/README.md#kaggle-and-hugging-face-dois). To enable it: add `"fair_eva": FairEvaTool` to `TOOLS`.

- **API:** `POST http://127.0.0.1:9090/v1.0/rda/rda_all` (override with `FAIR_EVA_URL`) with `{"id": "<doi>", "repo": "oai_pmh", "api_endpoint": "https://zenodo.org/oai2d", "lang": "en"}` (the same as `tools/fair-eva-setup/test-fair-eva.ps1`; override the OAI-PMH endpoint with `FAIR_EVA_OAI_ENDPOINT`), with a 900 s timeout. No login.
- **What it scores:** 41 RDA indicators under `findable` (7), `accessible` (12), `interoperable` (12) and `reusable` (10), each with `earned` points (0–100) out of `total` (100). The API returns no total, and none is computed here. Each indicator's weight, status and messages are in `fair_eva_results`. Indicators with the same value for every record: [`tools/fair-eva-setup/README.md`](../../tools/fair-eva-setup/README.md#known-limitations-kept-as-is).
- **`[ERROR]` indicators:** FAIR EVA's code would rename a failing indicator `[ERROR] - ...` and give it the previous indicator's points, so the adapter leaves both columns empty for it. In the pinned version this never happens: a failing indicator fails the whole request, which becomes an error row.
- **Reference DOI:** `10.5281/zenodo.8435696`, compared on all 41 `_earned` columns.
- **Concurrency:** One request at a time (`--workers` is lowered to 1). Each request attaches its log collector to the plugin's shared logger ([`rda.py` L73–135](https://github.com/IFCA-Advanced-Computing/FAIR_eva/blob/dfdacbc59d1b62259bb0893afc9bc6d862ac4430/fair_eva/api/rda.py#L73-L135)), so two simultaneous requests get each other's `evaluator_logs` (measured 2026-10-23: ~20 mentions of the other DOI in each). Whether scores are affected too couldn't be told that day: Zenodo was slow (4–7 min per DOI instead of ~34 s), and the data-file indicators (A1-03D, A1-04D, A1.1-01D, I1-01D) flipped between 0 and 100 even in runs one at a time. When that happens the reference check pauses the run, as intended.

**Error rows** have only `doi` and `fair_eva_error` set. That happens on a non-200 status (400 when the OAI-PMH endpoint has no record for the DOI, 500 when any indicator fails), a timeout, a connection error, a body that isn't JSON, or a response missing any of the 41 indicators.

### Columns: fair_eva

`tests/test_fair_eva.py` checks this table, since the adapter isn't registered.

| Column | Type | Meaning |
|---|---|---|
| `doi` | string | The DOI as read from the input |
| `fair_eva_findable_rda_f1_01d_earned` | number | RDA F1-01D: points earned, 0–100 |
| `fair_eva_findable_rda_f1_01d_total` | number | RDA F1-01D: maximum points (100) |
| `fair_eva_findable_rda_f1_01m_earned` | number | RDA F1-01M: points earned, 0–100 |
| `fair_eva_findable_rda_f1_01m_total` | number | RDA F1-01M: maximum points (100) |
| `fair_eva_findable_rda_f1_02d_earned` | number | RDA F1-02D: points earned, 0–100 |
| `fair_eva_findable_rda_f1_02d_total` | number | RDA F1-02D: maximum points (100) |
| `fair_eva_findable_rda_f1_02m_earned` | number | RDA F1-02M: points earned, 0–100 |
| `fair_eva_findable_rda_f1_02m_total` | number | RDA F1-02M: maximum points (100) |
| `fair_eva_findable_rda_f2_01m_earned` | number | RDA F2-01M: points earned, 0–100 |
| `fair_eva_findable_rda_f2_01m_total` | number | RDA F2-01M: maximum points (100) |
| `fair_eva_findable_rda_f3_01m_earned` | number | RDA F3-01M: points earned, 0–100 |
| `fair_eva_findable_rda_f3_01m_total` | number | RDA F3-01M: maximum points (100) |
| `fair_eva_findable_rda_f4_01m_earned` | number | RDA F4-01M: points earned, 0–100 |
| `fair_eva_findable_rda_f4_01m_total` | number | RDA F4-01M: maximum points (100) |
| `fair_eva_accessible_rda_a1_01m_earned` | number | RDA A1-01M: points earned, 0–100 |
| `fair_eva_accessible_rda_a1_01m_total` | number | RDA A1-01M: maximum points (100) |
| `fair_eva_accessible_rda_a1_02d_earned` | number | RDA A1-02D: points earned, 0–100 |
| `fair_eva_accessible_rda_a1_02d_total` | number | RDA A1-02D: maximum points (100) |
| `fair_eva_accessible_rda_a1_02m_earned` | number | RDA A1-02M: points earned, 0–100 |
| `fair_eva_accessible_rda_a1_02m_total` | number | RDA A1-02M: maximum points (100) |
| `fair_eva_accessible_rda_a1_03d_earned` | number | RDA A1-03D: points earned, 0–100 |
| `fair_eva_accessible_rda_a1_03d_total` | number | RDA A1-03D: maximum points (100) |
| `fair_eva_accessible_rda_a1_03m_earned` | number | RDA A1-03M: points earned, 0–100 |
| `fair_eva_accessible_rda_a1_03m_total` | number | RDA A1-03M: maximum points (100) |
| `fair_eva_accessible_rda_a1_04d_earned` | number | RDA A1-04D: points earned, 0–100 |
| `fair_eva_accessible_rda_a1_04d_total` | number | RDA A1-04D: maximum points (100) |
| `fair_eva_accessible_rda_a1_04m_earned` | number | RDA A1-04M: points earned, 0–100 |
| `fair_eva_accessible_rda_a1_04m_total` | number | RDA A1-04M: maximum points (100) |
| `fair_eva_accessible_rda_a1_05d_earned` | number | RDA A1-05D: points earned, 0–100 |
| `fair_eva_accessible_rda_a1_05d_total` | number | RDA A1-05D: maximum points (100) |
| `fair_eva_accessible_rda_a1_1_01d_earned` | number | RDA A1.1-01D: points earned, 0–100 |
| `fair_eva_accessible_rda_a1_1_01d_total` | number | RDA A1.1-01D: maximum points (100) |
| `fair_eva_accessible_rda_a1_1_01m_earned` | number | RDA A1.1-01M: points earned, 0–100 |
| `fair_eva_accessible_rda_a1_1_01m_total` | number | RDA A1.1-01M: maximum points (100) |
| `fair_eva_accessible_rda_a1_2_01d_earned` | number | RDA A1.2-01D: points earned, 0–100 |
| `fair_eva_accessible_rda_a1_2_01d_total` | number | RDA A1.2-01D: maximum points (100) |
| `fair_eva_accessible_rda_a2_01m_earned` | number | RDA A2-01M: points earned, 0–100 |
| `fair_eva_accessible_rda_a2_01m_total` | number | RDA A2-01M: maximum points (100) |
| `fair_eva_interoperable_rda_i1_01d_earned` | number | RDA I1-01D: points earned, 0–100 |
| `fair_eva_interoperable_rda_i1_01d_total` | number | RDA I1-01D: maximum points (100) |
| `fair_eva_interoperable_rda_i1_01m_earned` | number | RDA I1-01M: points earned, 0–100 |
| `fair_eva_interoperable_rda_i1_01m_total` | number | RDA I1-01M: maximum points (100) |
| `fair_eva_interoperable_rda_i1_02d_earned` | number | RDA I1-02D: points earned, 0–100 |
| `fair_eva_interoperable_rda_i1_02d_total` | number | RDA I1-02D: maximum points (100) |
| `fair_eva_interoperable_rda_i1_02m_earned` | number | RDA I1-02M: points earned, 0–100 |
| `fair_eva_interoperable_rda_i1_02m_total` | number | RDA I1-02M: maximum points (100) |
| `fair_eva_interoperable_rda_i2_01d_earned` | number | RDA I2-01D: points earned, 0–100 |
| `fair_eva_interoperable_rda_i2_01d_total` | number | RDA I2-01D: maximum points (100) |
| `fair_eva_interoperable_rda_i2_01m_earned` | number | RDA I2-01M: points earned, 0–100 |
| `fair_eva_interoperable_rda_i2_01m_total` | number | RDA I2-01M: maximum points (100) |
| `fair_eva_interoperable_rda_i3_01d_earned` | number | RDA I3-01D: points earned, 0–100 |
| `fair_eva_interoperable_rda_i3_01d_total` | number | RDA I3-01D: maximum points (100) |
| `fair_eva_interoperable_rda_i3_01m_earned` | number | RDA I3-01M: points earned, 0–100 |
| `fair_eva_interoperable_rda_i3_01m_total` | number | RDA I3-01M: maximum points (100) |
| `fair_eva_interoperable_rda_i3_02d_earned` | number | RDA I3-02D: points earned, 0–100 |
| `fair_eva_interoperable_rda_i3_02d_total` | number | RDA I3-02D: maximum points (100) |
| `fair_eva_interoperable_rda_i3_02m_earned` | number | RDA I3-02M: points earned, 0–100 |
| `fair_eva_interoperable_rda_i3_02m_total` | number | RDA I3-02M: maximum points (100) |
| `fair_eva_interoperable_rda_i3_03m_earned` | number | RDA I3-03M: points earned, 0–100 |
| `fair_eva_interoperable_rda_i3_03m_total` | number | RDA I3-03M: maximum points (100) |
| `fair_eva_interoperable_rda_i3_04m_earned` | number | RDA I3-04M: points earned, 0–100 |
| `fair_eva_interoperable_rda_i3_04m_total` | number | RDA I3-04M: maximum points (100) |
| `fair_eva_reusable_rda_r1_01m_earned` | number | RDA R1-01M: points earned, 0–100 |
| `fair_eva_reusable_rda_r1_01m_total` | number | RDA R1-01M: maximum points (100) |
| `fair_eva_reusable_rda_r1_1_01m_earned` | number | RDA R1.1-01M: points earned, 0–100 |
| `fair_eva_reusable_rda_r1_1_01m_total` | number | RDA R1.1-01M: maximum points (100) |
| `fair_eva_reusable_rda_r1_1_02m_earned` | number | RDA R1.1-02M: points earned, 0–100 |
| `fair_eva_reusable_rda_r1_1_02m_total` | number | RDA R1.1-02M: maximum points (100) |
| `fair_eva_reusable_rda_r1_1_03m_earned` | number | RDA R1.1-03M: points earned, 0–100 |
| `fair_eva_reusable_rda_r1_1_03m_total` | number | RDA R1.1-03M: maximum points (100) |
| `fair_eva_reusable_rda_r1_2_01m_earned` | number | RDA R1.2-01M: points earned, 0–100 |
| `fair_eva_reusable_rda_r1_2_01m_total` | number | RDA R1.2-01M: maximum points (100) |
| `fair_eva_reusable_rda_r1_2_02m_earned` | number | RDA R1.2-02M: points earned, 0–100 |
| `fair_eva_reusable_rda_r1_2_02m_total` | number | RDA R1.2-02M: maximum points (100) |
| `fair_eva_reusable_rda_r1_3_01d_earned` | number | RDA R1.3-01D: points earned, 0–100 |
| `fair_eva_reusable_rda_r1_3_01d_total` | number | RDA R1.3-01D: maximum points (100) |
| `fair_eva_reusable_rda_r1_3_01m_earned` | number | RDA R1.3-01M: points earned, 0–100 |
| `fair_eva_reusable_rda_r1_3_01m_total` | number | RDA R1.3-01M: maximum points (100) |
| `fair_eva_reusable_rda_r1_3_02d_earned` | number | RDA R1.3-02D: points earned, 0–100 |
| `fair_eva_reusable_rda_r1_3_02d_total` | number | RDA R1.3-02D: maximum points (100) |
| `fair_eva_reusable_rda_r1_3_02m_earned` | number | RDA R1.3-02M: points earned, 0–100 |
| `fair_eva_reusable_rda_r1_3_02m_total` | number | RDA R1.3-02M: maximum points (100) |
| `fair_eva_results` | string | The full FAIR EVA response as JSON |
| `fair_eva_error` | string | Empty on success, otherwise why the assessment failed |
