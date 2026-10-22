"""Tests for scripts/data_acquisition/04_kaggle_hf_latest.py with a fake resolver (no network).
Run: pytest scripts/data_acquisition/tests"""

import importlib.util
from pathlib import Path

import pandas as pd
import pytest

# The script name starts with a digit, so it can't be imported normally
_spec = importlib.util.spec_from_file_location(
    "kaggle_hf_latest", Path(__file__).resolve().parents[1] / "04_kaggle_hf_latest.py"
)
khl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(khl)

K, HF = "kaggle.kaggle", "kqag.vgbkgw"
ROWS = [
    # Kaggle dataset A: versions 3 and 6 -> 6 wins although registered earlier than v3's DOI
    dict(doi="10.34740/kaggle/dsv/1", url="https://www.kaggle.com/dsv/1", client_id=K, registered="2025-02-01"),
    dict(doi="10.34740/kaggle/dsv/2", url="https://www.kaggle.com/dsv/2", client_id=K, registered="2025-01-01"),
    # Kaggle dataset B: a dataset DOI beats version 9
    dict(doi="10.34740/kaggle/dsv/3", url="https://www.kaggle.com/dsv/3", client_id=K, registered="2025-03-01"),
    dict(doi="10.34740/kaggle/ds/4", url="https://www.kaggle.com/ds/4", client_id=K, registered="2024-01-01"),
    # Kaggle dataset C: two DOIs both say version 2 -> latest registered
    dict(doi="10.34740/kaggle/dsv/5", url="https://www.kaggle.com/dsv/5", client_id=K, registered="2025-01-01"),
    dict(doi="10.34740/kaggle/dsv/6", url="https://www.kaggle.com/dsv/6", client_id=K, registered="2025-06-01"),
    # Kaggle: deleted, and redirected to a login page
    dict(doi="10.34740/kaggle/dsv/7", url="https://www.kaggle.com/dsv/7", client_id=K, registered="2025-01-01"),
    dict(doi="10.34740/kaggle/dsv/8", url="https://www.kaggle.com/dsv/8", client_id=K, registered="2025-01-01"),
    # Hugging Face: same repo twice (case differs) -> latest registered; one URL of another shape
    dict(doi="10.57967/hf/1", url="https://huggingface.co/datasets/Org/Data", client_id=HF, registered="2024-01-01"),
    dict(doi="10.57967/hf/2", url="https://huggingface.co/datasets/org/data", client_id=HF, registered="2024-05-01"),
    dict(doi="10.57967/hf/3", url="https://example.org/x", client_id=HF, registered="2024-01-01"),
    # Not Kaggle/HF client: excluded although the publisher mentions Kaggle
    dict(doi="10.5281/zenodo.1", url="https://zenodo.org/1", client_id="cern.zenodo", registered="2024-01-01",
         publisher="Kaggle"),
]
ANSWERS = {
    "https://www.kaggle.com/dsv/1": (302, "/datasets/alice/a/versions/6", None),
    "https://www.kaggle.com/dsv/2": (302, "https://www.kaggle.com/datasets/alice/a/versions/3", None),
    "https://www.kaggle.com/dsv/3": (302, "/datasets/bob/b/versions/9", None),
    "https://www.kaggle.com/ds/4": (302, "https://www.kaggle.com/datasets/Bob/B", None),
    "https://www.kaggle.com/dsv/5": (302, "/datasets/carol/c/versions/2", None),
    "https://www.kaggle.com/dsv/6": (302, "/datasets/carol/c/versions/2?tab=x", None),
    "https://www.kaggle.com/dsv/7": (404, None, None),
    "https://www.kaggle.com/dsv/8": (302, "/account/login?returnUrl=x", None),
}


class FakeResolver:
    def __init__(self, answers=ANSWERS):
        self.answers = dict(answers)
        self.calls = []

    def __call__(self, url):
        self.calls.append(url)
        answer = self.answers[url]
        return answer.pop(0) if isinstance(answer, list) else answer


@pytest.fixture
def paths(tmp_path, monkeypatch):
    monkeypatch.setattr(khl, "FIRST_BACKOFF", 0.01)
    df = pd.DataFrame(ROWS)
    df["title"] = "title of " + df["doi"]
    df["version"] = None  # datasets_latest has its own `version`: must not clash with the cache's
    df.to_parquet(tmp_path / "in.parquet", index=False)
    return dict(input_path=str(tmp_path / "in.parquet"), output_path=str(tmp_path / "out.parquet"),
                cache_path=tmp_path / "cache.csv", unresolved_path=tmp_path / "bad.csv", rate=1000)


def run(paths, resolver, **kw):
    return khl.run(**paths, resolve=resolver, **kw)


@pytest.mark.parametrize("location,expected", [
    ("/datasets/alice/a/versions/6", ("alice", "a", 6)),
    ("https://www.kaggle.com/datasets/alice/a", ("alice", "a", None)),
    ("/datasets/alice/a/versions/2?tab=x", ("alice", "a", 2)),
    ("/datasets/alice/a/", ("alice", "a", None)),
    ("/account/login?returnUrl=x", None),
    ("/datasets/alice", None),
    (None, None),
])
def test_parse_location(location, expected):
    assert khl.parse_location(location) == expected


def test_selection_rules_and_unresolved(paths):
    kept = run(paths, FakeResolver()).set_index("dataset_key")
    assert kept.loc["alice/a", "doi"] == "10.34740/kaggle/dsv/1"  # version 6
    assert kept.loc["alice/a", "kept_version"] == 6 and kept.loc["alice/a", "n_versions_seen"] == 2
    assert kept.loc["bob/b", "doi"] == "10.34740/kaggle/ds/4"  # dataset DOI beats version 9
    assert pd.isna(kept.loc["bob/b", "kept_version"])
    assert kept.loc["carol/c", "doi"] == "10.34740/kaggle/dsv/6"  # tie on version -> latest registered
    assert kept.loc["org/data", "doi"] == "10.57967/hf/2" and kept.loc["org/data", "n_versions_seen"] == 2
    assert sorted(kept["platform"]) == ["huggingface", "kaggle", "kaggle", "kaggle"]
    assert "10.5281/zenodo.1" not in set(kept["doi"])
    bad = pd.read_csv(paths["unresolved_path"]).set_index("doi")
    assert bad.loc["10.34740/kaggle/dsv/7", "reason"] == "HTTP 404"
    assert bad.loc["10.34740/kaggle/dsv/8", "reason"].startswith("redirect to /account/login")
    assert bad.loc["10.57967/hf/3", "platform"] == "huggingface"
    out = pd.read_parquet(paths["output_path"])
    assert {"platform", "dataset_key", "kept_version", "n_versions_seen"} <= set(out.columns)


def test_resume_skips_cached_and_retries_failures(paths):
    answers = dict(ANSWERS)
    answers["https://www.kaggle.com/dsv/5"] = (500, None, None)  # retryable: not cached
    run(paths, FakeResolver(answers))
    second = FakeResolver()
    run(paths, second)
    assert second.calls == ["https://www.kaggle.com/dsv/5"]


def test_truncated_cache_line_is_ignored(paths):
    run(paths, FakeResolver())
    text = paths["cache_path"].read_text(encoding="utf-8").rstrip("\n")
    paths["cache_path"].write_text(text[:-4], encoding="utf-8")  # cut into the last line's outcome
    again = FakeResolver()
    run(paths, again)
    assert len(again.calls) == 1


def test_429_pauses_then_retries(paths):
    answers = dict(ANSWERS)
    answers["https://www.kaggle.com/dsv/1"] = [(429, None, "0.2"), (302, "/datasets/alice/a/versions/6", None)]
    fake = FakeResolver(answers)
    kept = run(paths, fake, workers=1)
    assert fake.calls.count("https://www.kaggle.com/dsv/1") == 2
    assert "10.34740/kaggle/dsv/1" in set(kept["doi"])


def test_stops_after_consecutive_failures(paths, monkeypatch):
    monkeypatch.setattr(khl, "MAX_CONSECUTIVE_FAILURES", 3)
    fake = FakeResolver({u: (403, None, None) for u in ANSWERS})
    with pytest.raises(RuntimeError, match="in a row"):
        run(paths, fake, workers=1)


def test_missing_contact_stops_before_any_request(paths):
    with pytest.raises(SystemExit, match="--contact"):
        khl.run(**paths)  # real resolver, no contact
    assert not paths["cache_path"].exists()


def test_fully_cached_needs_no_contact(paths):
    run(paths, FakeResolver())
    khl.run(**paths)  # no contact, no resolver: nothing left to look up


def test_limit_resolves_only_n(paths):
    fake = FakeResolver()
    run(paths, fake, limit=2)
    assert len(fake.calls) == 2
