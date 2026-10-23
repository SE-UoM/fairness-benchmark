"""
Merge the per-tool result files of run_analysis.py into one CSV or Parquet file, one row per DOI.
See scripts/data_analysis/README.md.

    python scripts/data_analysis/merge_results.py --drop-json
    python scripts/data_analysis/merge_results.py a.parquet b.csv --output merged.parquet

Without input files, takes data/<tool>_results.parquet of every registered tool that has one.
"""

import argparse
import logging
import sys
from pathlib import Path

import duckdb

from save import FORMATS
from tools import TOOLS

DATA_DIR = Path(__file__).resolve().parent / "data"
# CSV: detect types over the whole file and allow the long JSON lines, as save.py does
READERS = {".parquet": "read_parquet(?)", ".csv": "read_csv(?, sample_size = -1, max_line_size = 100000000)"}

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


def merge(inputs, output, drop_json=False):
    """Full outer join of `inputs` on doi, so a DOI assessed by only some tools still gets a row.
    Every tool's columns except doi carry its prefix (F-UJI's resolved_url and
    normalized_object_identifier have no other source), so nothing else collides."""
    output = Path(output)
    if output.suffix.lower() not in FORMATS:
        raise ValueError(f"unsupported output {output}: use one of {', '.join(FORMATS)}")
    tables = []
    for i, path in enumerate(map(Path, inputs)):
        reader = READERS.get(path.suffix.lower())
        if reader is None:
            raise ValueError(f"unsupported input {path}: use one of {', '.join(READERS)}")
        # doi as text everywhere: a CSV reader could type it differently from another input
        tables.append(f"(SELECT * REPLACE (CAST(doi AS VARCHAR) AS doi) FROM {reader}) AS t{i}")
    source = tables[0] + "".join(f" FULL OUTER JOIN {t} USING (doi)" for t in tables[1:])
    params = [Path(p).as_posix() for p in inputs]
    con = duckdb.connect()
    try:
        columns = [d[0] for d in con.execute(f"SELECT * FROM {source} LIMIT 0", params).description]
        if drop_json:  # the full responses: ~80 KB per DOI for F-UJI alone
            columns = [c for c in columns if not c.endswith("_results")]
        cols = ", ".join('"' + c.replace('"', '""') + '"' for c in columns)
        target = output.as_posix().replace("'", "''")
        con.execute(f"COPY (SELECT {cols} FROM {source} ORDER BY doi) TO '{target}' "
                    f"{FORMATS[output.suffix.lower()]}", params)
        rows = con.execute(f"SELECT count(*) FROM {source}", params).fetchone()[0]
    finally:
        con.close()
    return rows, len(columns)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("inputs", nargs="*", help="result files (.csv or .parquet); default: every "
                                             "data/<tool>_results.parquet of a registered tool")
    p.add_argument("--output", default=str(DATA_DIR / "all_results.csv"),
                   help=".csv or .parquet; default: scripts/data_analysis/data/all_results.csv")
    p.add_argument("--drop-json", action="store_true", help="leave out the <tool>_results JSON columns")
    args = p.parse_args(argv)
    inputs = args.inputs or [str(f) for f in (DATA_DIR / f"{n}_results.parquet" for n in TOOLS) if f.exists()]
    if not inputs:
        logger.error("no result files found in %s; run run_analysis.py first or name the files", DATA_DIR)
        return 1
    try:
        rows, ncols = merge(inputs, args.output, args.drop_json)
    except (ValueError, duckdb.Error) as e:
        logger.error("%s", e)
        return 1
    logger.info("merged %d file(s) into %s: %d DOIs, %d columns", len(inputs), args.output, rows, ncols)
    return 0


if __name__ == "__main__":
    sys.exit(main())
