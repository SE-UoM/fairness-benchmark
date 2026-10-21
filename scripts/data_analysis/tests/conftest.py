"""Shared test helpers. Run: pytest scripts/data_analysis/tests"""

import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class FakeTool:
    """Implements tools/base.py:FairTool without a network. DOIs in `fail` raise; the reference
    DOI returns the values in `ref_values` in turn, then 1.0."""
    name = "fake"
    columns = ["doi", "fake_score", "fake_error"]
    reference_doi = "ref"
    check_column = "fake_score"

    def __init__(self, fail=(), ref_values=()):
        self.fail = set(fail)
        self.ref_values = list(ref_values)
        self.calls = []
        self._lock = threading.Lock()

    def assess(self, doi):
        with self._lock:
            self.calls.append(doi)
            if doi in self.fail:
                raise RuntimeError("boom")
            if doi == self.reference_doi:
                return {"score": self.ref_values.pop(0) if self.ref_values else 1.0}
        return {"score": 0.5}

    def to_row(self, doi, raw):
        return {"doi": doi, "fake_score": raw["score"], "fake_error": None}
