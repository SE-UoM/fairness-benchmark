import time

import pytest

import process
from conftest import FakeTool


def run(tool, dois, workers=4, batch_size=3):
    batches = []
    process.run(tool, dois, workers, batch_size, batches.append, wait=0)
    return batches


def test_every_doi_one_row_and_failures_become_error_rows():
    dois = [f"d{i}" for i in range(10)]
    batches = run(FakeTool(fail={"d4"}), dois)
    rows = [r for b in batches for r in b]
    assert sorted(r["doi"] for r in rows) == sorted(dois)
    bad = next(r for r in rows if r["doi"] == "d4")
    assert bad == {"doi": "d4", "fake_error": "RuntimeError: boom"}
    assert all(r["fake_error"] is None for r in rows if r["doi"] != "d4")


def test_baseline_failure_stops_before_any_doi():
    tool = FakeTool(fail={"ref"})
    with pytest.raises(process.ReferenceCheckFailed, match="baseline"):
        run(tool, ["d1", "d2"])
    assert tool.calls == ["ref"]


def test_reference_drop_halves_workers_and_clean_batches_double_them_back(monkeypatch):
    workers_seen = []
    real = process._run_batch
    monkeypatch.setattr(process, "_run_batch", lambda t, b, w, *a: (workers_seen.append(w), real(t, b, w))[1])
    # baseline 1.0, batch 1 ok, batch 2 drops twice (each followed by a recovery re-check 1.0),
    # retried batch 2 ok, then batches 3 and 4 ok
    tool = FakeTool(ref_values=[1.0, 1.0, 0.5, 1.0, 0.5, 1.0, 1.0])
    batches = run(tool, [f"d{i}" for i in range(12)])
    assert [[r["doi"] for r in b] for b in batches] == [
        ["d0", "d1", "d2"], ["d3", "d4", "d5"], ["d6", "d7", "d8"], ["d9", "d10", "d11"]]
    assert workers_seen == [4, 4, 2, 1, 2, 4]


def test_reference_never_recovers_keeps_saved_batches():
    tool = FakeTool(ref_values=[1.0, 1.0] + [0.5] * 50)
    batches = []
    with pytest.raises(process.ReferenceCheckFailed):
        process.run(tool, [f"d{i}" for i in range(6)], 2, 3, batches.append, wait=0)
    assert [[r["doi"] for r in b] for b in batches] == [["d0", "d1", "d2"]]


def test_progress_lines_while_batch_runs(monkeypatch, caplog):
    class SlowTool(FakeTool):
        def assess(self, doi):
            time.sleep(0.05)
            return super().assess(doi)

    monkeypatch.setattr(process, "HEARTBEAT", 0.01)
    with caplog.at_level("INFO", logger="process"):
        run(SlowTool(), [f"d{i}" for i in range(4)], workers=1, batch_size=4)
    lines = [r.getMessage() for r in caplog.records if "ETA" in r.getMessage()]
    assert len(lines) > 1  # ticks during the batch, plus the line after it
    assert lines[-1].startswith("batch 1/1 | 4/4 DOIs (100.00%), 0 errors")


def test_reference_doi_in_input_is_not_assessed_twice_in_a_batch():
    tool = FakeTool()
    batches = run(tool, ["d1", "ref", "d2"])
    assert [r["doi"] for r in batches[0]] == ["d1", "ref", "d2"]
    assert tool.calls.count("ref") == 2  # baseline + its own row in the batch
