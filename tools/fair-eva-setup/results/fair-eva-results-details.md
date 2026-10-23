# FAIR EVA result file: field reference

How a FAIR EVA result JSON is structured, with numbers from [10.5281_zenodo.8435696.json](10.5281_zenodo.8435696.json) (FAIR EVA core `dfdacbc`, `oai_pmh` plugin `01e515a`, 41 RDA indicators, `POST /v1.0/rda/rda_all`).

Everything here was checked against the pinned source in [tools/fair-eva](../../fair-eva/) and [tools/fair-eva-plugin-oai-pmh](../../fair-eva-plugin-oai-pmh/). The response is built in `rda_all()` in [rda.py](../../fair-eva/fair_eva/api/rda.py#L1355) and wrapped per identifier in `load_plugin()` ([rda.py L35](../../fair-eva/fair_eva/api/rda.py#L35)). The result was produced by the `oai_pmh` plugin: the first log line is `Initiating FAIR-EVA's <oai_pmh> plugin`, and the metadata came from `https://zenodo.org/oai2d?verb=GetRecord&metadataPrefix=oai_dc&identifier=oai:zenodo.org:8435696`.

Unlike F-UJI, the JSON doesn't echo the request, the tool version or a timestamp. The versions above come from our pins in [../README.md](../README.md).

## Top-level keys

| Key | Meaning |
|---|---|
| `10.5281/zenodo.8435696` | The assessed identifier, as sent in the request's `id`. One such key per assessed object ([rda.py L123](../../fair-eva/fair_eva/api/rda.py#L123)) |
| `evaluator_logs` | The plugin's log lines for the whole run ([rda.py L128](../../fair-eva/fair_eva/api/rda.py#L128)), see below |

Under the identifier there are four blocks, `findable` (7 indicators), `accessible` (12), `interoperable` (12) and `reusable` (10). The principle comes from `x-principle` in [fair-api.yaml](../../fair-eva/fair_eva/fair-api.yaml#L110-L113).

A fifth block, `data_test`, only appears when the plugin implements the data tests `data_01` / `data_02` ([rda.py L1559](../../fair-eva/fair_eva/api/rda.py#L1559)). The `oai_pmh` plugin doesn't, so the error is swallowed ([rda.py L1484](../../fair-eva/fair_eva/api/rda.py#L1484)) and the block is missing.

## Scores: there is no summary block

FAIR EVA's API returns per-indicator results only. The totals are computed by its own clients (web UI: [web.py L302-L340](../../fair-eva/fair_eva/web.py#L302-L340), CLI: `calcpoints()` in [scripts/fair-eva.py](../../fair-eva/scripts/fair-eva.py#L121-L147)) and by our [test-fair-eva.ps1](../test-fair-eva.ps1), all with the same formula:

**score = Σ(points × weight) / Σweight**, per principle and over all 41 indicators.

| Principle | Indicators | Σweight | Weighted score | Passed / indeterminate / failed |
|---|---|---|---|---|
| F | 7 | 140 | 91.43 | 6 / 0 / 1 |
| A | 12 | 215 | 82.17 | 8 / 2 / 2 |
| I | 12 | 155 | 54.84 | 7 / 0 / 5 |
| R | 10 | 170 | 44.12 | 4 / 0 / 6 |
| **FAIR** | 41 | 680 | **68.33** | 25 / 2 / 14 |

### In plain words

Each indicator has values fixed by FAIR EVA's config and values that depend on the object.

**Fixed by the config (same for every object)**
- `score.total` is the maximum, always 100.
- `score.weight` is how much the indicator counts in the totals: 20, 15 or 10, from `x-level` in [fair-api.yaml](../../fair-eva/fair_eva/fair-api.yaml#L112). The numbers line up with the RDA maturity model's priorities (essential / important / useful), but the yaml doesn't name them.

**Depends on the object**
- `points` (equal to `score.earned`) is what this object got, 0–100.
- `test_status` and `color` are derived from `points`, see below.

Example: `rda_f2_01m` has `score.total = 100` and `score.weight = 20` for every object. This record got `points = 40`, so `test_status = "fail"`.

### Status and color use different thresholds

From [utils.py L113-L128](../../fair-eva/fair_eva/api/utils.py#L113-L128):

| `points` | `test_status` | `color` |
|---|---|---|
| < 50 | `fail` | red `#E74C3C` |
| 50 | `fail` | yellow `#F4D03F` |
| > 50 and < 75 | `indeterminate` | yellow |
| ≥ 75 and ≤ 80 | `pass` | yellow |
| > 80 | `pass` | green `#2ECC71` |

So color and status don't always agree. Here `rda_a2_01m` has 50 points: yellow but `fail`.

There is no separate pass/fail logic per indicator as in F-UJI: status is purely a function of `points`.

### Weighted vs plain averages

- The weights change the result. Plain means would give I = 58.33 instead of 54.84, and R = 40.00 instead of 44.12.
- The FAIR total is computed over all 41 indicators, not as the mean of F/A/I/R. The mean of the four would be 68.14 instead of 68.33.
- Rounding: the web UI rounds to 2 decimals. The CLI rounds per-principle scores to 3 and the total to 2.

### Indicators that aren't independent

- `rda_a1_04d` and `rda_a1_1_01d` just call `rda_a1_03d()` and return its result ([evaluator.py L902](../../fair-eva/fair_eva/api/evaluator.py#L902), [L996](../../fair-eva/fair_eva/api/evaluator.py#L996)). These three always have the same points.
- Several indicators are hard-coded or constant for every Zenodo record (A1-05D, A2-01M, A1.2-01D, F4-01M, R1.2-*, and the ones broken by the plugin config). See "Known limitations kept as-is" in [../README.md](../README.md).

### `[ERROR]` indicators

The code meant for an indicator that throws would rename it `[ERROR] - <indicator>`, set `msg` to the exception text and keep the previous indicator's `points` ([rda.py L1487-L1555](../../fair-eva/fair_eva/api/rda.py#L1487-L1555)). In practice that code itself fails: it looks up `documents["paths"][e]` after `e` has been rebound to the exception, raises `KeyError`, and the whole request fails (checked 2026-10-23 by running `rda_all` with one indicator raising). So a response never contains `[ERROR]` indicators; a DOI with a failing indicator gets no result at all. This run has none.

## Indicator items: one per RDA indicator (41 here)

| Key | Meaning |
|---|---|
| `name` | Indicator code, e.g. `rda_f1_01m`. The suffix says what is assessed: `m` = metadata, `d` = data. Equal to the key unless the indicator errored |
| `points` | 0–100 for this object. The indicator's own logic decides how. Examples: F1-01M gives 100 if any identifier is persistent ([evaluator.py L191](../../fair-eva/fair_eva/api/evaluator.py#L191)); F2-01M is the mean of a generic and a disciplinary term check ([evaluator.py L369](../../fair-eva/fair_eva/api/evaluator.py#L369)) |
| `score` | `{earned, total, weight}`: `earned` = `points`, `total` = 100, `weight` = 20/15/10 |
| `test_status` | `pass` / `indeterminate` / `fail`, derived from `points` |
| `color` | Hex color for the web UI, derived from `points` with different thresholds |
| `msg` | List of `{message, points}`: the sub-results behind `points`. Can be empty (`rda_i1_01m`) or repeat entries (`rda_f1_01m` lists each identifier it checked, twice). For F2-01M each `message` is itself a list of the missing terms. The best place to look when you want to know why an indicator got its points |

## `evaluator_logs`: what the plugin did

There's no harvested-metadata block like F-UJI's. The closest thing is `evaluator_logs`, a list of `[LEVEL] message` strings (41 here), in run order. Useful lines:

- Which plugin and endpoint were used, and the exact OAI-PMH `GetRecord` URL.
- The parsed `oai_dc` metadata, printed as a truncated pandas table (15 rows, every `qualifier` is `None`). This is the only view of the input metadata, and it's truncated.
- Data files found on the landing page, license checks, and warnings such as the `rigths` typo in the plugin config ([config.ini L49](../../fair-eva-plugin-oai-pmh/fair_eva/plugin/oai_pmh/config.ini#L49)).

The 9 `[ERROR] name 'url' is not defined` lines are harmless. `rda_a1_03d` first tries `requests.head(url)` with an undefined variable, then retries with the right one ([evaluator.py L817](../../fair-eva/fair_eva/api/evaluator.py#L817)). It runs 3 times (A1-03D, A1-04D, A1.1-01D) × 3 data files. It doesn't affect points.
