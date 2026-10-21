"""Save stage: verified batches go to Parquet part files next to the output, which double as the
resume state; at the end they are consolidated into one CSV or Parquet file."""

import logging
import os
import shutil
from datetime import datetime
from pathlib import Path

import duckdb
import pandas as pd

logger = logging.getLogger(__name__)

FORMATS = {".parquet": "(FORMAT parquet)", ".csv": "(FORMAT csv, HEADER true)"}


def _q(name):
    return '"' + name.replace('"', '""') + '"'


class ResultWriter:
    """Use as `with ResultWriter(output, tool) as w:`. Holds `<output>.lock` for the whole run."""

    def __init__(self, output, tool):
        self.output = Path(output)
        if self.output.suffix.lower() not in FORMATS:
            raise ValueError(f"unsupported output {output}: use one of {', '.join(FORMATS)}")
        self.columns = tool.columns
        self.error_column = f"{tool.name}_error"
        self.parts = Path(f"{self.output}.parts")
        self.lock = Path(f"{self.output}.lock")

    def __enter__(self):
        self.output.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(self.lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            raise RuntimeError(f"another run is using {self.output}; delete {self.lock} "
                               "if no run is active") from None
        os.write(fd, f"pid {os.getpid()}, started {datetime.now().isoformat(timespec='seconds')}\n".encode())
        os.close(fd)
        return self

    def __exit__(self, *exc):
        self.lock.unlink(missing_ok=True)

    def _part_files(self):
        # .tmp leftovers from a crash mid-write are never matched
        return sorted(self.parts.glob("part-*.parquet"))

    def write_batch(self, rows):
        self.parts.mkdir(exist_ok=True)
        existing = self._part_files()
        n = int(existing[-1].stem.split("-")[1]) + 1 if existing else 1
        part = self.parts / f"part-{n:06d}.parquet"
        tmp = part.with_name(part.name + ".tmp")
        pd.DataFrame(rows, columns=self.columns).to_parquet(tmp, index=False)
        os.replace(tmp, part)  # all-or-nothing, so a part file is never half-written

    def _sources(self):
        """SQL selecting every saved row with a `_src` priority column (higher = newer)."""
        selects = []
        if self.output.exists():
            # CSV: detect types over the whole file so scores come back numeric, and allow the
            # long fuji_results JSON lines
            reader = ("read_parquet(?)" if self.output.suffix.lower() == ".parquet"
                      else "read_csv(?, sample_size = -1, max_line_size = 100000000)")
            selects.append((f"SELECT *, 0 AS _src FROM {reader}", [self.output.as_posix()]))
        for i, part in enumerate(self._part_files(), 1):
            selects.append((f"SELECT *, {i} AS _src FROM read_parquet(?)", [part.as_posix()]))
        if not selects:
            return None, []
        return (" UNION ALL BY NAME ".join(s for s, _ in selects),
                [p for _, ps in selects for p in ps])

    def done_dois(self):
        """DOIs that already have a successful row, in the parts or the existing output."""
        sql, params = self._sources()
        if sql is None:
            return set()
        con = duckdb.connect()
        try:
            rows = con.execute(f"SELECT DISTINCT doi FROM ({sql}) WHERE {_q(self.error_column)} IS NULL",
                               params).fetchall()
        finally:
            con.close()
        return {d for (d,) in rows}

    def consolidate(self):
        """Write the latest row per DOI to the output (atomically) and remove the parts."""
        sql, params = self._sources()
        if sql is None or not self._part_files():
            logger.info("nothing new to consolidate into %s", self.output)
            shutil.rmtree(self.parts, ignore_errors=True)
            return
        cols = ", ".join(_q(c) for c in self.columns)
        tmp = self.output.with_name(self.output.name + ".tmp")
        target = tmp.as_posix().replace("'", "''")
        con = duckdb.connect()
        try:
            con.execute(
                f"COPY (SELECT {cols} FROM ({sql}) QUALIFY row_number() OVER "
                f"(PARTITION BY doi ORDER BY _src DESC) = 1 ORDER BY doi) "
                f"TO '{target}' {FORMATS[self.output.suffix.lower()]}", params)
        finally:
            con.close()
        os.replace(tmp, self.output)  # a crash before this line leaves the previous output intact
        shutil.rmtree(self.parts)
        logger.info("consolidated into %s", self.output)
