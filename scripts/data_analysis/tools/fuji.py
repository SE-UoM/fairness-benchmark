"""F-UJI adapter: calls the local F-UJI (tools/fuji-setup) and maps its response to one row.
Field meanings: tools/fuji-setup/results/fuji-results-details.md"""

import json
import os
import re
from pathlib import Path

import requests
from dotenv import dotenv_values

ENV_FILE = Path(__file__).resolve().parents[3] / "tools" / "fuji-setup" / ".env"
DEFAULT_URL = "http://127.0.0.1:1071/fuji/api/v1/evaluate"
TIMEOUT = 900  # seconds, same as test-fuji.ps1
# Same request as tools/fuji-setup/test-fuji.ps1
REQUEST = {"metric_version": "metrics_v0.8", "use_datacite": True, "use_headless": True, "test_debug": True}

# Top-level response keys copied as-is
RUN_INFO = {
    "fuji_metric_specification": "metric_specification",
    "fuji_metric_version": "metric_version",
    "fuji_software_version": "software_version",
    "fuji_total_metrics": "total_metrics",
}
SUMMARY_BLOCKS = ["score_earned", "score_percent", "maturity"]
# Fixed by metrics v0.8
SUMMARY_KEYS = ["F", "A", "I", "R", "F1", "F2", "F3", "F4", "A1", "A1.1", "A1.2",
                "I1", "I2", "I3", "R1", "R1.1", "R1.2", "R1.3", "FAIR"]


def summary_column(block, key):
    """e.g. ("score_percent", "A1.1") -> "fuji_score_percent_a1_1"."""
    return f"fuji_{block}_{key.lower().replace('.', '_')}"


COLUMNS = ["doi", "normalized_object_identifier", "resolved_url", *RUN_INFO, "fuji_assessed_at",
           *[summary_column(b, k) for b in SUMMARY_BLOCKS for k in SUMMARY_KEYS],
           "fuji_results", "fuji_error"]


class FujiTool:
    name = "fuji"
    columns = COLUMNS
    # Reference check (process.py): when remote sites block F-UJI for sending too many requests,
    # F-UJI doesn't report an error, it just gives a lower score. This DOI's score shouldn't change,
    # so it is re-assessed with every batch; if it drops below the run's starting value, the batch
    # is discarded and redone more slowly. Any stable DOI works; this is the one we checked by hand
    # (88.46 % in tools/fuji-setup/results/). It lives on Zenodo, so it only notices Zenodo blocking us.
    reference_doi = "10.5281/zenodo.8435696"
    check_column = "fuji_score_percent_fair"

    def __init__(self, auth=None, url=None):
        self.url = url or os.environ.get("FUJI_URL", DEFAULT_URL)
        if auth is None:
            env = dotenv_values(ENV_FILE)
            if not env.get("FUJI_USER") or not env.get("FUJI_PASSWORD"):
                raise ValueError(f"F-UJI credentials missing: set FUJI_USER and FUJI_PASSWORD in {ENV_FILE}")
            auth = (env["FUJI_USER"], env["FUJI_PASSWORD"])
        self.auth = auth

    def assess(self, doi):
        target = doi if re.match(r"^https?://", doi) else f"https://doi.org/{doi}"
        try:
            # No shared Session: requests doesn't guarantee Session is thread-safe
            r = requests.post(self.url, json={"object_identifier": target, **REQUEST},
                              auth=self.auth, timeout=TIMEOUT)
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
        # F-UJI sometimes answers 200 with an error body
        if not isinstance(raw, dict) or not isinstance(raw.get("summary"), dict):
            raise RuntimeError(f"response has no summary: {r.text[:300]}")
        return raw

    def to_row(self, doi, raw):
        summary = raw.get("summary") or {}
        return {
            "doi": doi,
            "normalized_object_identifier": (raw.get("request") or {}).get("normalized_object_identifier"),
            "resolved_url": raw.get("resolved_url"),
            **{col: raw.get(key) for col, key in RUN_INFO.items()},
            "fuji_assessed_at": raw.get("start_timestamp"),
            **{summary_column(b, k): (summary.get(b) or {}).get(k) for b in SUMMARY_BLOCKS for k in SUMMARY_KEYS},
            "fuji_results": json.dumps(raw, ensure_ascii=False),
            "fuji_error": None,
        }
