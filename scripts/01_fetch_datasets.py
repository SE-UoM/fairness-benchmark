"""
Fetch all dataset metadata from DataCite and save as CSV.
Output: data/datasets_metadata.csv
"""

import requests
import csv
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from threading import Lock

# Thread-safe counter
counter_lock = Lock()
datasets_count = 0

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

API = "https://api.datacite.org/dois"
BASE = {
    "resource-type-id": "dataset",
    "disable-facets": "true",
    "fields[dois]": "doi,url,titles,publicationYear"
}


def fetch_year(year, total_expected):
    """Fetch all DOIs for a given year with retry logic and progress display."""
    global datasets_count
    logger.info(f"Fetching year {year}...")
    s = requests.Session()
    url, params = API, {**BASE, "published": year, "page[size]": 1000, "page[cursor]": 1}
    rows = []
    pages = 0
    try:
        while url:
            retries = 3
            while retries > 0:
                try:
                    r = s.get(url, params=params, timeout=60)
                    r.raise_for_status()
                    break
                except requests.exceptions.RequestException as e:
                    retries -= 1
                    if retries == 0:
                        raise
                    wait = 2 ** (3 - retries)
                    logger.warning(f"Year {year}: {e}, retrying in {wait}s...")
                    time.sleep(wait)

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

            # Update counter and show progress
            with counter_lock:
                datasets_count += len(r["data"])
                progress = f"{datasets_count}/{total_expected}"
                logger.info(f"Year {year} page {pages}: {progress} datasets")

            url, params = r["links"].get("next"), None
        logger.info(f"✓ Year {year}: {len(rows)} DOIs ({pages} pages)")
    except Exception as e:
        logger.error(f"✗ Year {year}: {e}")
    return rows


logger.info("Starting fetch...")

# Get total expected datasets
logger.info("Getting total dataset count...")
total_expected = requests.get(API, params={**BASE, "page[size]": 0}, timeout=60).json()["meta"]["total"]
logger.info(f"Expected total: {total_expected} datasets")

years = range(2010, date.today().year + 2)

with ThreadPoolExecutor(8) as pool:
    results = list(pool.map(lambda y: fetch_year(y, total_expected), years))
    rows = [row for chunk in results for row in chunk]

logger.info(f"✓ Fetched {len(rows)} total DOIs")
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
