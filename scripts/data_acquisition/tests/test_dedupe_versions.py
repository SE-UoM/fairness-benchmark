"""Tests for scripts/data_acquisition/03_dedupe_versions.py on a tiny synthetic CSV. Run: pytest scripts/data_acquisition/tests"""

import csv
import importlib.util
import tempfile
from pathlib import Path

# The script name starts with a digit, so it can't be imported normally
_spec = importlib.util.spec_from_file_location(
    "dedupe_versions", Path(__file__).resolve().parents[1] / "03_dedupe_versions.py"
)
dedupe_versions = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dedupe_versions)

Z = "10.5281/zenodo."
F = "10.6084/m9.figshare.42"
ROWS = [
    # Zenodo: concept 100 + versions 101..103 (IsVersionOf + IsPreviousVersionOf chain); 103 wins as
    # the only non-superseded version despite lower version text
    dict(doi=Z + "100", registered="2020-01-01"),
    dict(doi=Z + "101", version="v1.0", registered="2020-01-01", is_version_of=Z + "100", is_previous_version_of=Z + "102"),
    dict(doi=Z + "102", version="v1.1", registered="2020-02-01", is_version_of=Z + "100", is_previous_version_of=Z + "103"),
    dict(doi=Z + "103", version="v1.0", registered="2020-01-15", is_version_of=Z + "100"),
    # Figshare: concept + .v1/.v2, versions point IsPreviousVersionOf at the concept (as live data does)
    dict(doi=F, registered="2020-01-01"),
    dict(doi=F + ".v1", registered="2020-01-01", is_previous_version_of=F),
    dict(doi=F + ".v2", registered="2020-01-02", is_previous_version_of=F),
    # Mendeley .1/.2, no concept row present
    dict(doi="10.17632/abc123.1", registered="2020-05-01"),
    dict(doi="10.17632/abc123.2", registered="2020-04-01"),
    # Standalone
    dict(doi="10.1234/alone", version="3"),
    # Same version, tie broken by registered date
    dict(doi="10.9/a", version="1.0", registered="2021-01-01", is_version_of="10.9/concept"),
    dict(doi="10.9/b", version="1.0", registered="2021-06-01", is_version_of="10.9/concept"),
]
EXPECT = {  # group_id -> (kept doi, n_versions)
    Z + "100": (Z + "103", 4),
    F: (F + ".v2", 3),
    "10.17632/abc123": ("10.17632/abc123.2", 2),
    "10.1234/alone": ("10.1234/alone", 1),
    "10.9/concept": ("10.9/b", 2),
}


def test_dedupe_keeps_latest_version_per_group():
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp, "in.csv"), Path(tmp, "out.csv")
        with open(src, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=dedupe_versions.FIELDNAMES)
            w.writeheader()
            w.writerows(ROWS)

        assert dedupe_versions.dedupe(src.as_posix(), dst.as_posix()) == (len(ROWS), len(EXPECT))

        with open(dst, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
    assert list(rows[0]) == dedupe_versions.FIELDNAMES + ["group_id", "n_versions"]
    assert {r["group_id"]: (r["doi"], int(r["n_versions"])) for r in rows} == EXPECT
