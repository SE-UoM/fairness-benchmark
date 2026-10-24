import argparse

import pandas as pd
import pytest

from acquire import read_dois
from run_analysis import shard_arg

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


def test_shards_split_the_input_without_overlap(input_file):
    shards = [read_dois(input_file, "identifier", shard=(k, 3)) for k in (1, 2, 3)]
    assert sorted(d for s in shards for d in s) == ["10.1/a", "10.1/b", "10.1/c", "10.1/d"]
    assert read_dois(input_file, "identifier", shard=(1, 1)) == ["10.1/a", "10.1/b", "10.1/c", "10.1/d"]


def test_limit_applies_within_the_shard(input_file):
    for k in (1, 2):
        shard = read_dois(input_file, "identifier", shard=(k, 2))
        assert read_dois(input_file, "identifier", limit=1, shard=(k, 2)) == shard[:1]


def test_bad_extension(tmp_path):
    with pytest.raises(ValueError, match=".csv"):
        read_dois(tmp_path / "in.json")


def test_shard_option_is_k_of_n_from_1():
    assert shard_arg("2/4") == (2, 4)
    for bad in ("0/4", "5/4", "2", "a/b"):
        with pytest.raises(argparse.ArgumentTypeError):
            shard_arg(bad)
