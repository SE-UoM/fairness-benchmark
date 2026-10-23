"""FAIR EVA adapter mapping against the saved reference response. The adapter is not registered
(see tools/fair_eva.py), so test_fuji's README check doesn't cover it; this file checks its columns."""

import json
import re
from pathlib import Path

from tools.fair_eva import COLUMNS, FairEvaTool

REFERENCE = (Path(__file__).resolve().parents[3] / "tools" / "fair-eva-setup" / "results"
             / "10.5281_zenodo.8435696.json")
README = Path(__file__).resolve().parents[1] / "README.md"


def load_reference():
    return json.loads(REFERENCE.read_text(encoding="utf-8"))


def test_reference_response_row():
    raw = load_reference()
    row = FairEvaTool().to_row("10.5281/zenodo.8435696", raw)
    assert list(row) == COLUMNS and len(COLUMNS) == 2 + 41 * 2 + 1
    assert row["fair_eva_findable_rda_f1_01d_earned"] == 100
    assert row["fair_eva_findable_rda_f2_01m_earned"] == 40
    assert row["fair_eva_findable_rda_f2_01m_total"] == 100
    assert row["fair_eva_accessible_rda_a2_01m_earned"] == 50
    assert row["fair_eva_reusable_rda_r1_01m_earned"] == 0
    assert row["fair_eva_error"] is None
    assert json.loads(row["fair_eva_results"]) == raw


def test_error_indicator_is_empty():
    raw = load_reference()
    ind = raw["10.5281/zenodo.8435696"]["findable"]["rda_f2_01m"]
    ind["name"] = "[ERROR] - rda_f2_01m"  # FAIR EVA keeps the previous indicator's points here
    row = FairEvaTool().to_row("x", raw)
    assert row["fair_eva_findable_rda_f2_01m_earned"] is None
    assert row["fair_eva_findable_rda_f2_01m_total"] is None
    assert row["fair_eva_findable_rda_f1_01d_earned"] == 100


def test_missing_indicator_raises(monkeypatch):
    raw = load_reference()
    del raw["10.5281/zenodo.8435696"]["reusable"]["rda_r1_01m"]

    class Response:
        status_code = 200
        text = ""
        def json(self):
            return raw

    monkeypatch.setattr("tools.fair_eva.requests.post", lambda *a, **k: Response())
    try:
        FairEvaTool().assess("x")
    except RuntimeError as e:
        assert "reusable/rda_r1_01m" in str(e)
    else:
        raise AssertionError("expected RuntimeError")


def test_readme_documents_every_column():
    text = README.read_text(encoding="utf-8")
    section = text.split("### Columns: fair_eva\n", 1)[1].split("\n#", 1)[0]
    documented = re.findall(r"^\| `([^`]+)` \|", section, flags=re.M)
    assert documented == COLUMNS
