"""merge_results.py: full outer join on doi across result files, CSV and Parquet."""

import pandas as pd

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
