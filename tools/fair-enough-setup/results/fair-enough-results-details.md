# FAIR Enough result file: field reference

How a FAIR Enough evaluation JSON is structured, with numbers from [10.5281_zenodo.8435696.json](10.5281_zenodo.8435696.json) (FAIR Enough backend `0f16714`, tests from fair-enough-metrics `dad29ef` on fair-test 0.1.4, collection `raise-local-data`).

FAIR Enough doesn't document these fields. Everything here was checked against the pinned sources:
- the backend in [tools/fair-enough](../../fair-enough/) (commit `0f16714`). The evaluation is built in `create_evaluation()` in [evaluations.py](../../fair-enough/backend/app/api/evaluations.py#L44)
- the 22 tests in [tools/fair-enough-metrics](../../fair-enough-metrics/metrics/) (commit `dad29ef`)
- the [fair-test 0.1.4](https://pypi.org/project/fair-test/0.1.4/) library the tests run on (not in the repo; file paths below are inside its wheel)

The file is what `POST /evaluations` returned, saved by [test-fair-enough.ps1](../test-fair-enough.ps1) and later pretty-printed (commit `683e0f8`). The collection is created by [seed_collection.py](../seed_collection.py): the same 22 tests as upstream's `fair-enough-data` collection, pointed at our local tests container (`http://tests:8000`).

## Top-level keys

| Key | Meaning |
|---|---|
| `subject` | The URL we asked to evaluate (here the DOI URL) |
| `collection` | The collection (list of tests) that was run: `raise-local-data` |
| `created_at` | When the backend built the result, backend container local time, no timezone |
| `name` | `"Evaluation of <subject>"` with the title prepended, see gotchas below |
| `metadata` | `title`, `description`, `license`, `created` merged from the tests' `metadata`, see below |
| `score` / `score_max` / `score_percent` | The scores, see below |
| `@type` | Always `sio:ProcessStatus` |
| `@context` | JSON-LD context mapping the short keys above to URIs ([config.py](../../fair-enough/backend/app/config.py#L37)). Only applies to the top level; the test results inside `contains` use full URIs |
| `contains` | One entry per test, keyed by the test URL, see below |
| `license` | License of the evaluation itself (CC BY 4.0, a fixed setting), not of the evaluated object |
| `_id` | SHA-1 of `subject` + evaluation time |
| `@id` | `https://w3id.org/fair-enough/evaluations/<_id>`. Built from the upstream `BASE_URI`, so it doesn't resolve to our local instance |
| `duration` | How long the evaluation took, in seconds, as a string (`"6.127698"`) |

## Scoring: one number, three ways

There are no per-principle totals and no maturity. Each test gives 0 or 1, and the backend counts the passes ([evaluations.py](../../fair-enough/backend/app/api/evaluations.py#L85-L89), [L129-L131](../../fair-enough/backend/app/api/evaluations.py#L129-L131)).

| Field | What it counts | Here |
|---|---|---|
| `score` | Tests whose score is ≥ 1 | 14 |
| `score_max` | Tests in the collection, including any that errored | 22 |
| `score_percent` | `score / score_max × 100`, to 2 decimals | 63.64 |

### In plain words

- `score_max` is the number of tests in the collection. The collection fixes it, so it's the same (22) for every object we assess with `raise-local-data`.
- `score` is how many of those tests this object passed.
- `score_percent` is the ratio of the two. Can be used to compare objects.

Example: 14 of the 22 tests passed, so `score = 14`, `score_max = 22` and `score_percent = 63.64`.

Score and pass/fail are the same thing here: a test either passes (1) or fails (0). Every test has the same weight.

### Per-principle numbers

FAIR Enough has no F/A/I/R breakdown. [test-fair-enough.ps1](../test-fair-enough.ps1) prints one by grouping tests on the first letter of their id. For this file: F 6/8 (75%), A 2/5 (40%), I 4/7 (57.14%), R 2/2 (100%). These are our numbers, not FAIR Enough's.

The id prefix and the principle a test declares (`applies_to_principle`) don't always match at sub-principle level: `a1-data-authorization` is declared `A1.2`, `a1-data-protocol` is `A1.1`. They do match at letter level.

### Gotchas

- **A test that crashes still counts against the object.** If a test's response isn't JSON, its entry in `contains` is a string `"Error: ..."` instead of a result ([evaluations.py](../../fair-enough/backend/app/api/evaluations.py#L289)). It scores 0 but stays in `score_max`. Here `i2-fair-vocabularies-known` came back as `"Error: Expecting value: line 1 column 1 (char 0)"`, so the object could get 21 at most. This test calls the Linked Open Vocabularies API with no error handling ([i2_fair_vocabularies_known.py](../../fair-enough-metrics/metrics/i2_fair_vocabularies_known.py#L60)), so an LOV outage is the likely cause. The file can't confirm that.
- **Data tests fail together.** Six tests need the data URI (`a1-data-*`, `f1-data-*`, `f3-data-*`, `i1-data-*`). All six failed with "Could not find the data URI in the subject metadata": none of the predicates they search for (`schema:distribution`, `dcat:distribution`, `schema:about`, `ldp:contains`, …, listed in each log) was found on the subject. One missing link costs 6 points. The tests search for `https://schema.org/...` while the logs show the record's metadata uses `http://schema.org/...`; whether that mismatch is the cause isn't confirmed.
- **Scores were floats.** fair-test writes `0.0` / `1.0` ([fair_test_evaluation.py L309](https://pypi.org/project/fair-test/0.1.4/), `fair_test/fair_test_evaluation.py`). The pretty-printed file shows `0` / `1`. The value is the same.

## `contains`: one entry per test (22 here)

Keyed by the test URL (`http://tests:8000/tests/<test-id>`). The order is the order the tests finished in, not the collection order. Each value is either a one-item list holding the test result, or an `"Error: ..."` string (see gotchas).

The result is built by `to_jsonld()` in fair-test (`fair_test/fair_test_evaluation.py`, L286-L316):

| Key | Meaning |
|---|---|
| `@id` | `https://w3id.org/fair-enough/metrics/metrics/<test-id>#<subject>/result-<date>`. Upstream host, doesn't resolve locally |
| `@type` | Always `metric_evaluation_result` |
| `http://purl.obolibrary.org/obo/date` | Supposed to be the run time, but it isn't, see below |
| `http://schema.org/softwareVersion` | The test's version (`0.1.0` for all 22) |
| `http://schema.org/comment` | The test's log as one string, lines prefixed `INFO:`, `WARN:`, `SUCCESS:`, `FAILURE:`. The best place to look when you want to know why a test failed, with the caveats below |
| `http://semanticscience.org/resource/SIO_000332` | The subject that was tested |
| `http://semanticscience.org/resource/SIO_000300` | The score, 0 or 1 |
| `http://semanticscience.org/resource/metadata` | What the test found, see below |

### Caveats on `date` and `comment`

Both come from class-level attributes in fair-test, shared by everything running in the tests container:

- **`date` is when the tests container started, not when the test ran.** It's set once at import (`fair_test_evaluation.py` L53) and `+01:00` is hard-coded whatever the real timezone. Here every test says `12:37:21+01:00`, while the logs say `12:40:02` and `created_at` says `12:40:08`. Use `created_at` for the run time.
- **`comment` repeats lines and can include other tests' lines.** The metadata harvester keeps one log for the whole container (`fair_test/metadata_harvester.py` L23), and each harvest copies that whole log into the test's log. So the same line shows up many times (e.g. "Validated the resource … is a URL" 11–172 times per test), and lines from tests running at the same time leak in: `r1-includes-license` contains the `http://schema.org/url` lines that belong to `i2-fair-vocabularies-resolve`. To find the reason a test passed or failed, read the `SUCCESS:` / `FAILURE:` lines.
- **Every log has `WARN: Error resolving the URL … : alternative_uris`.** When the DOI redirects, the harvester looks up an `alternative_uris` key it doesn't have (`metadata_harvester.py` L120), and the error is caught and logged (L150). It doesn't fail the test (metadata is still found from the HTML afterwards), but it skips the redirect and signposting handling in that block.

### Per test

| Test id | Declared principle | Title | Score here |
|---|---|---|---|
| `a1-data-authorization` | A1.2 | Data authentication and authorization | 0 |
| `a1-data-protocol` | A1.1 | Uses an open free protocol for data retrieval | 0 |
| `a1-metadata-authorization` | A1.2 | Metadata authentication and authorization | 1 |
| `a1-metadata-protocol` | A1.1 | Metadata uses an open free protocol for metadata retrieval | 1 |
| `a2-metadata-persistent` | A2 | Metadata is persistent | 0 (no persistence policy predicate found) |
| `f1-data-identifier-persistent` | F1 | Data identifier is persistent | 0 |
| `f1-metadata-identifier-persistent` | F1 | Resource identifier is persistent | 1 |
| `f1-metadata-identifier-unique` | F1 | Resource metadata identifier is unique | 1 |
| `f2-grounded-metadata` | F2 | Metadata is grounded and machine-readable | 1 |
| `f2-structured-metadata` | F2 | Metadata is structured | 1 |
| `f3-data-identifier-in-metadata` | F3 | Data identifier explicitly in metadata | 0 |
| `f3-metadata-identifier-in-metadata` | F3 | Metadata identifier explicitly in metadata | 1 |
| `f4-searchable` | F4 | The resource is indexed in a searchable resource | 1 (found in DataCite) |
| `i1-data-knowledge-representation-semantic` | I1 | Data uses a formal semantic knowledge representation language | 0 |
| `i1-data-knowledge-representation-structured` | I1 | Data uses a formal structured knowledge representation language | 0 |
| `i1-metadata-knowledge-representation-semantic` | I1 | Metadata uses a formal semantic knowledge representation language | 1 |
| `i1-metadata-knowledge-representation-structured` | I1 | Metadata uses a formal structured knowledge representation language | 1 |
| `i2-fair-vocabularies-known` | I2 | Metadata uses FAIR Vocabularies registered in known repositories | Error (counted 0) |
| `i2-fair-vocabularies-resolve` | I2 | Metadata uses resolvable FAIR Vocabularies | 1 |
| `i3-metadata-contains-outward-links` | I3 | Metadata contains outward references | 1 |
| `r1-includes-license` | R1 | Metadata includes a License | 1 |
| `r1-includes-standard-license` | R1 | Metadata includes a standard License | 1 |

Titles and principles are from each test's source in [metrics/](../../fair-enough-metrics/metrics/). The data tests marked 0 without a note all failed on the missing data URI.

## `metadata`: what the tests found

There is no separate harvested-metadata section. Each test reports what it found in its own `.../resource/metadata` object, and the backend merges a few fields from those into the top-level `metadata`.

**Per test** (`http://semanticscience.org/resource/metadata`). The keys depend on the test:

| Key | Meaning | Present in |
|---|---|---|
| `alternative_uris` | Other forms of the subject URI that the tests accept as the same resource (`https://doi.org/…`, `http://doi.org/…`, `http://dx.doi.org/…`) | every test |
| `identifier_in_metadata` | The properties attached to the subject in the RDF metadata (`properties`) and what links to it (`linked_to`) | tests that look up the subject in the metadata |
| `content_url` | The data URI(s) found. Empty here | the data tests |
| `title`, `description`, `created` | Values pulled from the metadata | `f3-metadata-identifier-in-metadata`, `f4-searchable` |
| `datacite` | Title and description from the DataCite API | `f4-searchable` |
| `license` | Licenses found | `r1-includes-license` |

**Top level** (`metadata`). The backend copies `title`, `description`, `license` and `created` from every test result that has them, de-duplicated ([evaluations.py](../../fair-enough/backend/app/api/evaluations.py#L90-L125)). This happens whether the test passed or failed. Here it holds the record's title, description, two creation dates (`2023-10-12T14:26:07…` and `2023-10-10`, from different sources) and the CC BY 4.0 license.

**`name` repeats the title.** Every test result that has a `title` prepends it to `name` again ([evaluations.py](../../fair-enough/backend/app/api/evaluations.py#L99)). Two tests have one here, so the title appears twice. Use `metadata.title` instead.
