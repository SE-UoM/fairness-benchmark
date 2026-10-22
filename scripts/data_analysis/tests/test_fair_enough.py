"""FAIR Enough adapter mapping against the saved reference response."""

import json
from pathlib import Path

from tools.fair_enough import COLUMNS, FairEnoughTool

REFERENCE = (Path(__file__).resolve().parents[3] / "tools" / "fair-enough-setup" / "results"
             / "10.5281_zenodo.8435696.json")


def test_reference_response_row():
    raw = json.loads(REFERENCE.read_text(encoding="utf-8"))
    row = FairEnoughTool().to_row("10.5281/zenodo.8435696", raw)
    assert list(row) == COLUMNS
    assert row["fair_enough_score"] == 14
    assert row["fair_enough_max"] == 22
    assert row["fair_enough_total"] == 63.64
    assert row["fair_enough_error"] is None
    assert json.loads(row["fair_enough_results"]) == raw


def test_connection_error_raises():
    tool = FairEnoughTool(url="http://127.0.0.1:9/nothing")
    try:
        tool.assess("10.1/x")
    except RuntimeError as e:
        assert "connection error" in str(e)
    else:
        raise AssertionError("expected RuntimeError")
