"""FAIR EVA adapter: calls the local FAIR EVA (tools/fair-eva-setup) and maps its response to one row.
The API returns 41 RDA indicators and no total, so none is computed here.

FAIR EVA reads a record's metadata over OAI-PMH, and neither Kaggle nor Hugging Face has an OAI-PMH
endpoint, so their DOIs get error rows with empty scores (see the README)."""

import json
import os
import re

import requests

DEFAULT_URL = "http://127.0.0.1:9090/v1.0/rda/rda_all"
DEFAULT_OAI_ENDPOINT = "https://zenodo.org/oai2d"  # same as test-fair-eva.ps1
TIMEOUT = 900  # seconds, same as test-fair-eva.ps1
# The 41 indicators per principle, as the API returns them (x-indicator paths in fair-api.yaml)
INDICATORS = {
    "findable": ["rda_f1_01d", "rda_f1_01m", "rda_f1_02d", "rda_f1_02m", "rda_f2_01m", "rda_f3_01m",
                 "rda_f4_01m"],
    "accessible": ["rda_a1_01m", "rda_a1_02d", "rda_a1_02m", "rda_a1_03d", "rda_a1_03m", "rda_a1_04d",
                   "rda_a1_04m", "rda_a1_05d", "rda_a1_1_01d", "rda_a1_1_01m", "rda_a1_2_01d", "rda_a2_01m"],
    "interoperable": ["rda_i1_01d", "rda_i1_01m", "rda_i1_02d", "rda_i1_02m", "rda_i2_01d", "rda_i2_01m",
                      "rda_i3_01d", "rda_i3_01m", "rda_i3_02d", "rda_i3_02m", "rda_i3_03m", "rda_i3_04m"],
    "reusable": ["rda_r1_01m", "rda_r1_1_01m", "rda_r1_1_02m", "rda_r1_1_03m", "rda_r1_2_01m",
                 "rda_r1_2_02m", "rda_r1_3_01d", "rda_r1_3_01m", "rda_r1_3_02d", "rda_r1_3_02m"],
}
SCORE_FIELDS = ["earned", "total"]


def indicator_column(principle, indicator, field):
    """e.g. ("findable", "rda_f1_01d", "earned") -> "fair_eva_findable_rda_f1_01d_earned"."""
    return f"fair_eva_{principle}_{indicator}_{field}"


COLUMNS = ["doi",
           *[indicator_column(p, i, f) for p, inds in INDICATORS.items() for i in inds for f in SCORE_FIELDS],
           "fair_eva_results", "fair_eva_error"]


def _record(raw):
    """The one entry of the response that isn't evaluator_logs: the record's results by principle."""
    return next(v for k, v in raw.items() if k != "evaluator_logs")


class FairEvaTool:
    name = "fair_eva"
    columns = COLUMNS
    # Every request attaches its log collector to the plugin's shared logger, so parallel requests
    # get each other's evaluator_logs (measured 2026-10-23). run_analysis.py caps --workers at this.
    max_workers = 1
    # Reference check (process.py), see FujiTool. No total exists, so all 41 earned scores are
    # compared. Same Zenodo DOI as the other tools, in tools/fair-eva-setup/results/
    reference_doi = "10.5281/zenodo.8435696"
    check_column = [indicator_column(p, i, "earned") for p, inds in INDICATORS.items() for i in inds]

    def __init__(self, url=None, oai_endpoint=None):
        self.url = url or os.environ.get("FAIR_EVA_URL", DEFAULT_URL)
        self.oai_endpoint = oai_endpoint or os.environ.get("FAIR_EVA_OAI_ENDPOINT", DEFAULT_OAI_ENDPOINT)

    def assess(self, doi):
        # The plugin expects the bare DOI and finds the OAI identifier itself
        pid = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi)
        body = {"id": pid, "repo": "oai_pmh", "api_endpoint": self.oai_endpoint, "lang": "en"}
        try:
            r = requests.post(self.url, json=body, timeout=TIMEOUT)
        except requests.Timeout:
            raise RuntimeError(f"timeout after {TIMEOUT} s") from None
        except requests.ConnectionError as e:
            raise RuntimeError(f"connection error: {e}") from None
        if r.status_code != 200:  # e.g. 400 when the OAI-PMH endpoint has no record for the DOI
            raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
        try:
            raw = r.json()
        except ValueError:
            raise RuntimeError(f"response is not JSON: {r.text[:300]}") from None
        record = _record(raw) if isinstance(raw, dict) and len(raw) > 1 else None
        missing = [f"{p}/{i}" for p, inds in INDICATORS.items() for i in inds
                   if not isinstance(record, dict) or i not in (record.get(p) or {})]
        if missing:
            raise RuntimeError(f"response lacks {len(missing)} indicators, e.g. {missing[0]}: {r.text[:300]}")
        return raw

    def to_row(self, doi, raw):
        record = _record(raw)
        row = {"doi": doi}
        for principle, inds in INDICATORS.items():
            for ind in inds:
                result = record[principle][ind]
                # An indicator that failed is renamed "[ERROR] - ..." and carries the previous
                # indicator's points (FAIR EVA bug), so its scores are left empty
                failed = str(result.get("name", "")).startswith("[ERROR]")
                for field in SCORE_FIELDS:
                    row[indicator_column(principle, ind, field)] = None if failed else (result.get("score") or {}).get(field)
        row["fair_eva_results"] = json.dumps(raw, ensure_ascii=False)
        row["fair_eva_error"] = None
        return row
