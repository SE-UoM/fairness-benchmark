"""
Fetch all dataset metadata from DataCite and save as CSV.
Output: data/datasets_metadata.csv

Cursor paging is sequential per query, so the work is split into many independent slices
by DOI creation date (`created:[a TO b}`), each with its own cursor, so many workers run at once.
The slice plan is built once by bisecting date ranges until each holds <= MAX_SLICE rows,
then saved to data/slices/plan.json so every resumed run uses the exact same slices.
The plan is a snapshot: DOIs created on or after the plan date are not fetched.

Resumable at page level: each page is appended to data/slices/<SLICE>.part.csv and the cursor
saved to data/slices/<SLICE>.state.json, so Ctrl+C or a crash loses at most the page in flight.
A finished slice becomes data/slices/<SLICE>.csv; once every slice is done they are merged and deleted.
Delete data/slices/ to start over with a fresh plan.

Version links (IsVersionOf / IsPreviousVersionOf / IsNewVersionOf) are kept per row so
02_dedupe_versions.py can group versions of one dataset; all other relation types are dropped.
"""

import requests
import csv
import json
import logging
import time
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from threading import Event, Lock
from urllib.parse import urlparse, parse_qs

from dotenv import load_dotenv

# Thread-safe counter and timing
counter_lock = Lock()
datasets_count = 0
start_time = None
stop = Event()  # Set on Ctrl+C: workers stop after their current page

# Network-bound, not CPU-bound; override with WORKERS=N. The pacer caps throughput, so workers
# only need to cover request latency (~3 req/s x ~2 s per page = ~7 in flight).
WORKERS = int(os.environ.get("WORKERS") or 16)

# DataCite allows 1000 requests / 5 min per IP for "identified" clients (email in User-Agent),
# https://support.datacite.org/docs/rate-limit. Every request, retries included, goes through
# pace(), which spaces them evenly at 95% of that, shared across all threads.
# ponytail: hardcoded to the identified tier; authenticated credentials would allow 3000.
# The email comes from CONTACT_EMAIL in the gitignored .env; without it we'd be over the anonymous limit.
load_dotenv()
if not os.environ.get("CONTACT_EMAIL"):
    raise SystemExit("Set CONTACT_EMAIL in .env (see .env.example)")
HEADERS = {"User-Agent": f"raise-research (mailto:{os.environ['CONTACT_EMAIL']})"}
INTERVAL = 300 / (1000 * 0.95)  # seconds between requests, ~0.32 s
pace_lock = Lock()
next_slot = 0.0


def pace():
    """Block until this thread's turn: hands out request slots INTERVAL apart."""
    global next_slot
    with pace_lock:
        now = time.monotonic()
        slot = max(next_slot, now)
        next_slot = slot + INTERVAL
    time.sleep(slot - now)

DATA_DIR = Path(__file__).resolve().parent / "data"  # anchored to this script so it runs from any cwd
SLICE_DIR = DATA_DIR / "slices"
PLAN = SLICE_DIR / "plan.json"
OUTPUT = DATA_DIR / "datasets_metadata.csv"
FIELDNAMES = ["doi", "url", "title", "year", "publisher", "client_id",
              "version", "registered", "is_version_of", "is_previous_version_of", "is_new_version_of"]
PAGE_SIZE = 1000
MAX_SLICE = 200_000  # ~15-20 min for one cursor stream; ranges are halved until under this (floor: 1 day)
YEARS = ",".join(map(str, range(2010, date.today().year + 2)))  # publication years to fetch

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
    "published": YEARS,
    # "publisher" -> attributes.publisher (string), "client" -> relationships.client.data.id
    "fields[dois]": "doi,url,titles,publicationYear,publisher,client,version,relatedIdentifiers,registered"
}


def created_query(start, end):
    """DOIs created in [start, end): inclusive lower, exclusive upper, so adjacent slices never overlap."""
    return f"created:[{start} TO {end}}}"


def get(session, params, label, tries=9):
    """Paced GET with incremental backoff; returns the parsed JSON."""
    for attempt in range(tries):  # 9 tries = backoff 2s..256s, ~8.5 min total: enough to wait out a 429 window
        pace()
        try:
            r = session.get(API, params=params, headers=HEADERS, timeout=60)
            r.raise_for_status()
            return r.json()
        except requests.exceptions.RequestException as e:
            if attempt == tries - 1:
                raise
            resp = getattr(e, "response", None)
            wait = float((resp is not None and resp.headers.get("Retry-After")) or 2 ** (attempt + 1))
            reason = f"HTTP {resp.status_code}" if resp is not None else e.__class__.__name__
            logger.warning(f"{label}: {reason}, retrying in {wait:.0f}s...")
            if stop.wait(wait):  # Ctrl+C cuts the wait short; the slice keeps its part + state
                raise


def count(start, end):
    """Number of matching DOIs created in [start, end)."""
    params = {**BASE, "query": created_query(start, end), "page[size]": 0}
    return get(requests, params, f"Count {start}..{end}")["meta"]["total"]


def build_plan():
    """Bisect [1900-01-01, today) level by level until every range holds <= MAX_SLICE rows."""
    lo, hi = date(1900, 1, 1), date.today()  # 1900..2100 matched the full total when this was written
    expected = count(lo, hi)
    logger.info(f"Planning slices for {expected} datasets created before {hi}...")
    todo, leaves = [(lo, hi, expected)], []
    with ThreadPoolExecutor(WORKERS) as pool:
        while todo:
            halves = []
            for s, e, n in todo:
                if n == 0:
                    continue
                if n <= MAX_SLICE or (e - s).days <= 1:
                    leaves.append({"name": f"{s}_{e}", "start": str(s), "end": str(e), "rows": n})
                else:
                    mid = s + timedelta(days=(e - s).days // 2)
                    halves += [(s, mid), (mid, e)]
            counts = list(pool.map(lambda r: count(*r), halves))
            todo = [(s, e, n) for (s, e), n in zip(halves, counts)]
            logger.info(f"  {len(leaves)} slices so far, {len(todo)} ranges left to split")
    leaves.sort(key=lambda l: l["start"])
    # The slices must add up to the whole, or something would be silently skipped. Live data
    # drifts a few rows while planning (records edited mid-plan); a slicing bug (gap or overlap
    # at a boundary) would be off by far more than 0.001%.
    got = sum(l["rows"] for l in leaves)
    if abs(got - expected) > expected * 1e-5:
        raise RuntimeError(f"Slice counts sum to {got}, expected {expected}; slicing is off. Re-run, or delete data/slices/.")
    if got != expected:
        logger.warning(f"Slice counts sum to {got}, expected {expected}: live data drift during planning, continuing")
    SLICE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = PLAN.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(leaves, indent=1))
    os.replace(tmp, PLAN)
    big = max(leaves, key=lambda l: l["rows"])
    logger.info(f"Plan: {len(leaves)} slices, largest {big['name']} with {big['rows']} rows -> {PLAN}")
    return leaves


def done_file(name):
    """Checkpoint file for one slice. Only exists once that slice fully completed."""
    return SLICE_DIR / f"{name}.csv"


def checkpoint_done(name):
    """A checkpoint counts only if it exists with the current header; old-schema files get refetched."""
    try:
        with open(done_file(name), newline="", encoding="utf-8") as f:
            return next(csv.reader(f), None) == FIELDNAMES
    except FileNotFoundError:
        return False


def part_file(name):
    """Rows fetched so far for an unfinished slice."""
    return SLICE_DIR / f"{name}.part.csv"


def part_matches(name):
    """True if the part file was written with the current FIELDNAMES (else it can't be resumed)."""
    with open(part_file(name), newline="", encoding="utf-8") as f:
        return next(csv.reader(f), None) == FIELDNAMES


def state_file(name):
    """Resume point for an unfinished slice: next cursor, rows done, valid byte length of the part file."""
    return SLICE_DIR / f"{name}.state.json"


def load_state(name):
    try:
        return json.loads(state_file(name).read_text())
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


def norm_doi(x):
    """Lowercase and drop resolver prefixes so DOIs from different sources join."""
    x = (x or "").strip().lower()
    for p in ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/", "http://dx.doi.org/", "doi:"):
        if x.startswith(p):
            return x[len(p):]
    return x


def relations(a, kind):
    """`;`-joined targets of one relationType, or None. Other relation types are ignored."""
    ids = [norm_doi(r.get("relatedIdentifier")) for r in a.get("relatedIdentifiers") or []
           if r.get("relationType") == kind]
    return ";".join(i for i in ids if i) or None


def parse_row(d):
    """Map one DOI record to a CSV row; missing fields become None."""
    a = d.get("attributes") or {}
    publisher = a.get("publisher")
    if isinstance(publisher, dict):  # object form when the API is asked for publisher=true
        publisher = publisher.get("name")
    client = ((d.get("relationships") or {}).get("client") or {}).get("data") or {}
    return {
        "doi": norm_doi(a.get("doi")) or None,
        "url": a.get("url"),
        "title": (a.get("titles") or [{}])[0].get("title"),
        "year": a.get("publicationYear"),
        "publisher": publisher,
        "client_id": client.get("id"),
        "version": a.get("version"),
        "registered": a.get("registered"),
        "is_version_of": relations(a, "IsVersionOf"),
        "is_previous_version_of": relations(a, "IsPreviousVersionOf"),
        "is_new_version_of": relations(a, "IsNewVersionOf"),
    }


def fetch_slice(sl, total_expected):
    """Fetch all DOIs for one slice, persisting after every page. Returns True if the slice completed."""
    global datasets_count
    name = sl["name"]
    query = created_query(sl["start"], sl["end"])
    s = requests.Session()
    pages = 0
    state = load_state(name)
    if state and part_file(name).exists() and not part_matches(name):
        logger.info(f"Slice {name}: part file has an old header, starting the slice fresh")
        state = None
    if state and part_file(name).exists():
        cursor, rows_done = state["cursor"], state["rows"]
        # Drop anything appended after the last saved state (crash between append and state save)
        with open(part_file(name), "r+b") as f:
            f.truncate(state["offset"])
        logger.info(f"Resuming slice {name} at row {rows_done}...")
    else:
        cursor, rows_done = "*", 0  # "*" starts a fresh cursor-paginated scan
        with open(part_file(name), "w", newline="", encoding="utf-8") as f:
            csv.DictWriter(f, fieldnames=FIELDNAMES).writeheader()
        logger.info(f"Fetching slice {name}...")
    size = PAGE_SIZE
    try:
        while cursor and not stop.is_set():
            params = {**BASE, "query": query, "page[size]": size, "page[cursor]": cursor}
            # A page the API can't render (persistent 5xx, e.g. one record with a huge
            # relatedIdentifiers list) is retried smaller from the same cursor; the cursor holds
            # the sort position, not the page size. Heavy records cluster, so the slice keeps
            # the smaller size from then on; other slices are unaffected.
            try:
                r = get(s, params, f"Slice {name}", tries=9 if size == 1 else 4)
            except requests.exceptions.RequestException as e:
                # 5xx and timeouts mean "page too heavy"; 4xx is a real error
                resp = getattr(e, "response", None)
                if size == 1 or (resp is not None and resp.status_code < 500):
                    raise
                size //= 2
                logger.warning(f"Slice {name}: page keeps failing, retrying at page[size]={size}")
                continue
            pages += 1
            data = r.get("data") or []
            cursor = next_cursor(r.get("links"))

            # Append the page and fsync it, then save the state pointing past it. State is
            # written via .tmp + rename, so it always describes rows that are on disk.
            with open(part_file(name), "a", newline="", encoding="utf-8") as f:
                csv.DictWriter(f, fieldnames=FIELDNAMES).writerows(parse_row(d) for d in data)
                f.flush()
                os.fsync(f.fileno())
            rows_done += len(data)
            tmp_state = state_file(name).with_suffix(".json.tmp")
            tmp_state.write_text(json.dumps(
                {"cursor": cursor, "rows": rows_done, "offset": part_file(name).stat().st_size}
            ))
            os.replace(tmp_state, state_file(name))

            # Update counter and show progress with ETA
            with counter_lock:
                datasets_count += len(data)
                elapsed = time.time() - start_time
                speed = datasets_count / elapsed if elapsed > 0 else 0
                remaining = total_expected - datasets_count
                eta_secs = remaining / speed if speed > 0 else 0
                eta_str = format_time(eta_secs)

                progress = f"{datasets_count}/{total_expected}"
                logger.info(f"Slice {name} page {pages}: {progress} | {speed:.1f} ds/s | ETA: {eta_str}")

        if cursor:  # stopped by Ctrl+C; part + state stay for the next run
            logger.info(f"Slice {name}: paused at row {rows_done}")
            return False

        # Slice complete: promote the part file to the slice checkpoint, then drop the state
        os.replace(part_file(name), done_file(name))
        state_file(name).unlink(missing_ok=True)
        logger.info(f"✓ Slice {name}: {rows_done} DOIs -> {done_file(name)}")
        return True
    except Exception as e:
        # Part + state are kept: the next run resumes this slice from the last saved page
        logger.error(f"✗ Slice {name}: {e}")
        return False


logger.info("Starting fetch...")
start_time = time.time()
DATA_DIR.mkdir(exist_ok=True)

if PLAN.exists():
    plan = json.loads(PLAN.read_text())
    logger.info(f"Loaded plan with {len(plan)} slices from {PLAN}")
else:
    plan = build_plan()

# Resume: skip every slice that already has a completed checkpoint file
pending = [sl for sl in plan if not checkpoint_done(sl["name"])]
skipped = len(plan) - len(pending)
if skipped:
    logger.info(f"Resuming: {skipped} slice(s) already checkpointed, {len(pending)} to fetch")

ok = True
if pending:
    # Planned counts for the pending slices, minus rows already saved from paused ones,
    # so progress and ETA reflect the work actually left
    total_expected = sum(sl["rows"] for sl in pending)
    total_expected -= sum((load_state(sl["name"]) or {}).get("rows", 0) for sl in pending)
    logger.info(f"Expected total: {total_expected} datasets")

    logger.info(f"Starting with {WORKERS} workers, paced to {1 / INTERVAL:.2f} req/s")

    # Biggest slices first, so a huge one doesn't start last and run alone at the end
    pending.sort(key=lambda sl: -sl["rows"])

    # Poll instead of blocking in pool.map: on Windows a blocking wait swallows Ctrl+C
    pool = ThreadPoolExecutor(WORKERS)
    futures = [pool.submit(fetch_slice, sl, total_expected) for sl in pending]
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

    logger.info(f"Fetched {datasets_count} DOIs in {format_time(time.time() - start_time)}")

if not ok:
    # Keep the checkpoints so the next run only refetches the failed slices
    failed = [sl["name"] for sl in plan if not checkpoint_done(sl["name"])]
    logger.error(f"{len(failed)} slice(s) failed {failed[:5]}...; progress kept. Re-run to resume.")
    raise SystemExit(1)

# Merge: stream every slice checkpoint into a temp master file, atomically swap it in,
# and only then remove the checkpoints. A crash or error (e.g. the CSV is open in Excel)
# at any point before the swap leaves the old master and every checkpoint untouched.
logger.info("Merging slice files...")
total_rows = 0
tmp_output = OUTPUT.with_suffix(".csv.tmp")
with open(tmp_output, "w", newline="", encoding="utf-8") as out:
    w = csv.DictWriter(out, fieldnames=FIELDNAMES)
    w.writeheader()
    for sl in plan:
        with open(done_file(sl["name"]), newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                w.writerow(row)
                total_rows += 1
os.replace(tmp_output, OUTPUT)
for sl in plan:
    done_file(sl["name"]).unlink()
    state_file(sl["name"]).unlink(missing_ok=True)  # left behind if a crash hit between promote and unlink
PLAN.unlink()  # next run plans afresh

logger.info(f"✓ Done: wrote {total_rows} rows to {OUTPUT}")
