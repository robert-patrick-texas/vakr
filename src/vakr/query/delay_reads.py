"""What a latency answer reads from the telemetry store beside the current states (E.60).

The usual figures are read for every device that the filters take, one read for
each collector, and so are the last three polls of those that can be judged. The
lowest and the highest delay of 24 hours, and the path of the last 5 hours, are
read for the rows of the page alone.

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

from vakr.domain.errors import StorageError
from vakr.domain.ids import CollectorId, DeviceId
from vakr.domain.rollups import bucket_start
from vakr.domain.series import TimeWindow
from vakr.logic.usual import JUDGED_INTERVALS, JUDGED_POLLS
from vakr.ports.telemetry import TelemetryBackend
from vakr.ports.telemetry.usual import PathStep, Ping, UsualBackend, UsualFigure, UsualLatency
from vakr.query.delay_order import Mark
from vakr.query.delay_rows import Compared, FigureKey, fresh_ping, ms
from vakr.query.delay_views import DelayPosition, DelayRow, PathPoint
from vakr.query.device_rows import Seen
from vakr.query.history_grid import without_false_gaps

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

    def finished(self, rows: Sequence[DelayRow], shadows: set[Mark]) -> tuple[DelayRow, ...]:
        """Add the range of 24 hours to a page of rows, and the path to those with a shadow.

        Args:
            rows: The rows of the page.
            shadows: The marks that get a shadow.

        Returns:
            tuple[DelayRow, ...]: The rows, in the same order.

        Raises:
            None
        """
        found, asked = _Found(), {}
        for row in rows:
            for p in row.positions:
                asked.setdefault(p.collector_id, []).append(row.device_id)
        day = TimeWindow(self._now - RANGE_SPAN, self._now + timedelta(seconds=1))
        try:
            port = self._port()
            for c, devices in asked.items():
                found.ranges |= {(c, d): r for d, r in port.extremes(c, devices, day).items()}
                far = [d for d in devices if (c, d) in shadows]
                if far:
                    paths = port.paths(c, far, path_window(self._now))
                    found.paths |= {(c, d): p for d, p in paths.items()}
        except StorageError:
            return tuple(rows)
        return tuple(replace(r, positions=tuple(self._filled(p, r.device_id, found)
                                                for p in r.positions)) for r in rows)  # fmt: skip

    def _filled(self, p: DelayPosition, device: DeviceId, found: _Found) -> DelayPosition:
        """Add what was read to one collector's view of a device.

        Args:
            p: The view.
            device: The device.
            found: What was read.

        Returns:
            DelayPosition: The view with its range and, for a shadow, its path.

        Raises:
            None
        """
        mark = (p.collector_id, device)
        low, high = found.ranges.get(mark, (None, None))
        path = found.paths.get(mark)
        points = None
        if path is not None:
            # The present step has only begun, so no poll is missing there yet.
            begun = path if path[-1].delay_us is not None else path[:-1]
            due = without_false_gaps(begun, path_window(self._now), self._intervals[mark])
            points = tuple(PathPoint(step.at, ms(step.delay_us)) for step in due)
        return replace(p, low_ms=ms(low), high_ms=ms(high), path=points)
