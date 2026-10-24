"""
Collapse multiple versions of the same dataset to the latest one.
Input: data/interim/datasets_metadata_merged.parquet (never modified). Output: data/interim/datasets_latest.parquet
Input and output may be .csv or .parquet (picked by extension):
    python scripts/data_acquisition/03_dedupe_versions.py [INPUT] [OUTPUT]

Versions are grouped by union-find over version edges: IsVersionOf (-> concept DOI),
IsPreviousVersionOf / IsNewVersionOf, and DOI patterns for Figshare (`10.6084/...vN`) and
Mendeley (`10.17632/<id>.<N>`). Rows with no edges are their own group. The 76M rows stay in
DuckDB; only the edge list (a few million) comes into Python.

Output rows are unordered. Per group the kept row is: a concrete version over a concept DOI, then not superseded, then
highest version number, then latest `registered`, then smallest doi. group_id is the concept
DOI if the group has one, else its smallest member.
"""

import logging
import os
import sys
import tempfile
from pathlib import Path

import duckdb
import pandas as pd

# Anchored to this script so it runs from any cwd; paths given as arguments stay relative to the cwd
DATA_DIR = Path(__file__).resolve().parent / "data"
INPUT = (DATA_DIR / "interim" / "datasets_metadata_merged.parquet").as_posix()
OUTPUT = (DATA_DIR / "interim" / "datasets_latest.parquet").as_posix()
# ponytail: fixed cap that fits a 32 GB machine with other apps open; raise it on a bigger box for speed
MEMORY_LIMIT = os.environ.get("DEDUPE_MEMORY_LIMIT", "8GB")
FIELDNAMES = ["doi", "url", "title", "year", "publisher", "client_id",
              "version", "registered", "is_version_of", "is_previous_version_of", "is_new_version_of"]
# Stripped DOI-pattern key, NULL for other prefixes
PATTERN_KEY = r"""coalesce(nullif(regexp_extract(doi, '^(10\.6084/.+)\.v\d+$', 1), ''),
                           nullif(regexp_extract(doi, '^(10\.17632/[^./]+)\.\d+$', 1), ''))"""
# Version number in a pattern DOI's suffix, NULL otherwise
PATTERN_NUM = r"""coalesce(nullif(regexp_extract(r.doi, '^10\.6084/.+\.v(\d+)$', 1), ''),
                           nullif(regexp_extract(r.doi, '^10\.17632/[^./]+\.(\d+)$', 1), ''))"""

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


def targets(col):
    """One row per `;`-separated target of a relation column."""
    return f"SELECT doi, unnest(string_split({col}, ';')) AS t FROM rows WHERE coalesce({col}, '') <> ''"


def dedupe(input_path, output_path):
    # ~70M rows don't fit in RAM: run on a temp database file next to the output, so DuckDB
    # spills to disk under MEMORY_LIMIT instead of failing an allocation. Deleted afterwards.
    with tempfile.TemporaryDirectory(dir=Path(output_path).resolve().parent, prefix="dedupe_") as tmp:
        con = duckdb.connect(f"{tmp}/work.duckdb")
        try:
            return _dedupe(con, input_path, output_path)
        finally:
            con.close()  # Windows can't delete the directory while the file is open


def _dedupe(con, input_path, output_path):
    con.execute(f"SET memory_limit = '{MEMORY_LIMIT}'")
    con.execute("SET preserve_insertion_order = false")  # output is ORDER BY doi anyway; saves memory
    con.execute("SET enable_progress_bar = false")  # its percentages are misleading here; the stage logs below aren't
    reader = (f"read_parquet('{input_path}')" if input_path.endswith(".parquet")
              else f"read_csv('{input_path}', header=true, all_varchar=true)")
    con.execute(f"CREATE TABLE rows AS SELECT * FROM {reader}")
    n_rows = con.execute("SELECT count(*) FROM rows").fetchone()[0]
    logger.info(f"Loaded {n_rows:,} rows from {input_path}")

    # Concept nodes: IsVersionOf targets and stripped pattern keys
    con.execute(f"""CREATE TABLE concepts AS
        SELECT t AS doi FROM ({targets('is_version_of')})
        UNION SELECT {PATTERN_KEY} FROM rows WHERE {PATTERN_KEY} IS NOT NULL""")
    edges = con.execute(f"""
        {targets('is_version_of')} UNION ALL {targets('is_previous_version_of')}
        UNION ALL {targets('is_new_version_of')}
        UNION ALL SELECT doi, {PATTERN_KEY} FROM rows WHERE {PATTERN_KEY} IS NOT NULL""").fetchall()
    concepts = {d for (d,) in con.execute("SELECT doi FROM concepts").fetchall()}
    logger.info(f"Grouping {len(edges):,} version edges ({len(concepts):,} concept DOIs)")

    # Union-find (path halving) over edge nodes only
    parent = {}
    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for a, b in edges:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)  # root = smallest member

    # Representative: smallest concept DOI in the group, else the root (= smallest member)
    rep = {}
    for x in parent:
        r = find(x)
        if x in concepts and (rep.get(r) not in concepts or x < rep[r]):
            rep[r] = x
    groups = pd.DataFrame({"doi": list(parent), "group_id": [rep.get(find(x), find(x)) for x in parent]})
    con.register("groups", groups)
    del parent, edges
    logger.info(f"{len(groups):,} DOIs are in version groups; ranking versions")

    # Rank on narrow keys only (rowid + sort columns); the wide rows (titles, urls) are joined
    # back for the winners. Sorting 70M full rows was what made this step crawl and spill ~20 GB.
    con.execute(f"""CREATE TABLE winners AS
        WITH superseded AS (
            -- points to a newer version present in the data (pointers to concepts don't count:
            -- Figshare versions say IsPreviousVersionOf their concept DOI)
            SELECT p.doi FROM ({targets('is_previous_version_of')}) p
                JOIN rows r ON r.doi = p.t WHERE p.t NOT IN (SELECT doi FROM concepts)
            UNION SELECT n.t FROM ({targets('is_new_version_of')}) n
        ), scored AS (
            SELECT r.rowid AS rid, r.doi, r.registered, coalesce(g.group_id, r.doi) AS group_id,
                   r.doi IN (SELECT doi FROM concepts) AS is_concept,
                   r.doi IN (SELECT doi FROM superseded) AS is_superseded,
                   list_transform(coalesce(nullif(regexp_extract_all(r.version, '\\d+'), []),
                                           regexp_extract_all({PATTERN_NUM}, '\\d+')),
                                  x -> coalesce(try_cast(x AS HUGEINT), 0)) AS ver
            FROM rows r LEFT JOIN groups g ON g.doi = r.doi
        ), ranked AS (
            SELECT rid, group_id, count(*) OVER w AS n_versions,
                   row_number() OVER (w ORDER BY is_concept, is_superseded, ver DESC,
                                      registered DESC NULLS LAST, doi) AS rn
            FROM scored WINDOW w AS (PARTITION BY group_id)
        )
        SELECT rid, group_id, n_versions FROM ranked WHERE rn = 1""")
    n_out = con.execute("SELECT count(*) FROM winners").fetchone()[0]
    logger.info(f"Writing {n_out:,} latest versions to {output_path}")
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    cols = ", ".join([f"r.{c}" for c in FIELDNAMES] + ["w.group_id", "w.n_versions"])
    # ponytail: unordered output (a final ORDER BY doi re-sorted all wide rows); sort in queries if needed
    con.execute(f"COPY (SELECT {cols} FROM winners w JOIN rows r ON r.rowid = w.rid) TO '{output_path}' "
                + ("(FORMAT parquet, COMPRESSION zstd)" if output_path.endswith(".parquet") else "(HEADER)"))
    logger.info(f"Input rows: {n_rows:,}, groups: {n_out:,}, rows dropped: {n_rows - n_out:,} -> {output_path}")
    return n_rows, n_out


if __name__ == "__main__":
    dedupe(*(sys.argv[1:3] or (INPUT, OUTPUT)))
