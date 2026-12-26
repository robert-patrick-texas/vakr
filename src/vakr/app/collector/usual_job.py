"""The usual latency of each device, worked out after each rollup pass (E.60 #9, 12.6).

The figure is the median of 14 days of rollups, 1,344 rows for each device and
collector, so a page reads a stored one. This job keeps the stored figures
current. It runs each hour from ``TelemetryUpkeep``, in its worker thread, right
after the rollup job that writes the newest steps (``HourlyJobs``). A pass takes
the figures that are older than ``REFRESH_AGE``, the oldest first, and starts no
more work after ``PASS_BUDGET_S``. What is left is first in line an hour later.

A figure is derived from the rollups alone. When this job fails, the pages go on
with the last figures, and with a new database they say "not known yet".

Dependencies:
    vakr.ports.telemetry.usual: The store's side of the work.
    vakr.app.collector.rollup_job: The job before it.

Safety:
    Synchronous: called from a worker thread. It holds the write lock only to store the
    figures of at most ``BATCH`` devices at a time.

Example:
    >>> BATCH, int(PASS_BUDGET_S)
    (100, 30)
"""

import logging
import time
from collections.abc import Callable
from datetime import datetime, timedelta

from vakr.app.collector.build import CollectorParts
from vakr.app.collector.maintenance import RollupHook
from vakr.app.collector.rollup_job import collector_job
from vakr.domain.plurals import counted
from vakr.ingest import Ingester
from vakr.ports.clock import Clock
from vakr.ports.telemetry.usual import UsualLatency

_LOG = logging.getLogger(__name__)

REFRESH_AGE = timedelta(minutes=30)
"""A figure older than this is due: each hourly pass takes every one of them (E.60)."""
PASS_BUDGET_S = 30.0
"""Seconds of work one pass starts batches within (E.60)."""
BATCH = 100
"""Devices at a collector that one read transaction covers (E.60)."""


class UsualJob:
    """Works out the usual figures that are due; a ``RollupHook`` of its own.

    Attributes:
        last: How many figures the most recent pass worked out, for diagnostics.
    """

    def __init__(self, usual: UsualLatency, *, monotonic: Callable[[], float] = time.monotonic,
                 budget_s: float = PASS_BUDGET_S) -> None:  # fmt: skip
        """Bind the job.

        Args:
            usual: The store's port.
            monotonic: The clock of the budget.
            budget_s: Seconds within which a pass starts batches.

        Returns:
            None

        Raises:
            None
        """
        self._usual, self._monotonic, self._budget = usual, monotonic, budget_s
        self.last = 0

    def run(self, now: datetime) -> int:
        """Work out the figures that are due, within the budget.

        Args:
            now: Reference time (UTC).

        Returns:
            int: Figures worked out.

        Raises:
            StorageError: If the telemetry database is unavailable.
        """
        deadline, done = self._monotonic() + self._budget, 0
        while True:
            count = self._usual.refresh(now, older_than=now - REFRESH_AGE, limit=BATCH)
            done += count
            if count < BATCH:
                break
            if self._monotonic() >= deadline:
                _LOG.info(
                    "worked out the usual latency of %s and stopped at the time "
                    "budget; the next hourly pass takes the rest",
                    counted(done, "device"),
                    extra={"event_id": "telemetry.usual_behind"},
                )
                break
        self.last = done
        _LOG.debug(
            "usual latency: %s", counted(done, "figure"), extra={"event_id": "telemetry.usual"}
        )
        return done


class HourlyJobs:
    """The rollup job, then the usual figures, as the one hourly ``RollupHook``.

    Attributes:
        rollups: The rollup job.
        usual: The job of the usual figures.
    """

    def __init__(self, rollups: RollupHook, usual: UsualJob) -> None:
        """Bind the two jobs.

        Args:
            rollups: The first one.
            usual: The second one; it does not run when the first one fails.

        Returns:
            None

        Raises:
            None
        """
        self.rollups, self.usual = rollups, usual

    def run(self, now: datetime) -> int:
        """Run both jobs.

        Args:
            now: Reference time (UTC).

        Returns:
            int: Buckets written by the rollup job.

        Raises:
            StorageError: If the telemetry database is unavailable.
        """
        written = self.rollups.run(now)
        self.usual.run(now)
        return written


def hourly_jobs(parts: CollectorParts, clock: Clock, ingester: Ingester) -> HourlyJobs:
    """Build the collector's hourly jobs over its telemetry store.

    Args:
        parts: What the preflight opened.
        clock: Time source of the budgets.
        ingester: Tells what the spool still holds, for the rollup job.

    Returns:
        HourlyJobs: The jobs.

    Raises:
        None
    """
    return HourlyJobs(collector_job(parts, clock, ingester),
                      UsualJob(parts.telemetry.usual, monotonic=clock.monotonic))  # fmt: skip
