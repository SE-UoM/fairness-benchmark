"""
Merge the slice CSVs in data/raw/slices/ into one new file, leaving every slice file untouched.
Output: data/interim/datasets_metadata_merged.parquet (or .csv if -o ends in .csv)

Usage:
    python scripts/data_acquisition/02_merge_slices.py                  # finished slices only (<SLICE>.csv[.gz])
    python scripts/data_acquisition/02_merge_slices.py --include-parts  # also unfinished slices (<SLICE>.part.csv)
    python scripts/data_acquisition/02_merge_slices.py -o data/foo.csv  # custom output file

Files whose header differs from the first one (old schema) are skipped with a warning.
DuckDB reads the slices in batches, in parallel; one writer appends each batch in slice order.
Logs one line per batch with progress and ETA. All columns stay text, exactly as in the slices;
cast in your queries.
"""

import argparse
import gzip
import os
import time
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.csv as pa_csv
import pyarrow.parquet as pq

# Anchored to this script so it runs from any cwd; -o paths stay relative to the cwd
DATA_DIR = Path(__file__).resolve().parent / "data"
SLICE_DIR = DATA_DIR / "raw" / "slices"
OUTPUT = DATA_DIR / "interim" / "datasets_metadata_merged.parquet"
BATCH_BYTES = 100e6  # slice bytes on disk per read batch (gzip ~11x, so ~1 GB of text in flight)

ap = argparse.ArgumentParser()
ap.add_argument("--include-parts", action="store_true", help="also merge unfinished .part.csv slices")
ap.add_argument("-o", "--output", type=Path, default=OUTPUT, help=f"output .parquet or .csv (default: {OUTPUT})")
args = ap.parse_args()
OUTPUT = args.output
fmt = "csv" if OUTPUT.suffix == ".csv" else "parquet"

# Slices are raw (.csv) or gzipped (.csv.gz, the form committed to git); take one file per slice.
# Slice names start with their start date, so a name sort is chronological
slices = {}
for p in sorted(SLICE_DIR.glob("*.csv*")):
    name = p.name.removesuffix(".gz")
    if name.endswith(".csv") and (args.include_parts or not name.endswith(".part.csv")):
        slices[name] = p
files = [slices[n] for n in sorted(slices)]
if not files:
    raise SystemExit(f"No slice CSVs in {SLICE_DIR}")


def header_of(p):
    with (gzip.open if p.suffix == ".gz" else open)(p, "rt", newline="", encoding="utf-8") as f:
        return f.readline()


start = time.monotonic()


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')} +{time.monotonic() - start:6.1f}s] {msg}", flush=True)


log(f"found {len(files)} slices in {SLICE_DIR}")
header = header_of(files[0])
used = []
for p in files:
    if header_of(p) == header:
        used.append(p)
    else:
        log(f"skip {p.name}: different header")
size_mb = sum(p.stat().st_size for p in used) / 1e6
log(f"merging {len(used)} files ({size_mb:,.0f} MB on disk) -> {OUTPUT} ({fmt})")

# Parallel read, sequential write: DuckDB reads a batch of slices on all cores and streams the rows
# to one writer. Memory stays at about one batch, rows stay in slice order, and progress counts
# finished files, so the ETA is real (DuckDB's own progress bar tracks reading only).
batches, cur, cur_size = [], [], 0
for p in used:
    cur.append(p)
    cur_size += p.stat().st_size
    if cur_size >= BATCH_BYTES:
        batches.append(cur)
        cur, cur_size = [], 0
if cur:
    batches.append(cur)

OUTPUT.parent.mkdir(parents=True, exist_ok=True)
tmp = OUTPUT.with_name(OUTPUT.name + ".tmp")
con = duckdb.connect()
con.execute("SET enable_progress_bar = false")
writer, rows, done_bytes, total_bytes = None, 0, 0, sum(p.stat().st_size for p in used)
merge_start = time.monotonic()
with pa.OSFile(str(tmp), "wb") as sink:  # opened here so it is closed on Windows before os.replace
    for i, batch in enumerate(batches, 1):
        reader = con.execute(
            "SELECT * FROM read_csv(?, header = true, all_varchar = true)", [[p.as_posix() for p in batch]]
        ).to_arrow_reader()
        if writer is None:
            writer = (pq.ParquetWriter(sink, reader.schema, compression="zstd") if fmt == "parquet"
                      else pa_csv.CSVWriter(sink, reader.schema))
        for rb in reader:
            writer.write_batch(rb)
            rows += rb.num_rows
        done_bytes += sum(p.stat().st_size for p in batch)
        el = time.monotonic() - merge_start
        log(f"batch {i}/{len(batches)}  {done_bytes / total_bytes:6.1%}  {rows:>12,} rows  "
            f"ETA {el * (total_bytes - done_bytes) / done_bytes:5.0f}s")
    writer.close()
os.replace(tmp, OUTPUT)  # an old output is only replaced once the new one is complete
log(f"merged {len(used)}/{len(files)} files, {rows:,} rows, {OUTPUT.stat().st_size / 1e6:,.0f} MB -> {OUTPUT}")
