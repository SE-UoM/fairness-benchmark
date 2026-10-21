"""F-UJI adapter mapping against the saved reference response, and the README column table."""

import json
import re
from pathlib import Path

from tools import TOOLS
from tools.fuji import COLUMNS, FujiTool

REPO = Path(__file__).resolve().parents[3]
REFERENCE = REPO / "tools" / "fuji-setup" / "results" / "10.5281_zenodo.8435696.json"
README = Path(__file__).resolve().parents[1] / "README.md"


def load_reference():
    return json.loads(REFERENCE.read_text(encoding="utf-8"))


def test_reference_response_row():
    raw = load_reference()
    row = FujiTool(auth=("u", "p")).to_row("10.5281/zenodo.8435696", raw)
    assert list(row) == COLUMNS and len(COLUMNS) == 67
    assert row["fuji_score_earned_fair"] == 23
    assert row["fuji_score_percent_fair"] == 88.46
    assert row["fuji_score_percent_f"] == 85.71
    assert row["fuji_score_percent_a1_1"] == 100
    assert row["fuji_maturity_fair"] == 2.5
    assert row["fuji_maturity_i2"] == 0
    assert row["fuji_software_version"] == "4.0.1"
    assert row["fuji_assessed_at"] == raw["start_timestamp"]
    assert row["normalized_object_identifier"] == "10.5281/zenodo.8435696"
    assert row["resolved_url"] == "https://zenodo.org/records/8435696"
    assert row["fuji_error"] is None
    assert json.loads(row["fuji_results"]) == raw


def test_missing_summary_key_is_empty():
    raw = load_reference()
    del raw["summary"]["maturity"]["I2"]
    row = FujiTool(auth=("u", "p")).to_row("x", raw)
    assert row["fuji_maturity_i2"] is None and row["fuji_maturity_i1"] == 3


def test_missing_credentials(monkeypatch, tmp_path):
    import tools.fuji
    monkeypatch.setattr(tools.fuji, "ENV_FILE", tmp_path / ".env")
    try:
        FujiTool()
    except ValueError as e:
        assert ".env" in str(e)
    else:
        raise AssertionError("expected ValueError")


def test_connection_error_raises():
    tool = FujiTool(auth=("u", "p"), url="http://127.0.0.1:9/nothing")
    try:
        tool.assess("10.1/x")
    except RuntimeError as e:
        assert "connection error" in str(e)
    else:
        raise AssertionError("expected RuntimeError")


def test_readme_documents_every_column():
    text = README.read_text(encoding="utf-8")
    for name, tool in TOOLS.items():
        # The table under "### Columns: <name>" lists one `column` per row
        section = text.split(f"### Columns: {name}\n", 1)[1].split("\n#", 1)[0]
        documented = re.findall(r"^\| `([^`]+)` \|", section, flags=re.M)
        assert documented == tool.columns, f"README columns for {name} differ from {tool.__name__}.columns"
