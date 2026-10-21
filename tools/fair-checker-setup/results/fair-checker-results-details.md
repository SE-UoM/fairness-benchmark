# FAIR-Checker result file: field reference

How a FAIR-Checker result JSON is structured, with numbers from [10.5281_zenodo.8435696.json](10.5281_zenodo.8435696.json) (FAIR-Checker v1.3.4, 12 metrics).

Everything here was checked against the FAIR-Checker source in [tools/fair-checker](../../fair-checker/) (tag `v1.3.4`, commit `b8868db`).

## Where the file comes from

[test-fair-checker.ps1](../test-fair-checker.ps1) calls `GET /api/check/legacy/metrics_all?url=<target>` and saves the response as-is. The JSON shape is FAIR-Checker's own: the route builds one dict per metric and returns the list ([app.py](../../fair-checker/app.py#L548-L580)).

Our script adds nothing to the file. The per-letter and overall percentages it prints are computed in the script only (see [Aggregates](#aggregates-not-in-the-file)).

## Top-level structure

A JSON array with one object per metric (12 here), always in the same order: `F1A, F1B, F2A, F2B, A11, A12, I1, I2, I3, R11, R12, R13` ([FAIRMetricsFactory.py](../../fair-checker/metrics/FAIRMetricsFactory.py#L39-L54)). There is no summary block, no request echo, no tool version and no harvested metadata.

## Per-metric keys

| Key | Meaning |
|---|---|
| `metric` | Metric tag, e.g. `F1A`, `R11`. The first letter is the FAIR letter; the rest is the principle without dots (`A11` = A1.1, `R13` = R1.3). `F1A`/`F1B` and `F2A`/`F2B` are two metrics for the same principle |
| `score` | `"0"`, `"1"` or `"2"`. A **string**, not a number (`set_score` stores `str(int(score))`, [Evaluation.py](../../fair-checker/metrics/Evaluation.py#L124-L125)) |
| `target_uri` | The URL that was assessed. Same for all 12 |
| `eval_time` | How long this metric took, as `H:MM:SS.ffffff` (`end_time - start_time`, [Evaluation.py](../../fair-checker/metrics/Evaluation.py#L204-L205)) |
| `recommendation` | What to fix. Defaults to `"No recommendation, metric validated"` ([Evaluation.py](../../fair-checker/metrics/Evaluation.py#L39)); some contain HTML links |
| `comment` | The evaluation log, `LEVEL - message` lines. The best place to look when you want to know why a metric scored what it did |

## Scoring

| Value | Meaning | In this file |
|---|---|---|
| `2` | Strong check passed | 6 metrics |
| `1` | Strong check failed, weak check passed | 5 metrics |
| `0` | Both failed | 1 metric (`I3`) |

### In plain words

- Every metric has the same maximum: **2**. That's fixed by FAIR-Checker, so the maximum for this run is 12 × 2 = 24 for every object we assess.
- `score` is what this object got on that metric.
- There are no weights and no pass/fail field. A "validated" metric is just one that scored 2.

Example: `F2A` scored `"1"`. The strong check (one of `dct:title`, `dct:description`, `dcat:accessURL`, … in the RDF) failed, but the weak check (at least one RDF triple, 55 found) passed.

### How a metric is scored

Each metric runs a **strong** check first; only if it fails, a **weak** check on the same evaluation ([AbstractFAIRMetrics.py](../../fair-checker/metrics/AbstractFAIRMetrics.py#L126-L146)). Strong pass = 2, weak pass = 1, otherwise 0.

### Gotchas

- **Half the metrics can't score 1.** `F1A`, `A11`, `A12`, `I3`, `R11` and `R12` have an empty weak check, so they're 0 or 2. Only `F1B`, `F2A`, `F2B`, `I1`, `I2` and `R13` can give 1.
- **Three metrics are copies.** `I1` runs `F2A`'s checks, and `I2` and `R13` run `F2B`'s ([I1_Impl.py](../../fair-checker/metrics/I1_Impl.py#L22-L40), [I2_Impl.py](../../fair-checker/metrics/I2_Impl.py#L22-L40), [R13_Impl.py](../../fair-checker/metrics/R13_Impl.py#L22-L40)). So `I1` always equals `F2A`, and `I2` and `R13` always equal `F2B`. Here: `F2A = I1 = 1`, `F2B = I2 = R13 = 1`.
- **On a score of 1, `recommendation` is from the failed strong check.** The weak check doesn't clear it. So it tells us what's missing for 2, not why it got 1.
- **`F2B`/`I2`/`R13` logs stop early.** The weak check logs to the module logger, not the evaluation log ([F2B_Impl.py](../../fair-checker/metrics/F2B_Impl.py#L54)), so `comment` ends at "Checking if all classes used in RDF are known…" and never says which class or property passed.
- **`I3` needs more than 3 domains, not "at least 3".** The code is `len(domains) > 3` ([I3_Impl.py](../../fair-checker/metrics/I3_Impl.py#L50)). This record had exactly 3, so it scored 0 with the log line "Less than 3 different domains were found in metadata (3)".
- **The `F2A`/`I1` log says "access policy properties"**, but the properties checked are the discoverability ones listed under it ([F2A_Impl.py](../../fair-checker/metrics/F2A_Impl.py#L80)). It's a copy-paste wording in FAIR-Checker.
- **`F2B` is slow.** It looks every class and property up in OLS, LOV and BioPortal online: 49.5 s here, the rest are milliseconds.
- **Cached results lose their name.** If the same metric and URL were assessed in the last 60 s (`TTL_EVAL`), FAIR-Checker returns only the cached score: `metric` is empty, `recommendation` is the default "metric validated" text even for a 0, and `comment` has just the first log line ([AbstractFAIRMetrics.py](../../fair-checker/metrics/AbstractFAIRMetrics.py#L117-L124)). Our script warns about this; this file was a fresh run (all 12 names present).

## Aggregates (not in the file)

FAIR-Checker's API returns no total. Its web UI computes one overall percentage: `sum of scores × 100 / (2 × number of metrics)` ([check.html](../../fair-checker/templates/check.html#L292-L299)). [test-fair-checker.ps1](../test-fair-checker.ps1) uses the same formula, and also applies it per letter; the per-letter numbers are ours, not FAIR-Checker's.

| | Scores | Earned | Max | Percent |
|---|---|---|---|---|
| F | F1A 2, F1B 2, F2A 1, F2B 1 | 6 | 8 | 75.00 |
| A | A11 2, A12 2 | 4 | 4 | 100.00 |
| I | I1 1, I2 1, I3 0 | 2 | 6 | 33.33 |
| R | R11 2, R12 2, R13 1 | 5 | 6 | 83.33 |
| **FAIR** | all 12 | **17** | **24** | **70.83** |

Because of the copied metrics, `F2A`'s and `F2B`'s results count 2 and 3 times in the FAIR total.
