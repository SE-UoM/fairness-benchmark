"""merge_results.py: full outer join on doi across result files, CSV and Parquet."""

import pandas as pd
import pytest

from merge_results import merge


def test_full_outer_join_on_doi(tmp_path):
    a = tmp_path / "a_results.parquet"
    b = tmp_path / "b_results.csv"
    pd.DataFrame({"doi": ["1", "2"], "a_score": [10, 20], "a_results": ["{}", "{}"], "a_error": [None, None]}
                 ).to_parquet(a, index=False)
    pd.DataFrame({"doi": ["2", "3"], "b_total": [0.5, 1.5], "b_error": [None, "boom"]}).to_csv(b, index=False)

    out = tmp_path / "all.csv"
    assert merge([a, b], out) == (3, 6)
    df = pd.read_csv(out, dtype={"doi": str})
    assert list(df.columns) == ["doi", "a_score", "a_results", "a_error", "b_total", "b_error"]
    assert list(df.doi) == ["1", "2", "3"]
    assert df.loc[df.doi == "2", ["a_score", "b_total"]].values.tolist() == [[20, 0.5]]
    assert df.loc[df.doi == "3", "a_score"].isna().all() and df.loc[df.doi == "3", "b_error"].item() == "boom"

    out = tmp_path / "all.parquet"
    assert merge([a, b], out, drop_json=True) == (3, 5)
    assert "a_results" not in pd.read_parquet(out).columns


def test_shards_are_stacked_before_the_join(tmp_path):
    shards = [tmp_path / "a_results_shard1of2.parquet", tmp_path / "a_results_shard2of2.parquet"]
    pd.DataFrame({"doi": ["1"], "a_score": [10.0], "a_error": [None]}).to_parquet(shards[0], index=False)
    pd.DataFrame({"doi": ["2"], "a_score": [None], "a_error": ["boom"]}).to_parquet(shards[1], index=False)
    b = tmp_path / "b_results.parquet"
    pd.DataFrame({"doi": ["1", "2"], "b_total": [0.5, 1.5]}).to_parquet(b, index=False)

    out = tmp_path / "all.parquet"
    for a in (shards, str(tmp_path / "a_results_shard*.parquet")):  # a list of files or a glob
        assert merge([a, b], out) == (2, 4)
        df = pd.read_parquet(out)
        df = df.astype(object).where(df.notna(), None)  # empty values as None, whether NaN or null
        assert df.values.tolist() == [["1", 10.0, None, 0.5], ["2", None, "boom", 1.5]]


def test_overlapping_files_of_one_tool_are_rejected(tmp_path):
    full, shard = tmp_path / "a_results.parquet", tmp_path / "a_results_shard1of2.parquet"
    for f in (full, shard):
        pd.DataFrame({"doi": ["1"], "a_score": [10.0]}).to_parquet(f, index=False)
    with pytest.raises(ValueError, match="DOI 1 appears more than once"):
        merge([[full, shard]], tmp_path / "all.csv")
