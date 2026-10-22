"""FAIR Enough adapter: calls the local FAIR Enough (tools/fair-enough-setup) and maps its response to
one row. The API gives only an overall score (tests passed out of 22); there are no F/A/I/R totals."""

import json
import os
import re

import requests

DEFAULT_URL = "http://127.0.0.1:8100/evaluations"
COLLECTION = "raise-local-data"  # the 22 tests running locally; the other collections call public servers
TIMEOUT = 900  # seconds, same as test-fair-enough.ps1

COLUMNS = ["doi", "fair_enough_score", "fair_enough_max", "fair_enough_total",
           "fair_enough_results", "fair_enough_error"]


class FairEnoughTool:
    name = "fair_enough"
    columns = COLUMNS
    # Reference check (process.py), see FujiTool: same Zenodo DOI, 63.64 % in tools/fair-enough-setup/results/
    reference_doi = "10.5281/zenodo.8435696"
    check_column = "fair_enough_total"

    def __init__(self, url=None):
        self.url = url or os.environ.get("FAIR_ENOUGH_URL", DEFAULT_URL)

    def assess(self, doi):
        subject = doi if re.match(r"^https?://", doi) else f"https://doi.org/{doi}"
        try:
            r = requests.post(self.url, json={"subject": subject, "collection": COLLECTION}, timeout=TIMEOUT)
        except requests.Timeout:
            raise RuntimeError(f"timeout after {TIMEOUT} s") from None
        except requests.ConnectionError as e:
            raise RuntimeError(f"connection error: {e}") from None
        if r.status_code not in (200, 201):  # FAIR Enough answers 201 Created
            raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
        try:
            raw = r.json()
        except ValueError:
            raise RuntimeError(f"response is not JSON: {r.text[:300]}") from None
        if not isinstance(raw, dict) or raw.get("score_percent") is None:
            raise RuntimeError(f"response has no score_percent: {r.text[:300]}")
        return raw

    def to_row(self, doi, raw):
        return {
            "doi": doi,
            "fair_enough_score": raw.get("score"),
            "fair_enough_max": raw.get("score_max"),
            "fair_enough_total": raw.get("score_percent"),
            "fair_enough_results": json.dumps(raw, ensure_ascii=False),
            "fair_enough_error": None,
        }
