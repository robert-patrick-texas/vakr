"""The job of the usual latency: due figures, its time budget, and its place in the hour (E.60 #9).

Dependencies:
    pytest; the memory telemetry store.

Example:
    $ uv run pytest tests/unit/app/collector/test_usual_job.py
"""

from datetime import datetime, timedelta

import pytest

from tests.contract import contract_samples as s
from tests.contract.contract_usual import pings
from vakr.adapters.memory import MemoryTelemetryStore
from vakr.adapters.memory.telemetry import MemoryTelemetry
from vakr.app.collector.usual_job import BATCH, REFRESH_AGE, HourlyJobs, UsualJob
from vakr.domain.errors import StorageError
from vakr.domain.ids import CollectorId, DeviceId, new_id

NOW = s.T0 + timedelta(days=10)


def filled(devices: int) -> tuple[MemoryTelemetry, CollectorId, list[DeviceId]]:
    """Build a store with one step of pings for each device.

    Args:
        devices: How many.

    Returns:
        tuple: The backend, the collector, and the devices.

    Raises:
        None
    """
    backend, col = MemoryTelemetry(MemoryTelemetryStore()), new_id(CollectorId)
    ids = [new_id(DeviceId) for _ in range(devices)]
    at = NOW - timedelta(hours=2)
    backend.rollups.write([b for d in ids for b in pings(d, col, 5_000.0, 100.0, at, 1)])
    return backend, col, ids


def test_e60_9_a_pass_takes_every_figure_that_is_due() -> None:
    """E.60 #9: more devices than one batch in one pass; an hour later all of them again.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    backend, col, ids = filled(BATCH + 5)
    job = UsualJob(backend.usual)
    assert (job.run(NOW), job.last) == (BATCH + 5, BATCH + 5)
    assert len(backend.usual.figures(col, ids)) == BATCH + 5
    assert job.run(NOW + REFRESH_AGE) == 0
    assert job.run(NOW + timedelta(hours=1)) == BATCH + 5


def test_e60_9_a_pass_stops_at_its_budget_and_the_next_one_goes_on(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """E.60 #9: no new batch after the budget; what is left comes first in the next pass.

    Args:
        caplog: Captured log records.

    Returns:
        None

    Raises:
        None
    """
    backend, col, ids = filled(BATCH + 5)
    ticks = iter((0.0, 31.0))
    with caplog.at_level("INFO"):
        assert UsualJob(backend.usual, monotonic=lambda: next(ticks)).run(NOW) == BATCH
    assert [getattr(r, "event_id", "") for r in caplog.records] == ["telemetry.usual_behind"]
    assert len(backend.usual.figures(col, ids)) == BATCH
    assert UsualJob(backend.usual).run(NOW + timedelta(minutes=1)) == 5


def test_e60_9_the_figures_follow_the_rollups_in_the_hourly_pass() -> None:
    """E.60 #9, ROLL-T04: rollups first; when they fail, the figures wait for the next hour.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    backend, _, _ = filled(1)
    order: list[str] = []

    class Rollups:
        """A rollup job that notes its call, and may fail."""

        fails = False

        def run(self, now: datetime) -> int:
            """Note the call.

            Args:
                now: Reference time.

            Returns:
                int: Buckets written.

            Raises:
                StorageError: When told to.
            """
            order.append(f"rollups {now:%H:%M}")
            if self.fails:
                raise StorageError("busy", retryable=True)
            return 7

    rollups, usual = Rollups(), UsualJob(backend.usual)
    jobs = HourlyJobs(rollups, usual)
    assert (jobs.run(NOW), usual.last, order) == (7, 1, ["rollups 00:00"])
    rollups.fails, usual.last = True, 0
    with pytest.raises(StorageError):
        jobs.run(NOW + timedelta(hours=1))
    assert usual.last == 0
