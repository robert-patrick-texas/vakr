"""Results that come after the rollup of their quarter-hour (E.60 #24, RET-004, RET-009, MPOS-004).

A node rolls up its own results and those of the other position. After a long break
of the link the other position's come hours or days late. Each of them still counts
in the 15-minute summaries, and so in the usual latency.

Dependencies:
    pytest; the SQLite telemetry adapter; vakr.app.collector.rollup_job, usual_job.

Example:
    $ uv run pytest tests/integration/rollups/test_late_results.py
"""

from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests.contract import contract_samples as s
from tests.integration.rollups.rollup_lab import Fleet
from tests.unit.adapters.sqlite.telemetry.telemetry_testkit import T0, open_store
from vakr.adapters.sqlite.telemetry import SqliteTelemetry
from vakr.app.collector.rollup_job import RollupJob
from vakr.app.collector.rollup_settings import RollupSettings, log_pass
from vakr.app.collector.usual_job import UsualJob
from vakr.domain.ids import BatchId, CollectorId, new_id
from vakr.domain.observations import Observation
from vakr.domain.rollups import RollupBucket
from vakr.domain.series import Metric, TimeWindow

HOUR, DAY, BUCKET = timedelta(hours=1), timedelta(days=1), timedelta(minutes=15)
SETTLED = timedelta(minutes=11)


@pytest.fixture
def backend(tmp_path: Path) -> Iterator[SqliteTelemetry]:
    """Open a fresh telemetry backend.

    Args:
        tmp_path: Directory for the file.

    Yields:
        SqliteTelemetry: The backend.

    Returns:
        Iterator[SqliteTelemetry]: The backend, once.

    Raises:
        None
    """
    store = open_store(tmp_path)
    yield SqliteTelemetry(store)
    store.close()


def positions() -> tuple[Fleet, Fleet]:
    """Make one device that two collectors poll.

    Args:
        None

    Returns:
        tuple[Fleet, Fleet]: East and west, with the same device and interface.

    Raises:
        None
    """
    east = Fleet(devices=1, interfaces=1)
    west = Fleet(devices=1, interfaces=1, collector=new_id(CollectorId))
    west.device_ids, west.interface_ids = east.device_ids, east.interface_ids
    return east, west


def delays(backend: SqliteTelemetry, fleet: Fleet, days: int = 1) -> list[RollupBucket]:
    """Read the delay buckets of a fleet's device from ``T0`` on.

    Args:
        backend: The backend.
        fleet: The fleet.
        days: How long.

    Returns:
        list[RollupBucket]: The buckets, oldest first.

    Raises:
        None
    """
    window = TimeWindow(T0, T0 + days * DAY)
    return list(backend.rollups.read(fleet.device_ids[0], fleet.collector, Metric.RTT_MEDIAN_US,
                                     window, limit=1_200))  # fmt: skip


def test_e60_24_what_the_other_position_sends_late_counts_as_usual(
    backend: SqliteTelemetry,
) -> None:
    """E.60 #24, #2, MPOS-004: 4 days, 2 of them late; the usual figure of each collector is known.

    Args:
        backend: The backend.

    Returns:
        None

    Raises:
        None
    """
    east, west = positions()
    job, usual, now = RollupJob(backend.rollup_source, backend.rollups), UsualJob(backend.usual), \
        T0 + 4 * DAY + SETTLED  # fmt: skip
    east.write(backend, east.observations(T0, 4 * 288, 300))
    west.write(backend, west.observations(T0, 2 * 288, 300))
    assert job.run_pass(now).frontier == T0 + 4 * DAY
    usual.run(now)
    device = west.device_ids[0]
    assert backend.usual.figures(west.collector, [device])[device].delay_us is None
    before = delays(backend, east, 4)
    west.write(backend, west.observations(T0 + 2 * DAY, 2 * 288, 300))  # the link is back
    report = job.run_pass(now + HOUR)
    assert (report.late, report.stopped) == (192, "caught_up")
    usual.run(now + HOUR)
    figure = backend.usual.figures(west.collector, [device])[device]
    assert (figure.steps, figure.delay_us) == (384, 1_000.0)
    assert delays(backend, east, 4) == before  # east's own summaries stay as they are
    assert {b.sample_count for b in delays(backend, west, 4)} == {3}
    assert job.run_pass(now + HOUR).late == 0  # done once


def test_e60_24_late_results_wait_for_the_frontier_and_for_the_bounds(
    backend: SqliteTelemetry, caplog: pytest.LogCaptureFixture
) -> None:
    """E.60 #24, E.10: the newest complete quarter-hours first; then the oldest late ones, bounded.

    Args:
        backend: The backend.
        caplog: The log.

    Returns:
        None

    Raises:
        None
    """
    east, west = positions()
    small = RollupSettings(max_buckets=10)
    job = RollupJob(backend.rollup_source, backend.rollups, small)
    east.write(backend, east.observations(T0, 48, 300))  # 16 quarter-hours
    now = T0 + 4 * HOUR + SETTLED
    assert job.run_pass(now).frontier == T0 + 10 * BUCKET
    west.write(backend, west.observations(T0, 48, 300))
    second = job.run_pass(now)  # 6 new quarter-hours, with west's results; 4 late ones
    assert (second.frontier, second.buckets, second.late) == (T0 + 4 * HOUR, 10, 4)
    assert [b.bucket_start for b in delays(backend, west)] == [
        T0 + n * BUCKET for n in (0, 1, 2, 3, 10, 11, 12, 13, 14, 15)]  # fmt: skip
    ticks = iter([0.0, 1.0, 2.0, 200.0])
    slow = RollupJob(backend.rollup_source, backend.rollups, small,
                     monotonic=lambda: next(ticks))  # fmt: skip
    assert slow.run_pass(now).late == 2  # the time budget ends it
    last = job.run_pass(now)
    assert (last.late, len(delays(backend, west))) == (4, 16)
    with caplog.at_level("INFO"):
        log_pass(last)
    assert "telemetry.rollups_late" in [getattr(r, "event_id", None) for r in caplog.records]


def test_e60_24_results_that_come_during_a_rollup_are_not_lost(backend: SqliteTelemetry) -> None:
    """E.60 #24: a quarter-hour that got more while it was rolled up is taken again.

    Args:
        backend: The backend.

    Returns:
        None

    Raises:
        None
    """
    east, west = positions()
    east.write(backend, east.observations(T0, 3, 300))
    late: list[Observation] = list(west.observations(T0, 3, 300))

    class Interrupted:
        """A rollup source; west's results are stored just after a pass read the pings."""

        def __getattr__(self, name: str) -> object:
            """Delegate, and store west's results at the first read of the samples.

            Args:
                name: The method.

            Returns:
                object: The real method.

            Raises:
                AttributeError: For an unknown name.
            """
            if name == "interface_samples" and late:
                rows = [late.pop() for _ in range(len(late))]
                backend.writer.write_batch(new_id(BatchId), rows)
            return getattr(backend.rollup_source, name)

    now = T0 + BUCKET + SETTLED
    job = RollupJob(Interrupted(), backend.rollups)  # ty: ignore[invalid-argument-type]
    assert job.run_pass(now).late == 1  # in the same pass, once the frontier had caught up
    assert [b.sample_count for b in delays(backend, west)] == [3]
    assert job.run_pass(now).late == 0


def test_e60_24_a_bucket_behind_the_native_horizon_is_left_alone(backend: SqliteTelemetry) -> None:
    """E.60 #24, ROLL-T04: its single results are partly gone, so a rollup would lose some.

    Args:
        backend: The backend.

    Returns:
        None

    Raises:
        None
    """
    east, _ = positions()
    east.write(backend, east.observations(T0, 48, 300))
    job, now = RollupJob(backend.rollup_source, backend.rollups), T0 + 4 * HOUR + SETTLED
    job.run_pass(now)
    kept = delays(backend, east)
    device = east.device_ids[0]

    def late_ping(at: datetime) -> None:
        """Store one more ping of a quarter-hour that was rolled up.

        Args:
            at: Its time.

        Returns:
            None

        Raises:
            None
        """
        backend.writer.write_batch(new_id(BatchId), [s.icmp(device, east.collector, at)])

    late_ping(T0 + timedelta(minutes=2))
    late_ping(T0 + 3 * HOUR + timedelta(minutes=2))
    backend.retention.apply(T0 + 2 * HOUR + backend.retention.policy.native)
    assert job.run_pass(now).late == 1
    counts = [b.sample_count for b in delays(backend, east)]
    assert counts == [4 if n == 12 else b.sample_count for n, b in enumerate(kept)]
