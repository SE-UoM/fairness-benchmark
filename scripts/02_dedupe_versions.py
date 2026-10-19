"""
Collapse multiple versions of the same dataset to the latest one.
Input: data/datasets_metadata.csv (never modified). Output: data/datasets_latest.csv

Versions are grouped by union-find over version edges: IsVersionOf (-> concept DOI),
IsPreviousVersionOf / IsNewVersionOf, and DOI patterns for Figshare (`10.6084/...vN`) and
Mendeley (`10.17632/<id>.<N>`). Rows with no edges are their own group. The 76M rows stay in
DuckDB; only the edge list (a few million) comes into Python.

Per group the kept row is: a concrete version over a concept DOI, then not superseded, then
highest version number, then latest `registered`, then smallest doi. group_id is the concept
DOI if the group has one, else its smallest member.
"""

import logging
import sys

import duckdb
import pandas as pd

INPUT = "data/datasets_metadata.csv"
OUTPUT = "data/datasets_latest.csv"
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
    con = duckdb.connect()
    con.execute(f"CREATE TABLE rows AS SELECT * FROM read_csv('{input_path}', header=true, all_varchar=true)")
    n_rows = con.execute("SELECT count(*) FROM rows").fetchone()[0]

    # Concept nodes: IsVersionOf targets and stripped pattern keys
    con.execute(f"""CREATE TABLE concepts AS
        SELECT t AS doi FROM ({targets('is_version_of')})
        UNION SELECT {PATTERN_KEY} FROM rows WHERE {PATTERN_KEY} IS NOT NULL""")
    edges = con.execute(f"""
        {targets('is_version_of')} UNION ALL {targets('is_previous_version_of')}
        UNION ALL {targets('is_new_version_of')}
        UNION ALL SELECT doi, {PATTERN_KEY} FROM rows WHERE {PATTERN_KEY} IS NOT NULL""").fetchall()
    concepts = {d for (d,) in con.execute("SELECT doi FROM concepts").fetchall()}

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

    con.execute(f"""CREATE TABLE ranked AS
        WITH superseded AS (
            -- points to a newer version present in the data (pointers to concepts don't count:
            -- Figshare versions say IsPreviousVersionOf their concept DOI)
            SELECT p.doi FROM ({targets('is_previous_version_of')}) p
                JOIN rows r ON r.doi = p.t WHERE p.t NOT IN (SELECT doi FROM concepts)
            UNION SELECT n.t FROM ({targets('is_new_version_of')}) n
        ), scored AS (
            SELECT r.*, coalesce(g.group_id, r.doi) AS group_id,
                   r.doi IN (SELECT doi FROM concepts) AS is_concept,
                   r.doi IN (SELECT doi FROM superseded) AS is_superseded,
                   list_transform(coalesce(nullif(regexp_extract_all(r.version, '\\d+'), []),
                                           regexp_extract_all({PATTERN_NUM}, '\\d+')),
                                  x -> coalesce(try_cast(x AS HUGEINT), 0)) AS ver
            FROM rows r LEFT JOIN groups g ON g.doi = r.doi
        )
        SELECT *, count(*) OVER w AS n_versions,
               row_number() OVER (w ORDER BY is_concept, is_superseded, ver DESC,
                                  registered DESC NULLS LAST, doi) AS rn
        FROM scored WINDOW w AS (PARTITION BY group_id)""")
    cols = ", ".join(FIELDNAMES + ["group_id", "n_versions"])
    con.execute(f"COPY (SELECT {cols} FROM ranked WHERE rn = 1 ORDER BY doi) TO '{output_path}' (HEADER)")
    n_out = con.execute("SELECT count(*) FROM ranked WHERE rn = 1").fetchone()[0]
    logger.info(f"Input rows: {n_rows}, groups: {n_out}, rows dropped: {n_rows - n_out} -> {output_path}")
    return n_rows, n_out


if __name__ == "__main__":
    dedupe(*(sys.argv[1:3] or (INPUT, OUTPUT)))
