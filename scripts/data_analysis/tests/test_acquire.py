import pandas as pd
import pytest

from acquire import read_dois

DOIS = ["10.1/a", "10.1/b", "", "10.1/a", None, "10.1/c", "10.1/d"]


@pytest.fixture(params=[".csv", ".parquet"])
def input_file(request, tmp_path):
    path = tmp_path / f"in{request.param}"
    df = pd.DataFrame({"identifier": DOIS, "other": range(len(DOIS))})
    df.to_csv(path, index=False) if request.param == ".csv" else df.to_parquet(path, index=False)
    return path


def test_custom_column_drops_empty_and_duplicates(input_file):
    assert read_dois(input_file, "identifier") == ["10.1/a", "10.1/b", "10.1/c", "10.1/d"]


def test_limit(input_file):
    assert read_dois(input_file, "identifier", limit=2) == ["10.1/a", "10.1/b"]


def test_exclude(input_file):
    assert read_dois(input_file, "identifier", exclude={"10.1/b", "10.1/c"}) == ["10.1/a", "10.1/d"]


def test_bad_extension(tmp_path):
    with pytest.raises(ValueError, match=".csv"):
        read_dois(tmp_path / "in.json")
