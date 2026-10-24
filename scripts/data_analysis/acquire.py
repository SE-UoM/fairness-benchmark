"""Acquire stage: read the DOIs to assess from a CSV or Parquet file."""

from pathlib import Path

import duckdb

READERS = {".parquet": "read_parquet(?)", ".csv": "read_csv(?, all_varchar = true)"}


def read_dois(path, column="doi", limit=None, exclude=frozenset(), shard=None):
    """Non-empty DOIs of `column` in file order, duplicates removed, first `limit`, minus `exclude`.
    `shard=(k, n)` keeps only the k-th of n disjoint subsets (k from 1), before `limit`.
    Only the selected rows reach Python, so a 66M-row input is fine."""
    reader = READERS.get(Path(path).suffix.lower())
    if reader is None:
        raise ValueError(f"unsupported input {path}: use one of {', '.join(READERS)}")
    col = '"' + column.replace('"', '""') + '"'
    sql = f"SELECT CAST({col} AS VARCHAR) FROM {reader} WHERE trim(CAST({col} AS VARCHAR)) <> ''"
    if shard is not None:
        k, n = shard
        # md5, not DuckDB's hash(): the same DOI must land in the same shard on every machine and
        # DuckDB version. ponytail: hashed after trim() (spaces only), so two spellings that differ
        # in a trailing tab/newline can land in different shards and be assessed twice
        sql += f" AND md5_number(trim(CAST({col} AS VARCHAR))) % {int(n)} = {int(k) - 1}"
    if limit is not None:
        sql += f" LIMIT {int(limit)}"
    con = duckdb.connect()
    try:
        # ponytail: duplicates removed in Python after LIMIT, so --limit N can give fewer than N
        # when the input repeats DOIs; deduplicating 66M rows in DuckDB costs a full hash of the file
        dois = dict.fromkeys(d.strip() for (d,) in con.execute(sql, [str(path)]).fetchall())
    finally:
        con.close()
    return [d for d in dois if d not in exclude]
