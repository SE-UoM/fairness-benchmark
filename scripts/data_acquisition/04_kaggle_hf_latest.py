"""
Keep one row per Kaggle and Hugging Face dataset: its latest version.
Input: data/interim/datasets_latest.parquet (never modified). Output: data/processed/datasets_kaggle_hf_latest.parquet
Input and output may be .csv or .parquet (picked by extension):
    python scripts/data_acquisition/04_kaggle_hf_latest.py [INPUT] [OUTPUT] --contact you@example.org

Kaggle mints a DOI per dataset version and registers no version relations, so 03 keeps them all
(one daily-updated dataset has 12,440). Kaggle's own link (kaggle.com/dsv/<id>, /ds/<id>) redirects
to /datasets/<owner>/<slug>[/versions/<n>], which names the dataset and version exactly. Each link is
requested once with GET without following the redirect (HEAD answers 404), at most --rate per second,
and cached in data/cache/kaggle_redirects.csv, so an interrupted run resumes. Per dataset the dataset DOI
(/ds/, always the current version) is kept, else the highest version.
Hugging Face URLs already name the repository (huggingface.co/datasets/<owner>/<name>), so its
duplicates are collapsed offline, keeping the latest `registered`.
Rows that can't be resolved (deleted datasets, unexpected redirects) go to data/reports/kaggle_unresolved.csv.
"""

import argparse
import csv
import logging
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import duckdb
import pandas as pd
import requests

# Anchored to this script so it runs from any cwd; paths given as arguments stay relative to the cwd
DATA_DIR = Path(__file__).resolve().parent / "data"
INPUT = (DATA_DIR / "interim" / "datasets_latest.parquet").as_posix()
OUTPUT = (DATA_DIR / "processed" / "datasets_kaggle_hf_latest.parquet").as_posix()
CACHE = DATA_DIR / "cache" / "kaggle_redirects.csv"
UNRESOLVED = DATA_DIR / "reports" / "kaggle_unresolved.csv"
PLATFORMS = {"kaggle.kaggle": "kaggle", "kqag.vgbkgw": "huggingface"}

DATASET_PATH = re.compile(r"^/datasets/([^/]+)/([^/]+?)(?:/versions/(\d+))?/?$")
HF_URL = re.compile(r"^https?://huggingface\.co/datasets/([^/?#]+)/([^/?#]+)")
CACHE_FIELDS = ["doi", "url", "status", "location", "owner", "slug", "version", "resolved_at", "outcome"]
TIMEOUT = 30  # seconds per request
FIRST_BACKOFF, MAX_BACKOFF = 30, 600  # pause after 429/503 without Retry-After, doubling
ATTEMPTS = 3  # per DOI and run, when Kaggle answers 429/503
MAX_CONSECUTIVE_FAILURES = 50  # stop instead of hammering a site that blocks us
HEARTBEAT = 30  # seconds between progress lines

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


def parse_location(location):
    """Redirect target -> (owner, slug, version or None), or None if it isn't a dataset page."""
    if not location:
        return None
    m = DATASET_PATH.match(urlparse(location).path)
    if not m:
        return None
    return m[1], m[2], int(m[3]) if m[3] else None


def make_resolver(user_agent):
    def resolve(url):
        """(status, Location, Retry-After) of one GET, without following redirects or reading the body."""
        r = requests.get(url, headers={"User-Agent": user_agent}, allow_redirects=False,
                         stream=True, timeout=TIMEOUT)
        try:
            return r.status_code, r.headers.get("Location"), r.headers.get("Retry-After")
        finally:
            r.close()
    return resolve


def classify(status, location):
    """'resolved', 'final' (never retried: deleted or not a dataset) or 'retryable'."""
    if 300 <= status < 400:
        return "resolved" if parse_location(location) else "final"
    if status in (404, 410) or (200 <= status < 300):
        return "final"
    return "retryable"  # 429, 5xx, and 401/403, which mean Kaggle is turning us away


class Throttle:
    """Shared by all workers: at most `rate` requests/s, and one common pause after 429/503."""

    def __init__(self, rate):
        self.interval = 1 / rate
        self.next = 0.0
        self.delay = FIRST_BACKOFF
        self.lock = threading.Lock()

    def wait(self):
        with self.lock:
            now = time.monotonic()
            slot = max(now, self.next)
            self.next = slot + self.interval
        time.sleep(slot - now)

    def back_off(self, retry_after):
        with self.lock:
            try:
                seconds = float(retry_after)
            except (TypeError, ValueError):  # missing, or an HTTP date: use our own doubling wait
                seconds, self.delay = self.delay, min(self.delay * 2, MAX_BACKOFF)
            self.next = max(self.next, time.monotonic() + seconds)
        logger.warning(f"Kaggle asked us to slow down: pausing all requests for {seconds:.0f} s")

    def reset(self):
        with self.lock:
            self.delay = FIRST_BACKOFF


def lookup(doi, url, resolve, throttle):
    """One cache row for `doi`; outcome 'retryable' rows are not written to the cache."""
    status, location = None, None
    for _ in range(ATTEMPTS):
        throttle.wait()
        try:
            status, location, retry_after = resolve(url)
        except requests.RequestException as e:
            status, location = None, f"{type(e).__name__}: {e}"
            break
        if status not in (429, 503):
            throttle.reset()
            break
        throttle.back_off(retry_after)
    outcome = "retryable" if status is None else classify(status, location)
    owner, slug, version = parse_location(location) if outcome == "resolved" else (None, None, None)
    return {"doi": doi, "url": url, "status": status, "location": location, "owner": owner, "slug": slug,
            "version": version, "resolved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "outcome": outcome}


def read_cache(path):
    """doi -> cached row, for 'resolved' and 'final' rows. `outcome` is the last field, so a line
    cut off by a crash never carries a valid one and is skipped (its DOI is looked up again)."""
    if not Path(path).exists():
        return {}
    with open(path, newline="", encoding="utf-8") as f:
        return {r["doi"]: r for r in csv.DictReader(f) if r.get("outcome") in ("resolved", "final")}


def resolve_all(pending, resolve, cache_path, rate, workers):
    """Look up `pending` [(doi, url)], appending each finished row to the cache as it arrives."""
    throttle = Throttle(rate)
    new_file = not Path(cache_path).exists()
    done = failures = consecutive = 0
    start = last_log = time.monotonic()
    with open(cache_path, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, CACHE_FIELDS)
        if new_file:
            writer.writeheader()
        pool = ThreadPoolExecutor(max_workers=workers)
        try:
            futures = [pool.submit(lookup, doi, url, resolve, throttle) for doi, url in pending]
            for fut in as_completed(futures):
                row = fut.result()
                done += 1
                if row["outcome"] == "retryable":
                    failures += 1
                    consecutive += 1
                    if consecutive >= MAX_CONSECUTIVE_FAILURES:
                        raise RuntimeError(f"{consecutive} lookups failed in a row (last: {row['status']} "
                                           f"{row['location']}); stopping. Cached results are kept, re-run later")
                    continue  # not cached: retried next run
                consecutive = 0
                writer.writerow(row)
                f.flush()
                if time.monotonic() - last_log >= HEARTBEAT:
                    last_log = time.monotonic()
                    per_s = done / (last_log - start)
                    eta = (len(pending) - done) / per_s if per_s else 0
                    logger.info(f"{done:,}/{len(pending):,} looked up, {failures:,} to retry, "
                                f"{per_s:.2f}/s, ETA {eta / 3600:.1f} h")
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
    return done, failures


def select_kaggle(rows, cache):
    """(kept rows, unresolved rows, DOIs still to resolve) for Kaggle."""
    # Prefixed so they can't clash with input columns (the input has its own `version`)
    lookups = pd.DataFrame(list(cache.values()), columns=CACHE_FIELDS).drop(columns=["url", "resolved_at"])
    lookups = lookups.rename(columns=lambda c: c if c == "doi" else f"_r_{c}")
    merged = rows.merge(lookups, on="doi", how="left")
    to_resolve = int((merged["_r_outcome"].isna() & merged["url"].notna()).sum())
    bad = merged[(merged["_r_outcome"] == "final") | merged["url"].isna()].copy()
    bad["reason"] = [
        "no url" if pd.isna(u) else f"HTTP {s}" if not (300 <= int(s) < 400) else f"redirect to {loc}"
        for u, s, loc in zip(bad["url"], bad["_r_status"], bad["_r_location"])]
    ok = merged[merged["_r_outcome"] == "resolved"].copy()
    ok["dataset_key"] = (ok["_r_owner"] + "/" + ok["_r_slug"]).str.lower()
    ok["kept_version"] = pd.to_numeric(ok["_r_version"], errors="coerce").astype("Int64")  # '' -> <NA>
    ok["is_dataset_doi"] = ok["kept_version"].isna()  # /ds/ DOI: redirect without /versions/
    kept = _keep_one(ok, ["is_dataset_doi", "kept_version", "registered"], [False, False, False])
    return kept, bad[list(rows.columns) + ["reason"]], to_resolve


def select_hf(rows):
    """(kept rows, unresolved rows) for Hugging Face, from the URL alone."""
    key = rows["url"].fillna("").str.extract(HF_URL)
    rows = rows.assign(dataset_key=(key[0] + "/" + key[1]).str.lower(), kept_version=pd.NA)
    bad = rows[rows["dataset_key"].isna()].assign(reason="url not huggingface.co/datasets/<owner>/<name>")
    kept = _keep_one(rows[rows["dataset_key"].notna()], ["registered"], [False])
    return kept, bad.drop(columns=["dataset_key", "kept_version"])


def _keep_one(rows, by, ascending):
    """First row per dataset_key after sorting by `by` (missing values last), then doi; adds n_versions_seen."""
    ordered = rows.sort_values(by + ["doi"], ascending=ascending + [True], na_position="last", kind="stable")
    sizes = rows.groupby("dataset_key").size().rename("n_versions_seen")
    return ordered.drop_duplicates("dataset_key").join(sizes, on="dataset_key")


def load_rows(input_path):
    reader = (f"read_parquet('{input_path}')" if input_path.endswith(".parquet")
              else f"read_csv('{input_path}', header=true, all_varchar=true)")
    clients = ", ".join(f"'{c}'" for c in PLATFORMS)
    con = duckdb.connect()
    try:
        rows = con.execute(f"SELECT * FROM {reader} WHERE client_id IN ({clients})").df()
    finally:
        con.close()
    return rows.assign(platform=rows["client_id"].map(PLATFORMS))


def write(df, path):
    if str(path).endswith(".parquet"):
        df.to_parquet(path, index=False)
    else:
        df.to_csv(path, index=False)


def run(input_path=INPUT, output_path=OUTPUT, contact=None, rate=3.0, workers=3, limit=None,
        cache_path=CACHE, unresolved_path=UNRESOLVED, resolve=None):
    for p in (output_path, cache_path, unresolved_path):
        Path(p).parent.mkdir(parents=True, exist_ok=True)
    rows = load_rows(input_path)
    columns = [c for c in rows.columns if c != "platform"]
    kaggle, hf = rows[rows["platform"] == "kaggle"], rows[rows["platform"] == "huggingface"]
    logger.info(f"{len(kaggle):,} Kaggle and {len(hf):,} Hugging Face rows in {input_path}")

    cache = read_cache(cache_path)
    pending = [(d, u) for d, u in zip(kaggle["doi"], kaggle["url"]) if d not in cache and pd.notna(u)]
    if limit is not None:
        pending = pending[:limit]
    if pending:
        if resolve is None:
            if not contact:
                raise SystemExit(f"{len(pending):,} Kaggle DOIs to look up: pass --contact <email> "
                                 "(sent to Kaggle in the User-Agent of every request)")
            resolve = make_resolver(f"raise-research FAIR study (contact: {contact})")
        logger.info(f"Looking up {len(pending):,} Kaggle DOIs at up to {rate}/s "
                    f"(~{len(pending) / rate / 3600:.1f} h); {len(cache):,} already cached")
        resolve_all(pending, resolve, cache_path, rate, workers)
        cache = read_cache(cache_path)

    k_kept, k_bad, to_resolve = select_kaggle(kaggle, cache)
    h_kept, h_bad = select_hf(hf)
    out_cols = columns + ["platform", "dataset_key", "kept_version", "n_versions_seen"]
    kept = pd.concat([k_kept[out_cols], h_kept[out_cols]], ignore_index=True)
    if kept.duplicated(["platform", "dataset_key"]).any():
        raise AssertionError("duplicate (platform, dataset_key) in output")
    write(kept, output_path)
    write(pd.concat([k_bad, h_bad], ignore_index=True)[columns + ["platform", "reason"]], unresolved_path)

    n_in, n_bad = len(rows), len(k_bad) + len(h_bad)
    collapsed = int(kept["n_versions_seen"].sum()) - len(kept)
    logger.info(f"Input rows: {n_in:,} = kept {len(kept):,} (Kaggle {len(k_kept):,}, Hugging Face "
                f"{len(h_kept):,}) + collapsed {collapsed:,} + unresolved {n_bad:,} + to resolve {to_resolve:,}"
                f" -> {output_path}")
    top = kept.nlargest(10, "n_versions_seen")
    for t, n, p in zip(top["title"], top["n_versions_seen"], top["platform"]):
        logger.info(f"  {n:>6,} versions -> 1: {p}: {t}")
    if n_in != len(kept) + collapsed + n_bad + to_resolve:
        raise AssertionError("row accounting does not add up")
    return kept


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("input", nargs="?", default=INPUT)
    p.add_argument("output", nargs="?", default=OUTPUT)
    p.add_argument("--contact", help="email sent to Kaggle in the User-Agent (required while DOIs remain)")
    p.add_argument("--rate", type=float, default=3.0, help="Kaggle requests per second, all workers together")
    p.add_argument("--workers", type=int, default=3, help="Kaggle requests at the same time")
    p.add_argument("--limit", type=int, help="look up at most N uncached Kaggle DOIs this run (pilot)")
    args = p.parse_args(argv)
    try:
        run(args.input, args.output, args.contact, args.rate, args.workers, args.limit)
    except RuntimeError as e:
        logger.error(str(e))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
