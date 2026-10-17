"""
Fetch all dataset metadata from DataCite and save as CSV.
Output: data/datasets_metadata.csv
"""

import requests
import csv
import logging
import time
import os
from concurrent.futures import ThreadPoolExecutor, Semaphore
from datetime import date
from pathlib import Path
from threading import Lock

# Thread-safe counter and timing
counter_lock = Lock()
datasets_count = 0
start_time = None

# Adaptive backoff state
backoff_state = {
    "delay": 0.1,  # Current delay between requests (seconds)
    "error_count": 0,  # Consecutive errors
    "max_workers": max(1, os.cpu_count() // 2 if os.cpu_count() else 4),  # Start with CPU count / 2
    "semaphore": None  # Will be initialized later
}

RATE_LIMIT_CODES = {429, 502, 503}  # Codes that indicate rate limiting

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
    "fields[dois]": "doi,url,titles,publicationYear"
}


def fetch_year(year, total_expected):
    """Fetch all DOIs for a given year with adaptive backoff."""
    global datasets_count
    logger.info(f"Fetching year {year}...")
    s = requests.Session()
    url, params = API, {**BASE, "published": year, "page[size]": 1000, "page[cursor]": 1}
    rows = []
    pages = 0
    try:
        while url:
            # Acquire semaphore to limit concurrency
            backoff_state["semaphore"].acquire()
            try:
                retries = 3
                while retries > 0:
                    try:
                        r = s.get(url, params=params, timeout=60)
                        r.raise_for_status()
                        # Success: reset error count
                        backoff_state["error_count"] = 0
                        break
                    except requests.exceptions.HTTPError as e:
                        status = e.response.status_code
                        retries -= 1

                        # Check if rate limiting
                        if status in RATE_LIMIT_CODES:
                            backoff_state["error_count"] += 1
                            # Increase delay and reduce workers on repeated errors
                            if backoff_state["error_count"] > 2:
                                backoff_state["delay"] *= 1.5
                                backoff_state["max_workers"] = max(1, backoff_state["max_workers"] - 1)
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
            for d in r["data"]:
                a = d["attributes"]
                rows.append({
                    "doi": a["doi"],
                    "url": a["url"],
                    "title": (a["titles"] or [{}])[0].get("title"),
                    "year": a["publicationYear"]
                })

            # Update counter and show progress with ETA
            with counter_lock:
                datasets_count += len(r["data"])
                elapsed = time.time() - start_time
                speed = datasets_count / elapsed if elapsed > 0 else 0
                remaining = total_expected - datasets_count
                eta_secs = remaining / speed if speed > 0 else 0
                eta_str = format_time(eta_secs)

                progress = f"{datasets_count}/{total_expected}"
                logger.info(f"Year {year} page {pages}: {progress} | {speed:.1f} ds/s | ETA: {eta_str}")

            url, params = r["links"].get("next"), None
        logger.info(f"✓ Year {year}: {len(rows)} DOIs ({pages} pages)")
    except Exception as e:
        logger.error(f"✗ Year {year}: {e}")
    return rows


logger.info("Starting fetch...")
start_time = time.time()

# Get total expected datasets
logger.info("Getting total dataset count...")
total_expected = requests.get(API, params={**BASE, "page[size]": 0}, timeout=60).json()["meta"]["total"]
logger.info(f"Expected total: {total_expected} datasets")

# Initialize adaptive backoff
backoff_state["semaphore"] = Semaphore(backoff_state["max_workers"])
logger.info(f"Starting with {backoff_state['max_workers']} concurrent workers (adaptive)")

years = range(2010, date.today().year + 2)

with ThreadPoolExecutor(backoff_state["max_workers"]) as pool:
    results = list(pool.map(lambda y: fetch_year(y, total_expected), years))
    rows = [row for chunk in results for row in chunk]

# Log final backoff state
logger.info(f"Final state: delay={backoff_state['delay']:.2f}s, workers={backoff_state['max_workers']}, errors={backoff_state['error_count']}")

elapsed_total = time.time() - start_time
logger.info(f"✓ Fetched {len(rows)} total DOIs in {format_time(elapsed_total)}")
if len(rows) != total_expected:
    logger.warning(f"Got {len(rows)} of {total_expected} DOIs (ones without a publication year are missed)")
else:
    logger.info(f"✓ All {total_expected} DOIs retrieved")

# Write to CSV
logger.info("Writing to CSV...")
Path("data").mkdir(exist_ok=True)
with open("data/datasets_metadata.csv", "w", newline="", encoding="utf-8") as f:
    if rows:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)

logger.info(f"✓ Done: wrote {len(rows)} rows to data/datasets_metadata.csv")
