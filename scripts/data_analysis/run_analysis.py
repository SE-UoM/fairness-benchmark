"""
Assess DOIs with a FAIR tool and save one row per DOI: acquire (read DOIs) -> process (run the
tool) -> save (CSV or Parquet). See scripts/data_analysis/README.md.

    python scripts/data_analysis/run_analysis.py --tool fuji --run pilot \
        --input scripts/data_acquisition/data/interim/datasets_latest.parquet --limit 1000

Re-running the same command resumes: DOIs with a saved result are skipped, failed ones retried.
"""

import argparse
import logging
import sys
from pathlib import Path

import merge_results
import process
from acquire import read_dois
from save import ResultWriter
from tools import TOOLS

DATA_DIR = Path(__file__).resolve().parent / "data"

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


def shard_arg(value):
    """"K/N" -> (K, N) with 1 <= K <= N."""
    try:
        k, n = map(int, value.split("/"))
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected K/N, e.g. 1/4, got {value!r}") from None
    if not 1 <= k <= n:
        raise argparse.ArgumentTypeError(f"need 1 <= K <= N, got {value!r}")
    return k, n


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--tool", required=True, choices=TOOLS)
    p.add_argument("--input", help=".csv or .parquet file with DOIs (not needed with --consolidate-only)")
    p.add_argument("--run", help="run name: results go to scripts/data_analysis/data/<RUN>/<tool>.parquet")
    p.add_argument("--output", help="result file instead of the --run default")
    p.add_argument("--doi-column", default="doi")
    p.add_argument("--limit", type=int, help="only the first N DOIs of the input")
    p.add_argument("--shard", type=shard_arg, metavar="K/N",
                   help="only the K-th of N disjoint subsets of the input (K from 1), e.g. one per machine")
    p.add_argument("--workers", type=int, default=8, help="assessments running at the same time")
    p.add_argument("--batch-size", type=int, default=100, help="DOIs per reference check and saved part")
    p.add_argument("--consolidate-only", action="store_true", help="only merge saved parts into the output")
    p.add_argument("--merge", action="store_true",
                   help="afterwards, run merge_results.py on the run (all tools -> data/<RUN>/all_results.csv)")
    args = p.parse_args(argv)
    if not args.consolidate_only and not args.input:
        p.error("--input is required unless --consolidate-only is given")
    if not args.run and (args.merge or not args.output):
        p.error("--run is required (unless --output is given without --merge)")

    tool_cls = TOOLS[args.tool]
    max_workers = getattr(tool_cls, "max_workers", None)
    if max_workers and args.workers > max_workers:
        logger.info("%s handles at most %d request(s) at a time: --workers %d -> %d",
                    tool_cls.name, max_workers, args.workers, max_workers)
        args.workers = max_workers
    shard = f"_shard{args.shard[0]}of{args.shard[1]}" if args.shard else ""
    output = Path(args.output) if args.output else DATA_DIR / args.run / f"{tool_cls.name}{shard}.parquet"
    status = 0
    try:
        # Created before the lock and the DOI scan, so missing credentials fail fast
        tool = None if args.consolidate_only else tool_cls()
        with ResultWriter(output, tool_cls) as writer:
            if tool is not None:
                dois = read_dois(args.input, args.doi_column, args.limit, exclude=writer.done_dois(),
                                 shard=args.shard)
                logger.info("%d DOIs to assess with %s -> %s", len(dois), tool.name, output)
                try:
                    process.run(tool, dois, args.workers, args.batch_size, writer.write_batch)
                except KeyboardInterrupt:
                    logger.warning("interrupted: the current unverified batch is discarded, "
                                   "re-run the same command to continue")
                except process.ReferenceCheckFailed as e:
                    logger.error("stopped: %s. Batches saved so far are kept", e)
                    status = 1
            writer.consolidate()  # also after a stop, so saved batches reach the output
    except (ValueError, RuntimeError) as e:  # bad input/output, missing credentials, lock present
        logger.error("%s", e)
        return 1
    if args.merge:  # after the lock is released; also after a stop, like consolidate
        status = merge_results.main(["--run", args.run]) or status
    return status


if __name__ == "__main__":
    sys.exit(main())
