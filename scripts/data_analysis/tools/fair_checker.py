"""FAIR-Checker adapter: calls the local FAIR-Checker (tools/fair-checker-setup) and maps its response
to one row. The API returns 12 metric scores (0/1/2) and no total, so none is computed here."""

import json
import os
import re

import requests

DEFAULT_URL = "http://127.0.0.1:5000/api/check/legacy/metrics_all"
TIMEOUT = 900  # seconds, same as test-fair-checker.ps1
# The order the API always returns them in (FAIRMetricsFactory.get_FC_metrics)
METRICS = ["F1A", "F1B", "F2A", "F2B", "A11", "A12", "I1", "I2", "I3", "R11", "R12", "R13"]


def metric_column(metric):
    """e.g. "F1A" -> "fair_checker_f1a_metric"."""
    return f"fair_checker_{metric.lower()}_metric"


COLUMNS = ["doi", *map(metric_column, METRICS), "fair_checker_results", "fair_checker_error"]


class FairCheckerTool:
    name = "fair_checker"
    columns = COLUMNS
    # FAIR-Checker 1.3.4 shares one object per metric between requests, so parallel requests mix
    # up their results. run_analysis.py caps --workers at this.
    max_workers = 1
    # Reference check (process.py), see FujiTool. No total exists, so all 12 scores are compared.
    # Same Zenodo DOI; F1A..R13 = 2 2 1 1 2 2 1 1 0 2 2 1 in tools/fair-checker-setup/results/
    reference_doi = "10.5281/zenodo.8435696"
    check_column = [metric_column(m) for m in METRICS]

    def __init__(self, url=None):
        self.url = url or os.environ.get("FAIR_CHECKER_URL", DEFAULT_URL)

    def assess(self, doi):
        target = doi if re.match(r"^https?://", doi) else f"https://doi.org/{doi}"
        try:
            r = requests.get(self.url, params={"url": target}, timeout=TIMEOUT)
        except requests.Timeout:
            raise RuntimeError(f"timeout after {TIMEOUT} s") from None
        except requests.ConnectionError as e:
            raise RuntimeError(f"connection error: {e}") from None
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
        try:
            raw = r.json()
        except ValueError:
            raise RuntimeError(f"response is not JSON: {r.text[:300]}") from None
        if not isinstance(raw, list) or len(raw) != len(METRICS) or not all(isinstance(m, dict) for m in raw):
            raise RuntimeError(f"expected a list of {len(METRICS)} metrics: {r.text[:300]}")
        # Results from FAIR-Checker's cache come back with an empty name, so position is what
        # identifies a metric; a name that is there must agree with it
        for expected, m in zip(METRICS, raw):
            if m.get("metric") and m["metric"] != expected:
                raise RuntimeError(f"metric {m['metric']} where {expected} was expected")
        return raw

    def to_row(self, doi, raw):
        return {
            "doi": doi,
            # The API sends scores as strings ("0", "1", "2")
            **{metric_column(name): int(m["score"]) for name, m in zip(METRICS, raw)},
            "fair_checker_results": json.dumps(raw, ensure_ascii=False),
            "fair_checker_error": None,
        }
