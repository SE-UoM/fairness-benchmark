"""
Keep the datasets of the selected publishers, as input for the FAIR runs (scripts/data_analysis).
Input (never modified):
  - data/publishers_dataset_counts.csv: the publishers to keep (column `publisher`, exact match)
  - data/interim/datasets_latest.parquet: every dataset, from 03_dedupe_versions.py
  - data/processed/datasets_kaggle_hf_latest.parquet: Kaggle and Hugging Face, from 04_kaggle_hf_latest.py.
    These replace their rows in datasets_latest, which has one row per Kaggle version, not per dataset
Output: data/processed/selected/datasets_selected.csv (all publishers) and
data/processed/selected/by_publisher/<publisher>.csv (one per publisher), sorted by publisher, then doi.

    python scripts/data_acquisition/05_select_publishers.py
"""

import argparse
import logging
import re
import sys
from pathlib import Path

import duckdb

# Anchored to this script so it runs from any cwd; paths given as arguments stay relative to the cwd
DATA_DIR = Path(__file__).resolve().parent / "data"
PUBLISHERS = (DATA_DIR / "publishers_dataset_counts.csv").as_posix()
LATEST = (DATA_DIR / "interim" / "datasets_latest.parquet").as_posix()
KAGGLE_HF = (DATA_DIR / "processed" / "datasets_kaggle_hf_latest.parquet").as_posix()
OUTPUT_DIR = DATA_DIR / "processed" / "selected"
KAGGLE_HF_CLIENTS = ("kaggle.kaggle", "kqag.vgbkgw")  # as in 04_kaggle_hf_latest.py PLATFORMS
COLUMNS = ["doi", "url", "title", "year", "publisher", "client_id", "version", "registered",
           "is_version_of", "is_previous_version_of", "is_new_version_of", "group_id", "n_versions"]

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


def file_name(publisher):
    """'World Bank, Development Data Group' -> 'world_bank_development_data_group'."""
    return re.sub(r"[^a-z0-9]+", "_", publisher.lower()).strip("_")


def select(publishers=PUBLISHERS, latest=LATEST, kaggle_hf=KAGGLE_HF, output_dir=OUTPUT_DIR):
    """Write the combined and per-publisher CSVs; return {publisher: rows}."""
    output_dir = Path(output_dir)
    (output_dir / "by_publisher").mkdir(parents=True, exist_ok=True)
    # The 04 output has extra columns and is_version_of as a number (always empty there)
    cols = ", ".join(f"CAST({c} AS VARCHAR) AS {c}" if c != "n_versions" else c for c in COLUMNS)
    clients = ", ".join(f"'{c}'" for c in KAGGLE_HF_CLIENTS)
    con = duckdb.connect()
    try:
        con.execute("CREATE TEMP TABLE wanted AS SELECT DISTINCT trim(publisher) AS publisher "
                    "FROM read_csv(?, all_varchar = true)", [str(publishers)])
        con.execute(f"""
            CREATE TEMP TABLE selected AS
            SELECT * FROM (
                SELECT {cols} FROM read_parquet(?) WHERE client_id NOT IN ({clients})
                UNION ALL
                SELECT {cols} FROM read_parquet(?)
            ) WHERE publisher IN (SELECT publisher FROM wanted)
            ORDER BY publisher, doi""", [str(latest), str(kaggle_hf)])
        missing = [p for (p,) in con.execute(
            "SELECT publisher FROM wanted EXCEPT SELECT publisher FROM selected").fetchall()]
        if missing:  # a typo or a renamed publisher would otherwise just vanish from the study
            raise RuntimeError(f"no datasets for publisher(s): {missing}")
        # ponytail: a DOI listed under two kept publishers would be assessed once but counted twice
        dupes = con.execute("SELECT count(*) - count(DISTINCT doi) FROM selected").fetchone()[0]
        if dupes:
            raise RuntimeError(f"{dupes} DOIs appear more than once")

        combined = output_dir / "datasets_selected.csv"
        con.execute(f"COPY selected TO '{combined.as_posix()}' (HEADER)")
        counts = dict(con.execute("SELECT publisher, count(*) FROM selected GROUP BY 1 ORDER BY 2").fetchall())
        for publisher, n in counts.items():
            path = output_dir / "by_publisher" / f"{file_name(publisher)}.csv"
            con.execute("CREATE OR REPLACE TEMP TABLE one AS FROM selected WHERE publisher = ?", [publisher])
            con.execute(f"COPY one TO '{path.as_posix()}' (HEADER)")
            logger.info("%7d  %s -> %s", n, publisher, path.name)
        logger.info("%d datasets of %d publishers -> %s", sum(counts.values()), len(counts), combined)
        return counts
    finally:
        con.close()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--publishers", default=PUBLISHERS, help="CSV with a `publisher` column")
    p.add_argument("--output-dir", default=OUTPUT_DIR)
    args = p.parse_args(argv)
    try:
        select(args.publishers, output_dir=args.output_dir)
    except RuntimeError as e:
        logger.error(str(e))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
