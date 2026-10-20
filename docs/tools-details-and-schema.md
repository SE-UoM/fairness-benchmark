# Available tools και τι υπολογιζουν

Όλα τα παρακάτω διαβάστηκαν από τον πηγαίο κώδικα κάθε εργαλείου. 

Εκδόσεις: 

- F-UJI v4.0.1 (metrics v0.8), 
- FAIR-Checker v1.3.4, 
- FAIR Enough (τελευταίο commit 2023), 
- FAIR Evaluator Gen2 (repo FAIRMetrics), 
- FAIR EVA 4.0.0 + plugin `oai_pmh`, 
- Fair-Way (τελευταίο commit 2025).

## Σύνοψη

| Εργαλείο | Input | Μονάδα ανά test | Πλήθος | Συνολικό score | Ντετερμινιστικό; |
|---|---|---|---|---|---|
| F-UJI | DOI | πόντοι (0 / 0.5 / 1 / 2) + maturity 0–3 | 17 metrics, 31 tests | Σ πόντων / 26 × 100 | Ναι (αλλά εξαρτάται από δίκτυο) |
| FAIR-Checker | DOI ή URL | 0 / 1 / 2 | 12 metrics | Δεν δίνεται από API (το UI: Σ / 24 × 100) | Ναι (cache 60 s – 10 λεπτά) |
| FAIR Enough | DOI ή URL | 0 / 1 | 22 tests | passed / 22 × 100 | Όχι λόγω F4 (μηχανή αναζήτησης) |
| FAIR Evaluator (Gen2) | DOI ή URL | 0 / 1 | 22 tests | passed / 22 × 100 (μέσω FAIR Enough) | Όχι λόγω F4 |
| FAIR EVA | DOI + repo + endpoint | 0–100 + βάρος | 41 indicators | Δεν δίνεται από API· Σ(points × w) / Σw | Ναι (αλλά εξαρτάται από δίκτυο) |
| Fair-Way | DOI ή URL | μερικοί πόντοι μέσω LLM | 12 metrics | Μόνο % ανά F/A/I/R | **Όχι** (LLM) |

---

## 1. F-UJI

### Request
`POST /fuji/api/v1/evaluate` (HTTP Basic auth)

```json
{
  "object_identifier": "https://doi.org/10.5281/zenodo.8435696",   // υποχρεωτικό
  "metric_version": "metrics_v0.8",        // πάντα ρητά
  "use_datacite": true,                    // DataCite content negotiation με το DOI
  "use_headless": false,                   // headless browser για JS σελίδες
  "use_github": false,
  "metadata_service_endpoint": "",         // προαιρετικό (OAI-PMH / CSW / SPARQL)
  "metadata_service_type": "",
  "test_debug": false,                     // true = logs ανά metric
  "auth_token": "", "auth_token_type": ""  // μόνο για κλειστά δεδομένα
}
```

### Πώς βαθμολογεί
- Κάθε **metric** έχει tests με σταθερούς πόντους και επίπεδο maturity (από το `metrics_v0.8.yaml`).
- **Score του metric:** άθροισμα πόντων από τα tests που πέρασαν, με ταβάνι το `total`. Εξαίρεση: όταν δύο tests είναι εναλλακτικά (ίδιοι πόντοι, διαφορετικό maturity, π.χ. I1, I3), μετράει μόνο ένα.
- **Maturity του metric:** το υψηλότερο maturity από τα tests που πέρασαν (0 incomplete, 1 initial, 2 moderate, 3 advanced).
- Tests με 0 πόντους δεν προσθέτουν score, μόνο ανεβάζουν το maturity.
- **Σύνολο:** 26 πόντοι. Δεν υπάρχει μετρική για A2 (είναι σχολιασμένη στο YAML).

### Response (σύνοψη)
```json
{
  "test_id": "<sha1 του input>",
  "request": { ... }, "resolved_url": "...",
  "start_timestamp": "...", "end_timestamp": "...",
  "metric_version": "metrics_v0.8", "metric_specification": "<doi>",
  "software_version": "4.0.1", "total_metrics": 17,
  "results": [
    {
      "id": 1,
      "metric_identifier": "FsF-F1-01MD",
      "metric_name": "...",
      "test_status": "pass | fail | indeterminate",
      "score": { "earned": 1, "total": 1 },
      "maturity": 3,
      "metric_tests": {
        "FsF-F1-01MD-1": {
          "metric_test_name": "...",
          "metric_test_score": { "earned": 1, "total": 1 },
          "metric_test_maturity": 3,
          "metric_test_status": "pass | fail",
          "metric_test_requirements": [ ... ]
        }
      },
      "output": { ... }          // τι βρέθηκε (π.χ. η άδεια)
    }
  ],
  "summary": {
    "score_earned":  { "F": .., "A": .., "I": .., "R": .., "F1": .., ..., "FAIR": .. },
    "score_total":   { ...ίδια keys... },
    "score_percent": { ...ίδια keys... },
    "maturity":      { "F": .., "A": .., "I": .., "R": .., "FAIR": .. },
    "status_total":  { ... }, "status_passed": { ... }
  },
  "harvested_metadata": [ ... ]
}
```
`score_percent` = earned / total × 100, ανά F/A/I/R, ανά υπο-αρχή (F1…R1.3) και συνολικά (`"FAIR"`).

---

## 2. FAIR-Checker

### Request
`GET /api/check/legacy/metrics_all?url=<DOI ή URL>` (JSON)
ή `GET /api/check/metrics_all?url=...` (JSON-LD)
ή `GET /api/check/metric_<TAG>?url=...` (ένα metric).
Χωρίς auth και χωρίς άλλες παραμέτρους.

### Πώς βαθμολογεί
Για κάθε metric τρέχει πρώτα το **strong** check. Αν δώσει 2, τέλος. Αλλιώς τρέχει το **weak** check: αν δώσει 1, τέλος. Αλλιώς 0. Όλοι οι έλεγχοι γίνονται με SPARQL πάνω σε έναν ενιαίο RDF γράφο, που μαζεύεται με content negotiation, DataCite JSON-LD και τα metadata της σελίδας. Αν συμβεί σφάλμα, το score είναι 0.

### Response
Legacy JSON (πίνακας με 12 αντικείμενα):
```json
[
  {
    "metric": "F1A",
    "score": "2",                  // string: "0" | "1" | "2"
    "target_uri": "...",
    "eval_time": "0:00:01.23",
    "recommendation": "...",
    "comment": "<log>"
  }
]
```
JSON-LD: ένας κόμβος `dqv:QualityMeasurement` ανά metric, με πεδία `dqv:computedOn` (URL), `dqv:isMeasurementOf` (tag), `dqv:value` (0/1/2), `prov:generatedAtTime`.
**Καμία συνολική βαθμολογία στο API.** Το UI υπολογίζει Σ / (2 × 12) × 100.

---

## 3. FAIR Enough (collection `fair-enough-data`)

### Request
`POST /evaluations`
```json
{ "subject": "https://doi.org/10.5281/zenodo.8435696", "collection": "fair-enough-data" }
```

### Πώς βαθμολογεί
Κάθε test είναι ξεχωριστή υπηρεσία που επιστρέφει **0 ή 1**. Ένα test με πολλές επιτυχίες κρατά 1 και τις επιπλέον τις μετρά ως `bonus`, που δεν προσμετράται. Το συνολικό είναι `score` = πλήθος tests με 1, `score_max` = 22, `score_percent` = score / 22 × 100. Αν ένα test αποτύχει (HTTP error), μετρά ως 0.

### Response
```json
{
  "@id": "<base>/evaluations/<sha1>",
  "subject": "...", "collection": "fair-enough-data",
  "score": 14, "score_max": 22, "score_percent": 63.64,
  "duration": "12.3",
  "metadata": { "title": [..], "description": [..], "license": [..], "created": [..] },
  "contains": {
    "https://w3id.org/fair-enough/metrics/tests/f1-metadata-identifier-unique": [
      {
        "@id": "...",
        "@type": ["http://fairmetrics.org/resources/metric_evaluation_result"],
        "http://semanticscience.org/resource/SIO_000300": [{ "@value": 1.0 }],   // score 0/1
        "http://semanticscience.org/resource/SIO_000332": [{ "@value": "<subject>" }],
        "http://schema.org/comment": [{ "@value": "<log>" }],
        "http://schema.org/softwareVersion": [{ "@value": "0.1.0" }],
        "http://semanticscience.org/resource/metadata": { ... }
      }
    ]
  }
}
```
Δεν υπάρχει άθροισμα ανά F/A/I/R· βγαίνει από την αρχή κάθε test (πίνακας παραπάνω).

---

## 4. FAIR Evaluator (Gen2), μέσω FAIR Enough

### Request
Ίδιο με το FAIR Enough, με `"collection": "fair-evaluator-maturity-indicators"`. Το FAIR Enough καλεί τα αρχικά Ruby tests στο `https://w3id.org/FAIR_Tests/tests/gen2_*`.

### Πώς βαθμολογεί
Κάθε test επιστρέφει **0 ή 1** (`SIO_000300`), στο ίδιο JSON-LD με το FAIR Enough. Σύνολο: passed / 22. Τα weak/strong είναι ξεχωριστά tests, άρα ένα «strong» pass συνήθως φέρνει και το «weak».

---

## 5. FAIR EVA (4.0 + plugin `oai_pmh`)

### Request
`POST /v1.0/rda/rda_all` (χωρίς auth)
```json
{
  "id": "10.5281/zenodo.8435696",          // DOI, ή σκέτο "8435696"
  "repo": "oai_pmh",                       // ποιο plugin (ποιο είδος αποθετηρίου)
  "api_endpoint": "https://zenodo.org/oai2d",
  "lang": "en"
}
```
Για ένα μόνο indicator: `POST /v1.0/rda/rda_f1_01m` με το ίδιο body.

### Πώς βαθμολογεί
- Κάθε indicator δίνει `points` **0–100**. Σε κάποια το score είναι συνεχές, π.χ. % όρων που βρέθηκαν.
- `test_status`: **pass** αν ≥ 75, **indeterminate** αν > 50 και < 75, αλλιώς **fail**.
- Βάρος ανά indicator (`score.weight`): **20** Essential, **15** Important, **10** Useful.
- **Δεν υπάρχει συνολικό score στο API.** Ο τύπος του paper και του client είναι Σ(points × weight) / Σweight, ανά αρχή ή συνολικά.
- Οι έλεγχοι διαβάζουν τα πεδία που ορίζει το `config.ini` του plugin (π.χ. ποιο πεδίο είναι identifier, ποιο license). Με το `oai_pmh` τα metadata είναι μόνο **Dublin Core (`oai_dc`)**.

### Response
```json
{
  "10.5281/zenodo.8435696": {
    "findable": {
      "rda_f1_01m": {
        "name": "rda_f1_01m",
        "msg": [ { "message": "...", "points": 100 } ],
        "points": 100,
        "color": "#2ECC71",
        "test_status": "pass",
        "score": { "earned": 100, "total": 100, "weight": 20 }
      }
    },
    "accessible": { ... }, "interoperable": { ... }, "reusable": { ... }
  },
  "evaluator_logs": [ "..." ]
}
```
Αν ένα indicator πετάξει σφάλμα, εμφανίζεται ως `"name": "[ERROR] - rda_..."`. **Προσοχή:** σε αυτή την περίπτωση το `points` του κρατά την τιμή του **προηγούμενου** indicator, γιατί η μεταβλητή δεν μηδενίζεται στον κώδικα. Τα errors πρέπει να φιλτράρονται. Αν αποτύχει η ανάκτηση των metadata, το API επιστρέφει HTTP 400 με απλό string.

---

## 6. Fair-Way (LLM)

### Request
Ασύγχρονο, σε τρία βήματα:
1. `POST /api/OnlineAnalyze` με body `{"url": "https://doi.org/10.5281/zenodo.8435696", "advancedTests": []}`. Επιστρέφει `task_id` (HTTP 202).
2. `GET /api/Status/{task_id}`, μέχρι να ολοκληρωθεί.
3. `GET /api/Results/{task_id}`.

### Πώς βαθμολογεί
Ένα LLM (Ollama τοπικά ή OpenAI) διαβάζει τα metadata σε κομμάτια και απαντά σε κάθε test σε JSON. Python κώδικας μετατρέπει τις απαντήσεις σε πόντους. Αν μια κλήση LLM αποτύχει, το metric παίρνει 0 χωρίς σήμα σφάλματος.

### Response
```json
{
  "success": true, "task_id": "...",
  "fair_assessment": {
    "metrics": {
      "FsF_F1_01D": {
        "metric_id": "FsF_F1_01D", "metric_name": "...", "principle": "findable",
        "test_results": {
          "FsF_F1_01D-1": { "success": true, "identifier": "https://doi.org/..." },
          "FsF_F1_01D-2": { "success": true, "comment": "Identifier resolved" }
        },
        "score": 1.0, "out_of": 1
      }
    },
    "summary": {
      "title": "...", "identifier": "...", "total_metrics": 12,
      "score_summary": {
        "score":         { "F": .., "A": .., "I": .., "R": .., "U": 0 },
        "score_out_of":  { ... },
        "score_percent": { ... }      // κλάσμα 0–1, όχι 0–100
      },
      "LLM": "mistral-small"
    }
  }
}
```

---