"""Batched, idempotent ingestion from the spool into the telemetry store (STORE-009/010/011).

The ingester is the spool's only consumer (6.2). Every ``spool.ingest_interval``
(10 s, E.21), or as soon as ``max_rows`` records are waiting, it reads
committed records in order, decodes them, and calls
``ObservationWriter.write_batch``. Only after that returns, which the port
promises means the backend accepted the batch durably (STORE-010), does it
advance the consumer offset, by whole batches (E.8), and delete segments
whose records are all stored. A crash in between replays the batch on the
next start, and the backend skips what it already has (STORE-009).

When the backend fails, the batch stays in memory and in the spool, and the write
is retried with capped exponential backoff and jitter (at most ``WRITE_ATTEMPTS``
per cycle). ``status.json`` names the error before each backoff, and at the cycle's end (E.50).
``begin_stop`` ends the retries, any backoff and any idle wait at once; ``stop`` then
makes the last write, with one attempt for each of at most two batches. Polling is
unaffected while the spool has room (STORE-014); storage trouble is never target-down.

Dependencies:
    asyncio, random: Scheduling, worker threads, and backoff jitter.
    vakr.ports.telemetry: ``ObservationWriter`` and its capabilities.
    vakr.ingest: The spool, reader, ingestion steps, and status.

Safety:
    Disk and database calls run in worker threads; the event loop only
    schedules them.

Example:
    >>> WRITE_ATTEMPTS
    5
"""

import asyncio
import logging
import random
from collections.abc import Awaitable, Callable

from vakr.domain.errors import ValidationError
from vakr.domain.timestamps import to_epoch_us
from vakr.ingest.batching import DecodedBatch
from vakr.ingest.errors import SpoolClosedError
from vakr.ingest.ingest_steps import (
    IngestStatus,
    acknowledge_step,
    backoff_s,
    read_step,
    set_aside_step,
)
from vakr.ingest.reader import SpoolReader
from vakr.ingest.spool import Spool
from vakr.ingest.status import SpoolHealth, publish_status, spool_health
from vakr.ports.telemetry import ObservationWriter, TelemetryCapabilities

WRITE_ATTEMPTS = 5
"""Write attempts per cycle (E.24); a failed batch is kept and retried next cycle."""

_LOG = logging.getLogger(__name__)


class Ingester:
    """Moves one spool's records into the telemetry store. Use from one event loop.

    Attributes:
        spool: The open spool.
        max_rows: Most observations per write: the smaller of
            ``spool.ingest_max_rows`` and ``capabilities.max_batch_rows``.
        status: Counters, last error, and acknowledged position.
    """

    def __init__(
        self, spool: Spool, writer: ObservationWriter, capabilities: TelemetryCapabilities, *,
        sleep: Callable[[float], Awaitable[None]] | None = None,
        jitter: Callable[[], float] = random.random,
    ) -> None:  # fmt: skip
        """Bind the ingester; ``start`` positions it after the consumer offset.

        Args:
            spool: An open spool.
            writer: The telemetry backend's batch writer.
            capabilities: The backend's capabilities (``max_batch_rows``).
            sleep: Backoff sleep; ``asyncio.sleep`` by default.
            jitter: Source of numbers from 0 to 1 for backoff jitter.

        Returns:
            None

        Raises:
            None
        """
        self.spool, self._writer = spool, writer
        self.max_rows = min(spool.settings.ingest_max_rows, capabilities.max_batch_rows)
        self.status = IngestStatus()
        self._sleep, self._jitter = sleep or asyncio.sleep, jitter
        self._reader: SpoolReader | None = None
        self._pending: DecodedBatch | None = None
        self._task: asyncio.Task[None] | None = None
        self._nap: asyncio.Future[None] | None = None  # the backoff or idle wait a stop ends
        self._cycling = asyncio.Lock()
        self._stopping = False
        self._now_us = lambda: to_epoch_us(spool.clock.now_utc())  # epoch microseconds (UTC)

    async def start(self, *, run: bool = True, after: asyncio.Future[None] | None = None) -> None:
        """Position after the durable offset, free stored segments, and start the loop.

        Args:
            run: Start the background loop; ``False`` lets tests call ``cycle``.
            after: What the loop's first cycle waits for; a stop ends the wait, and not that.

        Returns:
            None

        Raises:
            SpoolClosedError: If the spool is not open.
        """
        spool = self.spool
        if spool.incidents is None or spool.recovery is None:
            raise SpoolClosedError("open the spool before starting ingestion")
        reader = SpoolReader(spool, spool.incidents, self._now_us)
        offset = spool.recovery.offset
        await asyncio.to_thread(reader.start, None if offset is None else offset.seq)
        self.status.acked_seq = reader.next_seq - 1
        await asyncio.to_thread(reader.release, self.status.acked_seq)
        self._reader = reader
        if run:
            self._task = asyncio.create_task(self._run(reader, after), name="vakr-ingest")

    def begin_stop(self) -> None:
        """Start no new write cycle, and end any backoff or idle wait at once (16.4 step 1).

        A write already in flight finishes: it is never cancelled. ``stop``
        makes the last write.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        self._stopping = True
        if self._nap is not None:
            self._nap.cancel()

    async def stop(self) -> None:
        """Stop the loop, make the last write (16.4 step 7), and close.

        Close the spool first (16.4 step 6), so the last write sees everything.
        A batch whose write failed before the stop goes first. If it is stored,
        one batch of the records after it follows. Each gets one attempt.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        self.begin_stop()
        if self._task is not None:
            await self._task
        if self._reader is not None:
            retry = self._pending is not None
            await self.cycle(attempts=1)
            if retry and self._pending is None:  # what the drain spooled after it
                await self.cycle(attempts=1)
            self._reader.close()

    def health(self) -> SpoolHealth:
        """Current spool and ingestion health.

        Args:
            None

        Returns:
            SpoolHealth: The snapshot.

        Raises:
            None
        """
        return spool_health(self.spool, self.status, self._now_us())

    async def cycle(self, attempts: int = WRITE_ATTEMPTS) -> int:
        """Read, write, and acknowledge one batch.

        Args:
            attempts: Write attempts before giving up until the next cycle.

        Returns:
            int: Records acknowledged or set aside (0 if none, or on failure).

        Raises:
            SpoolClosedError: If ``start`` was not called.
        """
        reader = self._reader
        if reader is None:
            raise SpoolClosedError("start ingestion before running a cycle")
        async with self._cycling:  # one consumer: cycles never overlap (6.2)
            if self._pending is None:
                self._pending = await asyncio.to_thread(read_step, reader, self.max_rows)
            batch = self._pending
            done = batch is None or await self._write(batch, attempts)
            if batch is not None and done:
                await asyncio.to_thread(acknowledge_step, self.spool, reader, self.status,
                                        self._pending or batch, self._now_us())  # fmt: skip
                self._pending = None
            elif batch is not None:
                self.status.oldest_unacked_us = batch.oldest_append_us
            await asyncio.to_thread(publish_status, self.spool, self.health())
        return len(batch.frames) if batch is not None and done else 0

    async def _run(self, reader: SpoolReader, after: asyncio.Future[None] | None) -> None:
        """Flush on the interval, or at once while ``max_rows`` records wait.

        A backlog is therefore written in full batches back to back, while a
        steady trickle is still batched by the interval (STORE-003).

        Args:
            reader: The started reader, to count the records waiting.
            after: What the first cycle waits for, if anything.

        Returns:
            None

        Raises:
            None
        """
        spool = self.spool
        if after is not None and not self._stopping:
            self._nap = asyncio.shield(after)  # begin_stop cancels the shield alone
            await asyncio.wait([self._nap])
        while not self._stopping:
            deadline = spool.clock.monotonic() + spool.settings.ingest_interval_s
            while not self._stopping and reader.waiting < self.max_rows:
                remaining = deadline - spool.clock.monotonic()
                if remaining <= 0:
                    break
                # Eager start: the wait clears its event now, so a notice after the check wakes it.
                self._nap = asyncio.create_task(spool.wait_durable(remaining), eager_start=True)
                await asyncio.wait([self._nap])  # begin_stop cancels it, so a stop never waits
            if not self._stopping:
                await self.cycle()

    async def _write(self, batch: DecodedBatch, attempts: int) -> bool:
        """Write a batch with bounded, backed-off retries.

        Args:
            batch: The decoded batch.
            attempts: Most attempts.

        Returns:
            bool: ``True`` once the backend accepted (or definitively rejected,
            and the batch was quarantined); ``False`` to retry next cycle, or
            in the next run after a stop.

        Raises:
            None
        """
        if not batch.observations:
            return True
        for attempt in range(1, attempts + 1):
            try:
                result = await asyncio.to_thread(
                    self._writer.write_batch, batch.batch_id, batch.observations
                )
            except ValidationError as exc:  # no retry can fix a batch the backend calls invalid
                self._pending = await asyncio.to_thread(
                    set_aside_step, self.spool, self.status, batch,
                    f"rejected by storage: {exc}", self._now_us(),
                )  # fmt: skip
                return True
            # The port promises StorageError, but no failure may stop ingestion
            # or lose the batch, so anything else is retried the same way.
            except Exception as exc:  # noqa: BLE001
                text = self.status.failed(exc, self._now_us())
                _LOG.warning("telemetry write failed (attempt %d); observations stay in the "
                             "spool: %s", attempt, text,
                             extra={"event_id": "ingest.write_failed"})  # fmt: skip
                if attempt == attempts or self._stopping:
                    return False  # no retry after a stop: stop() makes the last attempt (16.4)
                await asyncio.to_thread(publish_status, self.spool, self.health())  # cycle() after
                self._nap = asyncio.ensure_future(self._sleep(backoff_s(attempt, self._jitter())))
                await asyncio.wait([self._nap])  # stop() cancels the nap, so no stop waits it out
                if self._stopping:
                    return False
                continue
            self.status.succeeded(result)
            return True
        return False
