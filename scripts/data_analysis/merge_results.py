"""
Merge the per-tool result files of run_analysis.py into one CSV or Parquet file, one row per DOI.
See scripts/data_analysis/README.md.

    python scripts/data_analysis/merge_results.py --run pilot --drop-json
    python scripts/data_analysis/merge_results.py a.parquet b.csv --output merged.parquet
    python scripts/data_analysis/merge_results.py "fuji_shard*.parquet" fair_enough.parquet --output all.csv

With --run and no input files, takes data/<RUN>/<tool>.parquet and data/<RUN>/<tool>_shard*.parquet
(stacked) of every registered tool that has them, and writes data/<RUN>/all_results.csv.
"""

import argparse
import logging
import sys
from pathlib import Path

import duckdb

from save import FORMATS
from tools import TOOLS

DATA_DIR = Path(__file__).resolve().parent / "data"
# CSV: detect types over the whole file and allow the long JSON lines, as save.py does.
# union_by_name: a tool's shards are stacked, and a shard whose column is all empty may type it differently
READERS = {".parquet": "read_parquet(?, union_by_name = true)",
           ".csv": "read_csv(?, sample_size = -1, max_line_size = 100000000, union_by_name = true)"}

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


def merge(inputs, output, drop_json=False):
    """Full outer join of `inputs` on doi, so a DOI assessed by only some tools still gets a row.
    An input is one tool's results: a file, a glob, or a list of files (its shards), stacked first.
    Every tool's columns except doi carry its prefix (F-UJI's resolved_url and
    normalized_object_identifier have no other source), so nothing else collides."""
    output = Path(output)
    if output.suffix.lower() not in FORMATS:
        raise ValueError(f"unsupported output {output}: use one of {', '.join(FORMATS)}")
    tables, params = [], []
    for i, item in enumerate(inputs):
        paths = [Path(item)] if isinstance(item, (str, Path)) else [Path(p) for p in item]
        reader = READERS.get(paths[0].suffix.lower())
        if reader is None or any(p.suffix.lower() != paths[0].suffix.lower() for p in paths):
            raise ValueError(f"unsupported input {item}: use one of {', '.join(READERS)}, one format per tool")
        # doi as text everywhere: a CSV reader could type it differently from another input
        tables.append(f"(SELECT * REPLACE (CAST(doi AS VARCHAR) AS doi) FROM {reader}) AS t{i}")
        params.append([p.as_posix() for p in paths])
    source = tables[0] + "".join(f" FULL OUTER JOIN {t} USING (doi)" for t in tables[1:])
    con = duckdb.connect()
    try:
        for i, (table, files) in enumerate(zip(tables, params)):
            # Shards are disjoint, so a repeated DOI means overlapping files (e.g. a full run and its
            # shards both given), which the join would silently multiply
            dup = con.execute(f"SELECT doi FROM {table} GROUP BY doi HAVING count(*) > 1 LIMIT 1",
                              [files]).fetchone()
            if dup:
                raise ValueError(f"DOI {dup[0]} appears more than once in {inputs[i]}: "
                                 "its files overlap, give each tool's DOIs only once")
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
    p.add_argument("inputs", nargs="*", help="result files (.csv or .parquet), one per tool; a quoted glob "
                                             "stacks a tool's shards. Default: every data/<RUN>/<tool>"
                                             ".parquet and data/<RUN>/<tool>_shard*.parquet of a registered tool")
    p.add_argument("--run", help="run folder name under scripts/data_analysis/data/")
    p.add_argument("--output", help=".csv or .parquet; default: scripts/data_analysis/data/<RUN>/all_results.csv")
    p.add_argument("--drop-json", action="store_true", help="leave out the <tool>_results JSON columns")
    args = p.parse_args(argv)
    if not args.run and not (args.inputs and args.output):
        p.error("--run is required (unless input files and --output are given)")
    run_dir = DATA_DIR / (args.run or "")
    output = args.output or run_dir / "all_results.csv"
    # per tool: its single-run file and its shard files (run_analysis.py --shard), stacked
    found = ([*run_dir.glob(f"{n}.parquet"), *sorted(run_dir.glob(f"{n}_shard*.parquet"))]
             for n in TOOLS)
    inputs = args.inputs or [files for files in found if files]
    if not inputs:
        logger.error("no result files found in %s; run run_analysis.py first or name the files", run_dir)
        return 1
    try:
        rows, ncols = merge(inputs, output, args.drop_json)
    except (ValueError, duckdb.Error) as e:
        logger.error("%s", e)
        return 1
    logger.info("merged %d tool(s) into %s: %d DOIs, %d columns", len(inputs), output, rows, ncols)
    return 0


if __name__ == "__main__":
    sys.exit(main())
