"""Process stage: assess DOIs in parallel batches. Every batch also re-assesses the tool's reference
DOI, and its rows are handed on only if the reference still scores like the baseline. F-UJI reports
rate limiting by remote servers as lower scores, not errors, so this is the only way to see it."""

import logging
import time
from concurrent.futures import ThreadPoolExecutor, wait as wait_futures
from datetime import timedelta

logger = logging.getLogger(__name__)

HEARTBEAT = 30  # seconds between progress lines while a batch runs
RECHECK_WAIT = 60  # seconds between reference re-checks after a failed batch
MAX_RECHECKS = 10  # give up when the reference hasn't recovered after this many re-checks
MAX_BATCH_ATTEMPTS = 3  # give up when the same batch fails its reference check this often


class ReferenceCheckFailed(RuntimeError):
    pass


def assess_one(tool, doi):
    """One row for `doi`; any failure becomes an error row instead of an exception."""
    try:
        return tool.to_row(doi, tool.assess(doi))
    except Exception as e:
        return {"doi": doi, f"{tool.name}_error": f"{type(e).__name__}: {e}"}


def _reference_value(row, tool):
    if row.get(f"{tool.name}_error"):
        return None
    if isinstance(tool.check_column, list):
        return tuple(row.get(c) for c in tool.check_column)
    return row.get(tool.check_column)


def _run_batch(tool, batch, workers, on_tick=lambda finished: None):
    """Rows of `batch` and the reference value measured while the batch's last DOIs run.
    Calls on_tick(DOIs of the batch finished so far) every HEARTBEAT seconds."""
    pool = ThreadPoolExecutor(max_workers=workers)
    try:
        futures = [pool.submit(assess_one, tool, doi) for doi in batch]
        # Submitted last, so it runs under the batch's load. If the reference DOI is in the batch,
        # its own row is used: F-UJI mixes the logs of two simultaneous requests for one DOI
        if tool.reference_doi not in batch:
            futures.append(pool.submit(assess_one, tool, tool.reference_doi))
        pending = set(futures)
        while pending:  # waiting with a timeout also lets Ctrl+C through within HEARTBEAT
            _, pending = wait_futures(pending, timeout=HEARTBEAT)
            if pending:
                on_tick(sum(f.done() for f in futures[:len(batch)]))
        rows = [f.result() for f in futures]
        reference = next(r for r in reversed(rows) if r["doi"] == tool.reference_doi)
        if tool.reference_doi not in batch:
            rows.pop()
        return rows, _reference_value(reference, tool)
    finally:
        # On Ctrl+C don't start queued DOIs; running requests finish in their threads
        pool.shutdown(wait=False, cancel_futures=True)


def _wait_for_recovery(tool, baseline, wait):
    for attempt in range(1, MAX_RECHECKS + 1):
        time.sleep(wait)
        value = _reference_value(assess_one(tool, tool.reference_doi), tool)
        logger.info("reference re-check %d/%d: %s (baseline %s)", attempt, MAX_RECHECKS, value, baseline)
        if value == baseline:
            return
    raise ReferenceCheckFailed(f"{tool.reference_doi} did not return to {baseline} after {MAX_RECHECKS} re-checks")


def run(tool, dois, workers, batch_size, on_batch, wait=RECHECK_WAIT):
    """Assess `dois`, calling on_batch(rows) for each batch whose reference check passed."""
    baseline_row = assess_one(tool, tool.reference_doi)
    baseline = _reference_value(baseline_row, tool)
    if baseline is None:
        raise ReferenceCheckFailed(f"baseline assessment of {tool.reference_doi} failed: "
                                   f"{baseline_row.get(f'{tool.name}_error') or f'no {tool.check_column}'}")
    logger.info("baseline %s of %s = %s", tool.check_column, tool.reference_doi, baseline)

    start, done, errors = time.monotonic(), 0, 0
    max_workers = workers
    n_batches = -(-len(dois) // batch_size)

    def log_progress(batch_no, finished_in_batch):
        # Saved DOIs plus those finished in the running batch; the rate covers this run only
        n = done + finished_in_batch
        rate = n / max(time.monotonic() - start, 1e-9) * 60
        eta = timedelta(seconds=round((len(dois) - n) / rate * 60)) if rate else "unknown"
        logger.info("batch %d/%d | %d/%d DOIs (%.2f%%), %d errors | %.1f DOIs/min | ETA %s",
                    batch_no, n_batches, n, len(dois), n / max(len(dois), 1) * 100, errors, rate, eta)

    for batch_no, i in enumerate(range(0, len(dois), batch_size), 1):
        batch = dois[i:i + batch_size]
        for attempt in range(1, MAX_BATCH_ATTEMPTS + 1):
            rows, value = _run_batch(tool, batch, workers, lambda f: log_progress(batch_no, f))
            if value == baseline:
                break
            # Halve on throttling, double back after each clean batch: the run settles near the
            # load the remote servers accept instead of staying at 1 worker for good
            workers = max(1, workers // 2)
            logger.warning("reference %s = %s, baseline %s: discarding batch of %d (attempt %d/%d), "
                           "continuing with %d worker(s)", tool.reference_doi, value, baseline, len(batch),
                           attempt, MAX_BATCH_ATTEMPTS, workers)
            _wait_for_recovery(tool, baseline, wait)
        else:
            raise ReferenceCheckFailed(f"batch starting at {batch[0]} failed its reference check "
                                       f"{MAX_BATCH_ATTEMPTS} times")
        on_batch(rows)
        if workers < max_workers:
            workers = min(max_workers, workers * 2)
            logger.info("batch passed its reference check: %d worker(s)", workers)
        done += len(rows)
        errors += sum(1 for r in rows if r.get(f"{tool.name}_error"))
        log_progress(batch_no, 0)
