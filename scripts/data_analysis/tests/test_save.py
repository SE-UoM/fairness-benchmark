import pandas as pd
import pytest

from conftest import FakeTool
from save import ResultWriter


def ok(doi, score=0.5):
    return {"doi": doi, "fake_score": score, "fake_error": None}


def err(doi):
    return {"doi": doi, "fake_error": "RuntimeError: boom"}


def read(path):
    return pd.read_parquet(path) if path.suffix == ".parquet" else pd.read_csv(path)


def test_resume_skips_done_and_retries_errors(tmp_path):
    out = tmp_path / "out.parquet"
    with ResultWriter(out, FakeTool) as w:
        w.write_batch([ok("a"), err("b")])
    with ResultWriter(out, FakeTool) as w:  # parts not consolidated yet
        assert w.done_dois() == {"a"}
        w.consolidate()
    with ResultWriter(out, FakeTool) as w:  # only the output now
        assert w.done_dois() == {"a"}


@pytest.mark.parametrize("ext", [".parquet", ".csv"])
def test_consolidate_keeps_latest_row_per_doi(tmp_path, ext):
    out = tmp_path / f"out{ext}"
    with ResultWriter(out, FakeTool) as w:
        w.write_batch([ok("a"), err("b")])
        w.consolidate()
    with ResultWriter(out, FakeTool) as w:  # second run retries b, merging into the existing output
        w.write_batch([ok("b", 0.9)])
        w.consolidate()
    df = read(out)
    assert list(df.columns) == FakeTool.columns
    assert df["doi"].tolist() == ["a", "b"]
    assert df["fake_score"].tolist() == [0.5, 0.9]
    assert df["fake_error"].isna().all()
    assert not (tmp_path / f"out{ext}.parts").exists()


def test_tmp_part_is_ignored(tmp_path):
    out = tmp_path / "out.parquet"
    with ResultWriter(out, FakeTool) as w:
        w.write_batch([ok("a")])
        (w.parts / "part-000002.parquet.tmp").write_bytes(b"half a file")  # crash mid-write
        assert w.done_dois() == {"a"}
        w.consolidate()
    assert read(out)["doi"].tolist() == ["a"]


def test_lock_blocks_second_run_and_is_released(tmp_path):
    out = tmp_path / "out.parquet"
    with ResultWriter(out, FakeTool):
        with pytest.raises(RuntimeError, match="out.parquet.lock"):
            ResultWriter(out, FakeTool).__enter__()
    with ResultWriter(out, FakeTool):  # released on exit
        pass
    assert not (tmp_path / "out.parquet.lock").exists()


def test_lock_released_after_error(tmp_path):
    out = tmp_path / "out.parquet"
    with pytest.raises(KeyboardInterrupt):
        with ResultWriter(out, FakeTool):
            raise KeyboardInterrupt
    assert not (tmp_path / "out.parquet.lock").exists()
