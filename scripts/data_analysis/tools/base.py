"""The interface every FAIR tool adapter implements. The pipeline only uses these members."""

from typing import Protocol


class FairTool(Protocol):
    name: str  # column prefix and default output file name, e.g. "fuji"
    columns: list[str]  # every output column, in order; error rows use the same schema
    reference_doi: str  # known DOI re-assessed with every batch to catch silent score drops
    check_column: str | list[str]  # column(s) of the reference row compared against the run's baseline
    # Optional `max_workers: int`: run_analysis.py caps --workers at it (tools that can't run in parallel)

    def assess(self, doi: str) -> dict:
        """Call the tool for one DOI and return its raw response. Raise on any failure."""
        ...

    def to_row(self, doi: str, raw: dict) -> dict:
        """Map a raw response to one row over `columns`."""
        ...
