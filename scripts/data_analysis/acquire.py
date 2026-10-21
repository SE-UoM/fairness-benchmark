"""Acquire stage: read the DOIs to assess from a CSV or Parquet file."""

from pathlib import Path

import duckdb

READERS = {".parquet": "read_parquet(?)", ".csv": "read_csv(?, all_varchar = true)"}


def read_dois(path, column="doi", limit=None, exclude=frozenset()):
    """Non-empty DOIs of `column` in file order, duplicates removed, first `limit`, minus `exclude`.
    Only the selected rows reach Python, so a 66M-row input is fine."""
    reader = READERS.get(Path(path).suffix.lower())
    if reader is None:
        raise ValueError(f"unsupported input {path}: use one of {', '.join(READERS)}")
    col = '"' + column.replace('"', '""') + '"'
    sql = f"SELECT CAST({col} AS VARCHAR) FROM {reader} WHERE trim(CAST({col} AS VARCHAR)) <> ''"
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
