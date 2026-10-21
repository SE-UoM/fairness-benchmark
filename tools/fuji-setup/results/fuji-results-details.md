# F-UJI result file: field reference

How an F-UJI result JSON is structured, with numbers from [10.5281_zenodo.8435696.json](10.5281_zenodo.8435696.json) (F-UJI 4.0.1, metrics v0.8).

The F-UJI website doesn't document these fields. Everything here was checked against the F-UJI source in [tools/fuji](../../fuji/) (commit `7bc6552`). The summary is built in `get_assessment_summary()` in [fair_check.py](../../fuji/fuji_server/controllers/fair_check.py#L638).

## Top-level keys

| Key | Meaning |
|---|---|
| `test_id` | Hash identifying this assessment run |
| `request` | What was sent to F-UJI (`object_identifier`, `metric_version`, `use_datacite`, `use_headless`, `test_debug`) plus the `normalized_object_identifier` F-UJI derived from it |
| `resolved_url` | Where the identifier resolved to (here the Zenodo landing page) |
| `start_timestamp` / `end_timestamp` | When the run started and ended |
| `metric_specification` / `metric_version` | The metric set that was used (DOI of the spec, and its version) |
| `software_version` | F-UJI version |
| `total_metrics` | Number of metrics assessed (17) |
| `summary` | Aggregated scores, see below |
| `results` | One item per metric, see below |
| `harvested_metadata` | The metadata sources F-UJI collected, see below |

## `summary`: the same results counted six ways

Each of the six blocks has the same keys: the four letters `F`/`A`/`I`/`R`, each FAIR sub-principle (`F1`, `A1.1`, `R1.3`, …) and an overall `FAIR` key. Only the way of counting changes.

| Field | What it counts | Example (`F2`) | `FAIR` |
|---|---|---|---|
| `score_earned` | Points this object actually got, summed over the metrics under that principle | 1 | 23 |
| `score_total` | Points a perfect object would get under that principle. Fixed by the metric spec, so it's the same for every object you assess | 2 | 26 |
| `score_percent` | `score_earned / score_total × 100`, to 2 decimals | 50 | 88.46 |
| `status_total` | How many metrics fall under that principle. This counts metrics, not points | 1 | 17 (equals `total_metrics`) |
| `status_passed` | How many of those metrics have `test_status == "pass"` | 1 | 15 |
| `maturity` | Average maturity on a 0–3 scale (0 incomplete, 1 initial, 2 moderate, 3 advanced), rounded as described below | 2 | 2.5 |

### In plain words

The six blocks come in three pairs. In each pair, one value is fixed by the metric spec and the other describes this object.

**Points**
- `score_total` is the maximum: how many points a perfect object would get. The metric definitions set it, so it's the same for every object we assess with metrics v0.8.
- `score_earned` is how many of those points this object actually got.
- `score_percent` is the ratio of the two. Can be used to compare objects.

Example: the single `F2` metric is worth 2 points and this record got 1, so `score_total.F2 = 2`, `score_earned.F2 = 1` and `score_percent.F2 = 50`.

**Metrics passed**
- `status_total` is how many metrics are checked under a principle. Like `score_total`, the metric spec fixes it, so it's the same for every object.
- `status_passed` is how many of those metrics this object passed. Each metric counts once, whatever it's worth in points.

Example: `F1` has 2 metrics and this record passed 1, so `status_total.F1 = 2` and `status_passed.F1 = 1`.

**Maturity**
- `maturity` describes how well this object does on a 0–3 scale, not how much it scored. It has no "total" partner because the maximum is always 3.

Example: `maturity.I = 2` means the `I` metrics reached "moderate" on average.

### Score and status are independent

Points are awarded per sub-test, but each evaluator decides pass/fail on its own:

- `F2` earned only 1 of 2 points but still counts as passed.
- `FsF-F1-02MD` earned 1 of 1 points but counts as **failed**. From metrics v0.8 on, it passes only if both the metadata PID check and a data PID check succeed ([source](../../fuji/fuji_server/evaluators/fair_evaluator_persistent_identifier_metadata_data.py#L237-L242)). Here the data-PID sub-tests failed, and they're worth 0 points ("not scored for backwards compatibility"). That's why `F1` has full points but only 1 of 2 metrics passed.

For a single headline number, use `score_percent.FAIR`.

### Points have different weights

Each metric is worth 1–2 points, so a principle's point total and its metric count don't line up. For example, `F` is 7 points across 5 metrics.

### How `maturity` is calculated

- **One metric:** the highest maturity among the sub-tests it passed. `set_maturity()` only ever raises the value ([source](../../fuji/fuji_server/evaluators/fair_evaluator.py#L60-L62)). Example: F1-02MD passed tests with maturity 1 and 3, so it shows 3.
- **A letter or sub-principle:** the mean of its metrics' maturities, then `1 if 0 < mean < 1 else round(mean)`:
  - Any mean between 0 and 1 becomes 1, so a principle with some maturity never shows 0.
  - Python's `round()` rounds exact halves to the nearest even number, so 2.5 becomes 2 and 1.5 becomes 2.
  - Example: `R` = (3+3+2+1+3)/5 = 2.4, which rounds to 2.
- **`FAIR`:** the mean of the already-rounded `F`, `A`, `I` and `R` values, with the same "between 0 and 1 becomes 1" rule but no further rounding. Here (3+3+2+2)/4 = 2.5. It is not the mean over all 17 metrics, which would be 2.59.

## `results`: one item per metric (17 here)

| Key | Meaning |
|---|---|
| `id` | Position in the run (1–17) |
| `metric_identifier` | e.g. `FsF-F1-01MD`. The suffix says what is assessed: `M` = metadata, `D` = data, `MD` = both |
| `metric_name` | Plain-text description of the metric |
| `metric_tests` | The sub-tests (`FsF-F1-01MD-1`, `-2`, …). Each has `metric_test_name`, `metric_test_requirements` (what property was checked and against what), `metric_test_score {earned,total}`, `metric_test_maturity` and `metric_test_status` (pass/fail) |
| `score` | `{earned, total}` for the metric, the sum of its sub-tests. Feeds `summary.score_*` |
| `test_status` | `pass` or `fail` for the metric. Feeds `summary.status_*` |
| `maturity` | 0–3 for the metric. Feeds `summary.maturity` |
| `output` | What the evaluator actually found. Its shape differs per metric, e.g. `persistent_identifiers` for F1-02, `core_metadata_found` for F2, `access_level` for A1, and a list of licenses for R1.1 |
| `test_debug` | The `INFO`/`SUCCESS`/`WARNING` log lines. Included because the request had `test_debug: true`. The best place to look when you want to know why a test failed |

## `harvested_metadata`: the raw input the tests were run against

A list with one entry per metadata source F-UJI collected (7 here), built from `ft.metadata_unmerged` in [fair_object_controller.py](../../fuji/fuji_server/controllers/fair_object_controller.py#L229-L239). Every entry has the same 6 keys:

| Key | Meaning | Values seen here |
|---|---|---|
| `method` | How the metadata was found | `json_in_html` (embedded JSON-LD), `meta_tag`, `microdata`, `rdfa`, `content_negotiation` (asking the DOI resolver for a specific format) |
| `url` | Where it came from | The Zenodo landing page, or `doi.org` for content negotiation |
| `format` | The serialization | `json-ld`, `xhtml`, `html`, `microdata`, `rdfa`, `json` |
| `schema` | Which vocabulary the metadata uses | schema.org, Dublin Core, Highwire, Open Graph, DataCite |
| `namespaces` | The namespace URIs that appeared in it. The I2 test (registered semantic resources) compares these against known vocabularies | |
| `metadata` | The values extracted, already mapped to F-UJI's own field names | `title`, `creator`, `object_identifier`, `publisher`, `publication_date`, `summary`, `license`, `object_type`, `related_resources`, `access_level`, … |

Sources differ a lot in how much they provide. The DataCite JSON (`content_negotiation` / `json`) is the most complete, with 13 fields. The microdata source only gave `object_type`. F-UJI merges all sources (`merge_metadata()` into `metadata_merged`) before running the metrics, so a field missing from one source is fine as long as another source supplies it.
