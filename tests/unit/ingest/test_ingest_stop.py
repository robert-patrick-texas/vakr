"""A stop during a storage outage ends the write retries at once (SVC-003, SVC-T03, STORE-010).

``shut_down`` closes the spool and then stops the ingester (16.4 steps 6 and
7). The ingester used to finish its cycle first: every attempt left, each
one waiting out the busy timeout during an outage, and then the backoff
before it. Now a stop ends the backoff at once, the loop makes no further
attempt, and ``stop`` makes exactly one last attempt. A write already in
flight still finishes, because a database call is never cancelled.

The batch that the stop leaves unstored stays in the spool, unacknowledged,
and the next run stores it once (STORE-010, SPOOL-T04, INGEST-T03).

``shut_down`` also calls ``begin_stop`` when the stop begins (16.4 step 1),
so the loop starts no cycle while the scheduler drains (E.36 decision 11).
``begin_stop`` also ends the loop's wait between cycles at once.
When the last attempt stores a batch that failed before, ``stop`` makes one
more attempt, with the records spooled after that batch.

Dependencies:
    pytest; vakr.ingest; tests.unit.ingest.spool_testkit.

Example:
    $ uv run pytest tests/unit/ingest/test_ingest_stop.py
"""

import asyncio
import threading
from collections.abc import Sequence
from pathlib import Path

import pytest

from tests.unit.ingest.spool_testkit import (
    COLLECTOR,
    FlakyWriter,
    interface_samples,
    run,
    spool_settings,
)
from vakr.domain.ids import BatchId
from vakr.domain.observations import Observation
from vakr.ingest import Ingester, Spool
from vakr.ingest.state import load_offset
from vakr.ports.telemetry import TelemetryCapabilities, WriteResult

CAPS = TelemetryCapabilities(rollups=False, max_batch_rows=50_000)


class HeldWriter(FlakyWriter):
    """A writer that refuses every batch and holds the first call until the test releases it.

    The held call stands for a write waiting out the busy timeout while a
    stop arrives.

    Attributes:
        entered: Set when the first call starts.
        release: Set by the test to let the first call fail.
    """

    def __init__(self) -> None:
        """Refuse every batch until ``failures`` is reset.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        super().__init__()
        self.failures = 10**6
        self.entered, self.release = threading.Event(), threading.Event()

    def write_batch(self, batch_id: BatchId, observations: Sequence[Observation]) -> WriteResult:
        """Hold the first call, then write or fail as configured.

        Args:
            batch_id: The batch.
            observations: Its observations.

        Returns:
            WriteResult: The memory adapter's result.

        Raises:
            StorageError: While ``failures`` remain.
        """
        if not self.calls:
            self.entered.set()
            self.release.wait(10)
        return super().write_batch(batch_id, observations)


class EndlessSleeps:
    """A backoff sleep that ends only when cancelled, and notes each delay asked for.

    Attributes:
        delays: Seconds asked for, in order.
        started: Set when the first sleep begins.
    """

    def __init__(self) -> None:
        """Start with no sleeps.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        self.delays: list[float] = []
        self.started = asyncio.Event()

    async def __call__(self, seconds: float) -> None:
        """Note the delay and wait until cancelled.

        Args:
            seconds: The delay.

        Returns:
            None

        Raises:
            asyncio.CancelledError: When the ingester's stop ends the sleep.
        """
        self.delays.append(seconds)
        self.started.set()
        await asyncio.Event().wait()


def test_svc003_a_stop_during_a_refused_write_makes_one_last_attempt(tmp_path: Path) -> None:
    """SVC-003, SVC-T03, STORE-010, SPOOL-T04: no retry after a stop; the next run stores once.

    Args:
        tmp_path: Spool root.

    Returns:
        None

    Raises:
        None
    """
    records = interface_samples(3)

    async def first_run(writer: HeldWriter) -> tuple[int, list[float]]:
        """Stop while the loop's first write is in flight and then refused.

        Args:
            writer: The refusing writer.

        Returns:
            tuple: Writes made when the loop ended, and the backoff delays asked for.

        Raises:
            None
        """
        spool = Spool(spool_settings(tmp_path, ingest_interval_s=0.05), COLLECTOR)
        await spool.open()
        await spool.append(records)
        sleeps = EndlessSleeps()
        ingester = Ingester(spool, writer, CAPS, sleep=sleeps)
        await ingester.start()
        await asyncio.to_thread(writer.entered.wait, 10)
        loop_writes: list[int] = []
        assert ingester._task is not None
        ingester._task.add_done_callback(lambda _: loop_writes.append(len(writer.calls)))
        await spool.close()  # 16.4 step 6 comes before the ingester's stop
        stopping = asyncio.create_task(ingester.stop())
        await asyncio.sleep(0)  # stop() has now asked the loop to end
        writer.release.set()
        await asyncio.wait_for(stopping, 10)
        return loop_writes[0], sleeps.delays

    async def second_run(writer: HeldWriter) -> list[int]:
        """Start again with storage writable and ingest everything waiting.

        Args:
            writer: The same writer, now accepting writes.

        Returns:
            list[int]: Records acknowledged by each of two cycles.

        Raises:
            None
        """
        spool = Spool(spool_settings(tmp_path), COLLECTOR)
        await spool.open()
        ingester = Ingester(spool, writer, CAPS)
        await ingester.start(run=False)
        counts = [await ingester.cycle(), await ingester.cycle()]
        await ingester.stop()
        await spool.close()
        return counts

    writer, directory = HeldWriter(), spool_settings(tmp_path).collector_dir(COLLECTOR)
    loop_writes, delays = run(first_run(writer))
    assert loop_writes == 1  # only the write in flight: the loop made no further attempt
    assert len(writer.calls) == 2  # stop() made exactly one last attempt
    assert delays == []  # and waited out no backoff
    assert writer.store.observations == {}
    assert load_offset(directory) is None  # nothing was acknowledged
    writer.failures = 0
    assert run(second_run(writer)) == [3, 0]  # the spool still held the batch
    assert [size for _, size in writer.calls[2:]] == [3]  # written once, by the next run
    assert set(writer.store.observations) == {o.observation_id for o in records}
    offset = load_offset(directory)
    assert offset is not None
    assert offset.seq == 3


def test_svc003_a_stop_ends_the_backoff_at_once(tmp_path: Path) -> None:
    """SVC-003, SVC-T03: a stop during the backoff sleep ends it; stop() makes one last attempt.

    The fake sleep never ends by itself, so a stop that waited it out
    would time out here.

    Args:
        tmp_path: Spool root.

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> tuple[int, list[float], int]:
        """Stop while the ingester backs off after a refused write.

        Args:
            None

        Returns:
            tuple: Writes before and after the stop, and the delays asked for.

        Raises:
            None
        """
        spool = Spool(spool_settings(tmp_path, ingest_interval_s=0.05), COLLECTOR)
        await spool.open()
        await spool.append(interface_samples(3))
        writer, sleeps = FlakyWriter(), EndlessSleeps()
        writer.failures = 10**6
        ingester = Ingester(spool, writer, CAPS, sleep=sleeps, jitter=lambda: 0.5)
        await ingester.start()
        await asyncio.wait_for(sleeps.started.wait(), 10)
        before = len(writer.calls)
        await spool.close()
        await asyncio.wait_for(ingester.stop(), 10)
        return before, sleeps.delays, len(writer.calls)

    before, delays, after = run(scenario())
    assert (before, delays) == (1, [1.0])  # one refused write, then the first backoff
    assert after == 2  # the backoff ended at once, and stop() made one last attempt


def test_svc003_a_stop_ends_the_idle_wait_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SVC-003, SVC-T03: a stop while the loop waits for records or its interval ends that wait.

    The wait never ends by itself here, so a stop that waited it out would
    time out. The loop used to look for a stop every 0.5 s instead.

    Args:
        tmp_path: Spool root.
        monkeypatch: Makes the spool's wait for durable records endless.

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> list[int]:
        """Stop while the loop waits, with records spooled during the wait.

        Args:
            None

        Returns:
            list[int]: The size of each write.

        Raises:
            None
        """
        spool = Spool(spool_settings(tmp_path), COLLECTOR)
        await spool.open()
        waits, writer = EndlessSleeps(), FlakyWriter()
        monkeypatch.setattr(spool, "wait_durable", waits)
        ingester = Ingester(spool, writer, CAPS)
        await ingester.start()
        await asyncio.wait_for(waits.started.wait(), 10)
        await spool.append(interface_samples(3))
        await spool.close()
        await asyncio.wait_for(ingester.stop(), 10)
        return [size for _, size in writer.calls]

    assert run(scenario()) == [3]  # no cycle ran during the wait; stop() wrote every record


def test_svc_t08_begin_stop_starts_no_cycle_and_stop_still_writes_last(tmp_path: Path) -> None:
    """SVC-T08, SVC-003, STORE-010: after ``begin_stop`` no cycle starts; ``stop`` writes all.

    ``shut_down`` calls ``begin_stop`` when the stop begins (16.4 step 1) and
    ``stop`` once the spool is closed (16.4 step 7), so nothing spooled
    between the two is left out of the last write (E.36 decision 11).

    Args:
        tmp_path: Spool root.

    Returns:
        None

    Raises:
        None
    """
    records, writer = interface_samples(3), FlakyWriter()

    async def scenario() -> int:
        """Begin the stop, spool records over several ingest intervals, then stop.

        Args:
            None

        Returns:
            int: Writes made before ``stop``.

        Raises:
            None
        """
        spool = Spool(spool_settings(tmp_path, ingest_interval_s=0.05), COLLECTOR)
        await spool.open()
        ingester = Ingester(spool, writer, CAPS)
        await ingester.start()
        ingester.begin_stop()
        await spool.append(records)
        await asyncio.sleep(0.3)  # six ingest intervals: a running loop would have written
        before = len(writer.calls)
        await spool.close()
        await asyncio.wait_for(ingester.stop(), 10)
        return before

    assert run(scenario()) == 0  # the loop started no cycle after begin_stop
    assert [size for _, size in writer.calls] == [3]  # stop() wrote every record, once
    assert set(writer.store.observations) == {o.observation_id for o in records}


def test_svc_t08_the_last_write_also_stores_what_came_after_a_failed_batch(tmp_path: Path) -> None:
    """SVC-T08, SVC-003, STORE-010, STORE-014: the last write retries a failed batch, then the rest.

    The write in flight when a stop begins can fail once and leave its batch
    pending. The last write used to try only that batch. Records spooled
    during the drain, the stop's own health report among them, then waited
    for the next start, even when the store took writes again (E.36
    decision 11).

    Args:
        tmp_path: Spool root.

    Returns:
        None

    Raises:
        None
    """
    first, later = interface_samples(3), interface_samples(2)
    writer = FlakyWriter()
    writer.failures = 1  # the write in flight fails once; then the store takes writes

    async def scenario() -> int:
        """Spool, begin the stop, fail one write, spool more, close the spool, and stop.

        Args:
            None

        Returns:
            int: What the failed cycle acknowledged.

        Raises:
            None
        """
        spool = Spool(spool_settings(tmp_path), COLLECTOR)
        await spool.open()
        ingester = Ingester(spool, writer, CAPS)
        await ingester.start(run=False)
        await spool.append(first)
        ingester.begin_stop()
        acknowledged = await ingester.cycle()  # one attempt: no retry once a stop began
        await spool.append(later)  # spooled during the drain
        await spool.close()
        await asyncio.wait_for(ingester.stop(), 10)
        return acknowledged

    assert run(scenario()) == 0
    assert [size for _, size in writer.calls] == [3, 3, 2]  # failed, retried, then the rest
    assert set(writer.store.observations) == {o.observation_id for o in first + later}
