"""The poll interval in force at each time of a window (E.19, E.56, E.82 #6).

A gap is a pause longer than ``GAP_FACTOR`` (1.5) poll intervals. An admin may change
the interval of a device, and then one interval cannot judge a whole window. The newest
one would see a gap between each two polls of a slower past. The longest one would hide
a short outage of a faster present, which is worse. So each part is judged by its own.

The poll records say which interval was in force. They are read only where the newest
interval sees a gap, and only when an older one was longer: a graph without a gap costs
nothing more, and one with a gap costs one read of the longest interval. The graphs of
several ports of one device share what was read (``shared_intervals``).

Dependencies:
    vakr.ports.telemetry: The poll records as marks, and the longest interval of a window.

Safety:
    Read-only and bounded by ``TIMELINE_MAX_OBSERVATIONS`` records. A change from a short
    interval to a longer one is not seen (E.82 #6): the newest one then judges the older part
    too, as it always did, and a pause shorter than 1.5 times that one does not show there.

Example:
    >>> from datetime import UTC, datetime
    >>> noon = datetime(2026, 1, 1, 12, tzinfo=UTC)
    >>> every = PollIntervals(300, ((noon, 60),))
    >>> every.at(noon - timedelta(minutes=1)), every.at(noon)
    (300, 60)
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import groupby, pairwise
from operator import attrgetter
from typing import cast

from vakr.domain.ids import CollectorId, DeviceId
from vakr.domain.series import TimeWindow
from vakr.domain.timestamps import from_epoch_us
from vakr.ports.telemetry import TelemetryBackend
from vakr.ports.telemetry.acceptance import AcceptanceBackend
from vakr.ports.telemetry.changes import ChangeBackend
from vakr.query.history_limits import GAP_FACTOR, TIMELINE_MAX_OBSERVATIONS


@dataclass(frozen=True, slots=True)
class PollIntervals:
    """The poll intervals of one device at one collector, in seconds.

    Attributes:
        first: The interval before the first change; the only one of a device without a change.
        changes: From when each later interval was in force, oldest first.
    """

    first: float
    changes: tuple[tuple[datetime, float], ...] = ()

    @property
    def longest(self) -> float:
        """Return the longest interval that was in force in the window.

        Args:
            None

        Returns:
            float: Seconds.

        Raises:
            None
        """
        return max(self.first, *(s for _, s in self.changes), 0)

    def at(self, moment: datetime) -> float:
        """Return the interval in force at a time.

        Args:
            moment: The time.

        Returns:
            float: Seconds.

        Raises:
            None
        """
        return next((s for start, s in reversed(self.changes) if start <= moment), self.first)

    def between(self, one: datetime, other: datetime) -> timedelta:
        """Return the interval that judges the pause between two samples.

        Args:
            one: The time of the first sample.
            other: The time of the second one.

        Returns:
            timedelta: The longer one where the interval changed between them.

        Raises:
            None
        """
        return timedelta(seconds=max(self.at(one), self.at(other)))

    def missing(self, one: datetime, other: datetime) -> bool:
        """Tell whether a poll is missing between two samples (E.19).

        Args:
            one: The time of the first sample.
            other: The time of the second one.

        Returns:
            bool: True when they are more than ``GAP_FACTOR`` intervals apart.

        Raises:
            None
        """
        return other - one > GAP_FACTOR * self.between(one, other)

    def parts(self, window: TimeWindow) -> list[tuple[TimeWindow, float]]:
        """Cut a window where the interval changed.

        Args:
            window: The window that the changes were read for.

        Returns:
            list[tuple[TimeWindow, float]]: Each part with its interval; they tile the window.

        Raises:
            None
        """
        starts = [(window.start, self.first), *self.changes, (window.end, self.first)]
        return [(TimeWindow(a, b), seconds) for (a, seconds), (b, _) in pairwise(starts)]


def read_intervals(
    backend: TelemetryBackend, device: DeviceId, collector: CollectorId, window: TimeWindow,
    newest: float,
) -> PollIntervals:  # fmt: skip
    """Read which interval was in force when, for a window in which a sample seems missing.

    An interval ends with the first poll of the next one, or one interval after its own last
    poll if that is earlier: what comes after that is a pause, whatever the next interval is.

    Args:
        backend: The telemetry view.
        device: The device.
        collector: The collector.
        window: The window.
        newest: The interval in force now, in seconds. It judges what comes after the
            ``TIMELINE_MAX_OBSERVATIONS`` records that are read at most, too.

    Returns:
        PollIntervals: That of ``newest`` alone when no older one was longer.

    Raises:
        StorageError: If the store cannot be read.
    """
    longest = cast(ChangeBackend, backend).changes.intervals(collector, [device], window)
    if longest.get(device, 0) <= newest:
        return PollIntervals(newest)
    marks = cast(AcceptanceBackend, backend).acceptance.poll_marks(
        device, collector, window, limit=TIMELINE_MAX_OBSERVATIONS
    )
    polls = list(marks.items)
    after = polls.pop() if marks.truncated else None
    runs = [(seconds, list(run)) for seconds, run in
            groupby(polls, key=attrgetter("interval_s"))]  # fmt: skip
    changes: list[tuple[datetime, float]] = []
    for (before, old), (seconds, new) in pairwise(runs):
        ended = from_epoch_us(old[-1].scheduled_us) + timedelta(seconds=before)
        changes.append((min(from_epoch_us(new[0].scheduled_us), ended), seconds))
    if after is not None:
        changes.append((from_epoch_us(after.scheduled_us), newest))
    # The records may have expired since the first read.
    return PollIntervals(runs[0][0] if runs else newest, tuple(changes))


type IntervalReader = Callable[
    [TelemetryBackend, DeviceId, CollectorId, TimeWindow, float], PollIntervals
]
"""Reads the intervals as ``read_intervals`` does."""


def shared_intervals() -> IntervalReader:
    """Make a reader for the graphs of one answer, which reads each device once (E.82 #6).

    Args:
        None

    Returns:
        IntervalReader: ``read_intervals``, which keeps what it read. Use it for one answer
            only: its graphs have one window, though each may end some microseconds later.

    Raises:
        None
    """
    found: dict[tuple[DeviceId, CollectorId, float], PollIntervals] = {}

    def read(
        backend: TelemetryBackend, device: DeviceId, collector: CollectorId, window: TimeWindow,
        newest: float,
    ) -> PollIntervals:  # fmt: skip
        """Read the intervals of a device, or give those that were read before.

        Args:
            backend: The telemetry view.
            device: The device.
            collector: The collector.
            window: The window.
            newest: The interval in force now, in seconds.

        Returns:
            PollIntervals: As ``read_intervals``.

        Raises:
            StorageError: If the store cannot be read.
        """
        if (key := (device, collector, newest)) not in found:
            found[key] = read_intervals(backend, device, collector, window, newest)
        return found[key]

    return read
