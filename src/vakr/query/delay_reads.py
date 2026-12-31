"""What a latency answer reads from the telemetry store beside the current states (E.60).

The usual figures are read for every device that the filters take, one read for
each collector, and so are the last three polls of those that can be judged. The
lowest and the highest delay of 24 hours, and the path of the last 5 hours, are
read for the rows of the page alone. The path says whether the spread is wide (E.63
#28); only a device with a shadow gets it in the answer.

Dependencies:
    vakr.ports.telemetry.usual: The store's port.

Safety:
    Trouble with the store leaves the values unknown, with a reason; the view itself says that
    telemetry could not be read.

Example:
    >>> from datetime import UTC
    >>> path_window(datetime(2026, 1, 5, 12, 7, tzinfo=UTC)).start.minute
    0
"""

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import cast

from vakr.domain.display import Moves
from vakr.domain.errors import StorageError
from vakr.domain.ids import CollectorId, DeviceId
from vakr.domain.rollups import bucket_start
from vakr.domain.series import TimeWindow
from vakr.logic.usual import JUDGED_INTERVALS, JUDGED_POLLS, WIDE_STEPS, far_steps
from vakr.ports.telemetry import TelemetryBackend
from vakr.ports.telemetry.usual import PathStep, Ping, UsualBackend, UsualFigure, UsualLatency
from vakr.query.delay_order import Mark
from vakr.query.delay_rows import QUIET_ROWS, Compared, FigureKey, fresh_ping, ms
from vakr.query.delay_views import DelayPosition, DelayRow, PathPoint, SpreadView
from vakr.query.device_rows import Seen
from vakr.query.history_grid import without_false_gaps
from vakr.query.poll_intervals import PollIntervals

RANGE_SPAN = timedelta(hours=24)
"""Window of the lowest and the highest delay (E.60)."""
PATH_SPAN = timedelta(hours=5)
"""Length of a shadow's path (E.60 #6)."""


def path_window(now: datetime) -> TimeWindow:
    """Return the window of a shadow's path: whole 15-minute steps, the present one included.

    Args:
        now: Reference time (UTC).

    Returns:
        TimeWindow: The last 5 hours, from the start of a step.

    Raises:
        None
    """
    return TimeWindow(bucket_start(now - PATH_SPAN), now + timedelta(seconds=1))


def spread_of(p: DelayPosition, path: Sequence[PathStep], moves: Moves) -> SpreadView | None:
    """Say how wide the spread of the last 5 hours is, when it is wide (E.63 #28).

    Args:
        p: One collector's view of a device.
        path: Its last 5 hours in 15-minute steps; empty when nothing was read.
        moves: Which moves count.

    Returns:
        SpreadView | None: ``None`` with fewer than ``WIDE_STEPS`` far steps and no shaky jitter.

    Raises:
        None
    """
    usual = None if p.usual_delay_ms is None else p.usual_delay_ms * 1000
    steps = [step.delay_us for step in path if step.delay_us is not None]
    far = far_steps(steps, usual, moves.least_us)
    if far < WIDE_STEPS and not p.shaky:
        return None
    return SpreadView(far, len(steps), p.shaky, ms(min(steps, default=None)),
                      ms(max(steps, default=None)))  # fmt: skip


@dataclass(slots=True)
class _Found:
    """What was read for the rows of a page.

    Attributes:
        ranges: Lowest and highest delay, by collector and device.
        paths: The recent path, likewise.
    """

    ranges: dict[Mark, tuple[float, float]] = field(default_factory=dict)
    paths: dict[Mark, tuple[PathStep, ...]] = field(default_factory=dict)


class UsualReads:
    """The reads of one answer."""

    def __init__(self, telemetry: Callable[[], TelemetryBackend] | None, now: datetime) -> None:
        """Bind the reads.

        Args:
            telemetry: Opens a telemetry view; ``None`` when no store exists yet.
            now: Reference time (UTC).

        Returns:
            None

        Raises:
            None
        """
        self._telemetry, self._now = telemetry, now
        self._intervals: dict[FigureKey, int] = {}

    def _port(self) -> UsualLatency:
        """Open the store's port.

        Args:
            None

        Returns:
            UsualLatency: The port.

        Raises:
            StorageError: If there is no telemetry store yet.
        """
        if self._telemetry is None:
            raise StorageError("no telemetry database yet", retryable=False)
        return cast(UsualBackend, self._telemetry()).usual

    def compared(
        self, collectors: Collection[CollectorId], seen: Mapping[DeviceId, Sequence[Seen]]
    ) -> Compared:
        """Read what many devices are compared with, and the polls that are judged (E.60 #3).

        Args:
            collectors: The collectors.
            seen: The devices, with what each position made of them.

        Returns:
            Compared: Empty when the store cannot be read.

        Raises:
            None
        """
        figures: dict[FigureKey, UsualFigure] = {}
        recent: dict[FigureKey, tuple[Ping, ...]] = {}
        since: dict[CollectorId, dict[DeviceId, datetime]] = {}
        try:
            port = self._port()
            for c in collectors:
                figures |= {(c, d): f for d, f in port.figures(c, list(seen)).items()}
            for device, positions in seen.items():
                for s in positions:
                    if s.collector is None:
                        continue
                    key, j = (s.collector.id, device), s.judgement
                    self._intervals[key] = j.interval_s
                    figure, now = figures.get(key), fresh_ping(j)
                    if figure is not None and figure.delay_us is not None and now is not None:
                        reach = timedelta(seconds=JUDGED_INTERVALS * j.interval_s)
                        since.setdefault(key[0], {})[device] = now.timestamp - reach
            for c, devices in since.items():
                found = port.recent(c, devices, most=JUDGED_POLLS)
                recent |= {(c, d): pings for d, pings in found.items()}
        except StorageError:
            return Compared({}, {})
        return Compared(figures, recent)

    def finished(self, rows: Sequence[DelayRow], shadows: set[Mark], moves: Moves
                 ) -> tuple[DelayRow, ...]:  # fmt: skip
        """Add the range of 24 hours to a page of rows, and what the last 5 hours say.

        Args:
            rows: The rows of the page.
            shadows: The marks that get a shadow, with their path.
            moves: Which moves count.

        Returns:
            tuple[DelayRow, ...]: The rows, in the same order.

        Raises:
            None
        """
        found = _Found()
        asked: dict[CollectorId, list[DeviceId]] = {}
        compared: dict[CollectorId, list[DeviceId]] = {}
        for row in rows:
            for p in row.positions:
                asked.setdefault(p.collector_id, []).append(row.device_id)
                if p.usual_delay_ms is not None and p.status.row not in QUIET_ROWS:
                    compared.setdefault(p.collector_id, []).append(row.device_id)
        day = TimeWindow(self._now - RANGE_SPAN, self._now + timedelta(seconds=1))
        try:
            port = self._port()
            for c, devices in asked.items():
                found.ranges |= {(c, d): r for d, r in port.extremes(c, devices, day).items()}
                if known := compared.get(c):
                    paths = port.paths(c, known, path_window(self._now))
                    found.paths |= {(c, d): p for d, p in paths.items()}
        except StorageError:
            return tuple(rows)
        done = []
        for r in rows:
            seen = (self._filled(p, (p.collector_id, r.device_id), found, shadows)
                    for p in r.positions)  # fmt: skip
            done.append(replace(r, positions=tuple(
                replace(p, spread=spread_of(p, found.paths.get((p.collector_id, r.device_id), ()),
                                            moves)) for p in seen)))  # fmt: skip
        return tuple(done)

    def _filled(self, p: DelayPosition, mark: FigureKey, found: _Found, shadows: set[Mark]
                ) -> DelayPosition:  # fmt: skip
        """Add the range and the path to one collector's view of a device.

        Args:
            p: The view.
            mark: The collector and the device.
            found: What was read.
            shadows: The marks that get a shadow.

        Returns:
            DelayPosition: The view with its range and, for a shadow, its path.

        Raises:
            None
        """
        low, high = found.ranges.get(mark, (None, None))
        path = found.paths.get(mark) if mark in shadows else None
        points = None
        if path is not None:
            # The present step has only begun, so no poll is missing there yet.
            begun = path if path[-1].delay_us is not None else path[:-1]
            every = PollIntervals(self._intervals[mark])
            due = without_false_gaps(begun, path_window(self._now), every)
            points = tuple(PathPoint(step.at, ms(step.delay_us)) for step in due)
        return replace(p, low_ms=ms(low), high_ms=ms(high), path=points)
