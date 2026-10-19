"""
Fetch all dataset metadata from DataCite and save as CSV.
Output: data/datasets_metadata.csv

Resumable at page level: each page is appended to data/datasets_metadata_<YEAR>.part.csv
and the cursor saved to data/datasets_metadata_<YEAR>.state.json, so Ctrl+C or a crash
loses at most the page in flight. A finished year becomes data/datasets_metadata_<YEAR>.csv;
once every year is done they are merged and deleted.
"""

import requests
import csv
import json
import logging
import time
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from threading import Event, Lock, Semaphore, Thread
from urllib.parse import urlparse, parse_qs

# Thread-safe counter and timing
counter_lock = Lock()
datasets_count = 0
start_time = None
stop = Event()  # Set on Ctrl+C: workers stop after their current page

# Adaptive backoff state
backoff_state = {
    "delay": 0.1,  # Current delay between requests (seconds)
    "error_count": 0,  # Consecutive errors
    "max_workers": max(1, os.cpu_count() // 2 if os.cpu_count() else 4),  # Start with CPU count / 2
    "semaphore": None  # Will be initialized later
}
backoff_lock = Lock()  # Guards read-modify-write on backoff_state

RATE_LIMIT_CODES = {429, 502, 503}  # Codes that indicate rate limiting

DATA_DIR = Path("data")
OUTPUT = DATA_DIR / "datasets_metadata.csv"
FIELDNAMES = ["doi", "url", "title", "year", "publisher", "client_id"]
PAGE_SIZE = 1000

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


def format_time(seconds):
    """Format seconds to human-readable format."""
    if seconds < 0:
        return "N/A"
    hours = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    if hours > 0:
        return f"{hours}h {mins}m {secs}s"
    elif mins > 0:
        return f"{mins}m {secs}s"
    else:
        return f"{secs}s"

API = "https://api.datacite.org/dois"
BASE = {
    "resource-type-id": "dataset",
    "disable-facets": "true",
    # "publisher" -> attributes.publisher (string), "client" -> relationships.client.data.id
    "fields[dois]": "doi,url,titles,publicationYear,publisher,client"
}


def year_file(year):
    """Checkpoint file for one year. Only exists once that year fully completed."""
    return DATA_DIR / f"datasets_metadata_{year}.csv"


def checkpoint_done(year):
    """A checkpoint counts only if it exists with the current header; old-schema files get refetched."""
    try:
        with open(year_file(year), newline="", encoding="utf-8") as f:
            return next(csv.reader(f), None) == FIELDNAMES
    except FileNotFoundError:
        return False


def part_file(year):
    """Rows fetched so far for an unfinished year."""
    return DATA_DIR / f"datasets_metadata_{year}.part.csv"


def state_file(year):
    """Resume point for an unfinished year: next cursor, rows done, valid byte length of the part file."""
    return DATA_DIR / f"datasets_metadata_{year}.state.json"


def load_state(year):
    try:
        return json.loads(state_file(year).read_text())
    except FileNotFoundError:
        return None


def next_cursor(links):
    """Pull the cursor token out of the API's `next` link (None = last page).

    We rebuild the request from BASE + cursor ourselves instead of following the link
    verbatim, so page[size] stays fixed and we never drift onto page[number] paging
    (which DataCite rejects with HTTP 422 past 10,000 records).
    """
    nxt = (links or {}).get("next")
    if not nxt:
        return None
    cursor = parse_qs(urlparse(nxt).query).get("page[cursor]")
    if not cursor:
        raise RuntimeError(f"`next` link has no page[cursor], refusing offset paging: {nxt}")
    return cursor[0]


def parse_row(d):
    """Map one DOI record to a CSV row; missing fields become None."""
    a = d.get("attributes") or {}
    publisher = a.get("publisher")
    if isinstance(publisher, dict):  # object form when the API is asked for publisher=true
        publisher = publisher.get("name")
    client = ((d.get("relationships") or {}).get("client") or {}).get("data") or {}
    return {
        "doi": a.get("doi"),
        "url": a.get("url"),
        "title": (a.get("titles") or [{}])[0].get("title"),
        "year": a.get("publicationYear"),
        "publisher": publisher,
        "client_id": client.get("id"),
    }


def fetch_year(year, total_expected):
    """Fetch all DOIs for a year, persisting after every page. Returns True if the year completed."""
    global datasets_count
    s = requests.Session()
    pages = 0
    state = load_state(year)
    if state and part_file(year).exists():
        cursor, rows_done = state["cursor"], state["rows"]
        # Drop anything appended after the last saved state (crash between append and state save)
        with open(part_file(year), "r+b") as f:
            f.truncate(state["offset"])
        logger.info(f"Resuming year {year} at row {rows_done}...")
    else:
        cursor, rows_done = "*", 0  # "*" starts a fresh cursor-paginated scan
        with open(part_file(year), "w", newline="", encoding="utf-8") as f:
            csv.DictWriter(f, fieldnames=FIELDNAMES).writeheader()
        logger.info(f"Fetching year {year}...")
    try:
        while cursor and not stop.is_set():
            params = {**BASE, "published": year, "page[size]": PAGE_SIZE, "page[cursor]": cursor}
            # Acquire semaphore to limit concurrency
            backoff_state["semaphore"].acquire()
            try:
                retries = 3
                while retries > 0:
                    try:
                        r = s.get(API, params=params, timeout=60)
                        r.raise_for_status()
                        # Success: reset error count
                        backoff_state["error_count"] = 0
                        break
                    except requests.exceptions.HTTPError as e:
                        status = e.response.status_code
                        retries -= 1

                        # Check if rate limiting
                        if status in RATE_LIMIT_CODES:
                            with backoff_lock:
                                backoff_state["error_count"] += 1
                                # Increase delay and reduce workers on repeated errors
                                if backoff_state["error_count"] > 2:
                                    backoff_state["delay"] *= 1.5
                                    if backoff_state["max_workers"] > 1:
                                        backoff_state["max_workers"] -= 1
                                        # Retire one semaphore permit for good: a daemon thread takes the
                                        # next one released and never gives it back. The pool keeps its
                                        # threads, but only max_workers of them can be in a request.
                                        Thread(target=backoff_state["semaphore"].acquire, daemon=True).start()
                                    logger.warning(f"Rate limited (error {backoff_state['error_count']}): delay={backoff_state['delay']:.2f}s, workers={backoff_state['max_workers']}")

                        if retries == 0:
                            raise

                        wait = 2 ** (3 - retries) + backoff_state["delay"]
                        logger.warning(f"Year {year}: HTTP {status}, retrying in {wait:.1f}s...")
                        time.sleep(wait)
                    except requests.exceptions.RequestException as e:
                        retries -= 1
                        if retries == 0:
                            raise
                        wait = 2 ** (3 - retries) + backoff_state["delay"]
                        logger.warning(f"Year {year}: {e}, retrying in {wait:.1f}s...")
                        time.sleep(wait)
            finally:
                # Release semaphore and add inter-request delay
                backoff_state["semaphore"].release()
                time.sleep(backoff_state["delay"])

            r = r.json()
            pages += 1
            data = r.get("data") or []
            cursor = next_cursor(r.get("links"))

            # Append the page and fsync it, then save the state pointing past it. State is
            # written via .tmp + rename, so it always describes rows that are on disk.
            with open(part_file(year), "a", newline="", encoding="utf-8") as f:
                csv.DictWriter(f, fieldnames=FIELDNAMES).writerows(parse_row(d) for d in data)
                f.flush()
                os.fsync(f.fileno())
            rows_done += len(data)
            tmp_state = state_file(year).with_suffix(".json.tmp")
            tmp_state.write_text(json.dumps(
                {"cursor": cursor, "rows": rows_done, "offset": part_file(year).stat().st_size}
            ))
            os.replace(tmp_state, state_file(year))

            # Update counter and show progress with ETA
            with counter_lock:
                datasets_count += len(data)
                elapsed = time.time() - start_time
                speed = datasets_count / elapsed if elapsed > 0 else 0
                remaining = total_expected - datasets_count
                eta_secs = remaining / speed if speed > 0 else 0
                eta_str = format_time(eta_secs)

                progress = f"{datasets_count}/{total_expected}"
                logger.info(f"Year {year} page {pages}: {progress} | {speed:.1f} ds/s | ETA: {eta_str}")

        if cursor:  # stopped by Ctrl+C; part + state stay for the next run
            logger.info(f"Year {year}: paused at row {rows_done}")
            return False

        # Year complete: promote the part file to the year checkpoint, then drop the state
        os.replace(part_file(year), year_file(year))
        state_file(year).unlink(missing_ok=True)
        logger.info(f"✓ Year {year}: {rows_done} DOIs -> {year_file(year)}")
        return True
    except Exception as e:
        # Part + state are kept: the next run resumes this year from the last saved page
        logger.error(f"✗ Year {year}: {e}")
        return False


logger.info("Starting fetch...")
start_time = time.time()
DATA_DIR.mkdir(exist_ok=True)

years = range(2010, date.today().year + 2)

# Resume: skip every year that already has a completed checkpoint file
pending = [y for y in years if not checkpoint_done(y)]
skipped = len(years) - len(pending)
if skipped:
    logger.info(f"Resuming: {skipped} year(s) already checkpointed, {len(pending)} to fetch")

ok = True
if pending:
    # Total for the pending years only (DataCite accepts a comma-separated year list),
    # so progress and ETA reflect the work actually left
    logger.info("Getting total dataset count...")
    total_expected = requests.get(
        API, params={**BASE, "published": ",".join(map(str, pending)), "page[size]": 0}, timeout=60
    ).json()["meta"]["total"]
    # Rows already saved from paused years don't count toward the remaining work
    total_expected -= sum((load_state(y) or {}).get("rows", 0) for y in pending)
    logger.info(f"Expected total: {total_expected} datasets")

    # Initialize adaptive backoff
    backoff_state["semaphore"] = Semaphore(backoff_state["max_workers"])
    logger.info(f"Starting with {backoff_state['max_workers']} concurrent workers (adaptive)")

    # Poll instead of blocking in pool.map: on Windows a blocking wait swallows Ctrl+C
    pool = ThreadPoolExecutor(backoff_state["max_workers"])
    futures = [pool.submit(fetch_year, y, total_expected) for y in pending]
    try:
        while not all(f.done() for f in futures):
            time.sleep(0.5)
    except KeyboardInterrupt:
        stop.set()
        logger.warning("Interrupted: saving in-flight pages (up to ~1 min)...")
        pool.shutdown(wait=True, cancel_futures=True)
        logger.warning("Progress saved. Re-run to resume.")
        raise SystemExit(130)
    pool.shutdown()
    ok = all(f.result() for f in futures)

    # Log final backoff state
    logger.info(f"Final state: delay={backoff_state['delay']:.2f}s, workers={backoff_state['max_workers']}, errors={backoff_state['error_count']}")
    logger.info(f"Fetched {datasets_count} DOIs in {format_time(time.time() - start_time)}")

if not ok:
    # Keep the checkpoints so the next run only refetches the failed years
    failed = [y for y in years if not checkpoint_done(y)]
    logger.error(f"Years {failed} failed; progress kept. Re-run to resume.")
    raise SystemExit(1)

# Merge: stream every year checkpoint into a temp master file, atomically swap it in,
# and only then remove the checkpoints. A crash or error (e.g. the CSV is open in Excel)
# at any point before the swap leaves the old master and every checkpoint untouched.
logger.info("Merging year files...")
total_rows = 0
tmp_output = OUTPUT.with_suffix(".csv.tmp")
with open(tmp_output, "w", newline="", encoding="utf-8") as out:
    w = csv.DictWriter(out, fieldnames=FIELDNAMES)
    w.writeheader()
    for y in years:
        with open(year_file(y), newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                w.writerow(row)
                total_rows += 1
os.replace(tmp_output, OUTPUT)
for y in years:
    year_file(y).unlink()
    state_file(y).unlink(missing_ok=True)  # left behind if a crash hit between promote and unlink

logger.info(f"✓ Done: wrote {total_rows} rows to {OUTPUT}")
