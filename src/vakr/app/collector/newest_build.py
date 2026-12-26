"""The build of the newest sample of each port, at each start of the collector (E.69).

``port_newest`` in the telemetry holds one small row for each port and collector, so a list of the
whole network does not look through 30 day tables. The writer keeps the rows right with every
batch. An older release does not, so the collector makes all of them again when it starts.

The build holds the write lock: about 6 s at 78,000 interfaces with 30 days, and about 5 ms more
for each port and collector that is up and carried no traffic in those days. So polling does not
wait for it: the results stand in the spool meanwhile. What writes to the telemetry does wait
(``after``, and ``Ingester.start``): the ingester, the upkeep, and the pull of a partner's results.
Each health report says since when the build runs, so ``vakr check health`` names it (E.73 #2).

Dependencies:
    asyncio: A worker thread.
    vakr.ports.clock: When the build began.

Safety:
    A build that fails changes nothing and never stops collection: the reads look through the
    samples then, with the same answers. Its thread cannot be cancelled, so a stop waits for it
    last of all (``shutdown``).

Example:
    >>> NewestBuild.__name__
    'NewestBuild'
"""

import asyncio
import logging
import time
from collections.abc import Callable, Coroutine
from typing import Any, Protocol

from vakr.domain.plurals import counted
from vakr.domain.timestamps import to_epoch_us
from vakr.ports.clock import Clock

_LOG = logging.getLogger(__name__)


class NewestRows(Protocol):
    """The telemetry operation that the build needs (``SqliteTelemetry`` provides it)."""

    def build_newest(self) -> int:
        """Make every row again from the stored samples.

        Args:
            None

        Returns:
            int: Rows written.

        Raises:
            StorageError: If the database is unavailable; nothing changes.
        """
        ...


class NewestBuild:
    """The build of one start, and whether it still runs.

    Attributes:
        since_us: When it began (epoch microseconds, UTC); ``None`` before and after it.
    """

    def __init__(self, telemetry: NewestRows, clock: Clock) -> None:
        """Prepare the build; nothing runs until ``run``.

        Args:
            telemetry: The telemetry backend.
            clock: Time source.

        Returns:
            None

        Raises:
            None
        """
        self._telemetry, self._clock = telemetry, clock
        self.since_us: int | None = None

    async def run(self) -> None:
        """Build the rows, and note since when, until the build ends however it ends.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        self.since_us = to_epoch_us(self._clock.now_utc())
        try:
            await _build(self._telemetry)
        finally:
            self.since_us = None


async def _build(telemetry: NewestRows) -> None:
    """Build the rows in a worker thread, logging rather than raising.

    Args:
        telemetry: The telemetry backend.

    Returns:
        None

    Raises:
        None
    """
    began = time.monotonic()
    try:
        rows = await asyncio.to_thread(telemetry.build_newest)
    except Exception as exc:  # noqa: BLE001 - this must never stop collection
        _LOG.warning(
            "could not build the newest sample of each interface (%s); lists stay right and may "
            "answer slower until the collector starts again",
            type(exc).__name__,
            extra={"event_id": "telemetry.newest_failed"},
        )
        return
    _LOG.info(
        "built the newest sample of each interface: %s in %.1f s",
        counted(rows, "row"),
        time.monotonic() - began,
        extra={"event_id": "telemetry.newest_built"},
    )


async def after(
    build: asyncio.Future[None], stop: asyncio.Event, work: Callable[[], Coroutine[Any, Any, None]]
) -> None:
    """Start a part that writes to the telemetry once the build has ended, however it ended.

    Args:
        build: The build.
        stop: Set when the collector stops; the part then never starts.
        work: Runs the part until the stop.

    Returns:
        None

    Raises:
        Exception: What the part raises.
    """
    stopped = asyncio.ensure_future(stop.wait())
    await asyncio.wait([build, stopped], return_when=asyncio.FIRST_COMPLETED)
    stopped.cancel()
    if not stop.is_set():
        await work()
