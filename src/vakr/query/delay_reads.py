"""What a latency answer reads from the telemetry store beside the current states (E.60).

The usual figures are read for every device that the filters take, one read for
each collector. The lowest and the highest delay of 24 hours, and the path of the
last 5 hours, are read for the rows of the page alone.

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

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import cast

from vakr.domain.errors import StorageError
from vakr.domain.ids import CollectorId, DeviceId
from vakr.domain.rollups import bucket_start
from vakr.domain.series import TimeWindow
from vakr.ports.telemetry import TelemetryBackend
from vakr.ports.telemetry.usual import PathStep, UsualBackend, UsualFigure, UsualLatency
from vakr.query.delay_order import Mark
from vakr.query.delay_rows import FigureKey, ms
from vakr.query.delay_views import DelayPosition, DelayRow, PathPoint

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

    def figures(
        self, collectors: Sequence[CollectorId], devices: Sequence[DeviceId]
    ) -> dict[FigureKey, UsualFigure]:
        """Read the usual figures of many devices.

        Args:
            collectors: The collectors.
            devices: The devices.

        Returns:
            dict[FigureKey, UsualFigure]: Empty when the store cannot be read.

        Raises:
            None
        """
        try:
            port = self._port()
            return {(c, d): f for c in collectors for d, f in port.figures(c, devices).items()}
        except StorageError:
            return {}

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
        return tuple(replace(r, positions=tuple(_filled(p, r.device_id, found)
                                                for p in r.positions)) for r in rows)  # fmt: skip


def _filled(p: DelayPosition, device: DeviceId, found: _Found) -> DelayPosition:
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
    if path is not None and path[-1].delay_us is None:
        path = path[:-1]  # the present step has only begun: no poll is missing
    points = None if path is None else tuple(PathPoint(s.at, ms(s.delay_us)) for s in path)
    return replace(p, low_ms=ms(low), high_ms=ms(high), path=points)
