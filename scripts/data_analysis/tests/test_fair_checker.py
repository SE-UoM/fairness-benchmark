"""FAIR-Checker adapter mapping against the saved reference response, and the multi-column
reference check it relies on."""

import json
from pathlib import Path

import process
from tools.fair_checker import COLUMNS, FairCheckerTool

REFERENCE = (Path(__file__).resolve().parents[3] / "tools" / "fair-checker-setup" / "results"
             / "10.5281_zenodo.8435696.json")


def load_reference():
    return json.loads(REFERENCE.read_text(encoding="utf-8"))


def test_reference_response_row():
    raw = load_reference()
    row = FairCheckerTool().to_row("10.5281/zenodo.8435696", raw)
    assert list(row) == COLUMNS and len(COLUMNS) == 15
    scores = [row[c] for c in FairCheckerTool.check_column]
    assert scores == [2, 2, 1, 1, 2, 2, 1, 1, 0, 2, 2, 1]
    assert row["fair_checker_error"] is None
    assert json.loads(row["fair_checker_results"]) == raw


def test_cached_metrics_without_name_map_by_position(monkeypatch):
    raw = load_reference()
    for m in raw[3:]:
        m["metric"] = ""  # what FAIR-Checker's cache branch returns

    class Response:
        status_code = 200
        text = ""
        def json(self):
            return raw

    monkeypatch.setattr("tools.fair_checker.requests.get", lambda *a, **k: Response())
    row = FairCheckerTool().to_row("x", FairCheckerTool().assess("x"))
    assert row["fair_checker_r13_metric"] == 1 and row["fair_checker_i3_metric"] == 0

    raw[0]["metric"] = "F1B"
    try:
        FairCheckerTool().assess("x")
    except RuntimeError as e:
        assert "F1B where F1A" in str(e)
    else:
        raise AssertionError("expected RuntimeError")


def test_reference_value_compares_every_column():
    tool = FairCheckerTool()
    row = tool.to_row("x", load_reference())
    assert process._reference_value(row, tool) == (2, 2, 1, 1, 2, 2, 1, 1, 0, 2, 2, 1)
    assert process._reference_value({**row, "fair_checker_error": "boom"}, tool) is None
