"""Port for latency against usual: the usual figures, and what a plot needs beside them (E.60).

The usual delay of a device is the median of 14 days of 15-minute rollups:
1,344 rows for each device and collector. A view of 1,000 devices can't read them
at each request, so the collector works the figures out after its rollup pass
and keeps one row for each device and collector.

Semantics every backend reproduces:

- **One collector at a time.** No read merges what two collectors saw (MPOS-008).
- **A figure is worked out from rollup buckets of 15 minutes** that hold a value
  for the metric. With readings in fewer than ``USUAL_HOURS`` hours the figure is
  ``None``, with the count of steps beside it, so a view can say "not known yet".
- **``refresh`` is bounded and resumes.** It takes the series whose figures are
  oldest first, and stops after ``limit`` of them. A series without a bucket in
  the window has a figure of 0 steps and no value.
- **``recent``, ``extremes`` and ``paths`` read native results,** so they hold up to the
  last poll. A device without a reading in the window is left out. A poll that no probe
  came back from has no delay, so it is no reading.

Dependencies:
    vakr.domain, vakr.logic.usual: IDs, windows, and the length of the window.

Safety:
    Every read names at most ``MAX_USUAL_DEVICES`` devices and one window.

Example:
    >>> UsualFigure(None, None, 12, None).steps
    12
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from vakr.domain.errors import ValidationError
from vakr.domain.ids import CollectorId, DeviceId
from vakr.domain.series import TimeWindow
from vakr.ports.telemetry import TelemetryBackend

MAX_USUAL_DEVICES = 5_000
"""Devices one read names: every device that one list holds (E.29, E.60)."""


@dataclass(frozen=True, slots=True)
class UsualFigure:
    """What is usual for one device, as one collector sees it.

    Attributes:
        delay_us: The median delay of the window; ``None`` while it is not known.
        jitter_us: The median jitter of the window, likewise.
        steps: 15-minute steps of the window that have a delay.
        computed_at: When it was worked out (UTC).
    """

    delay_us: float | None
    jitter_us: float | None
    steps: int
    computed_at: datetime | None


@dataclass(frozen=True, slots=True)
class PathStep:
    """The delay in one step of a recent path.

    Attributes:
        at: Start of the step (UTC).
        delay_us: The mean of the step's median delays; ``None`` without a reading.
        first: When its first reading was taken; ``None`` without one.
        last: When its last reading was taken; ``None`` without one.
    """

    at: datetime
    delay_us: float | None
    first: datetime | None = None
    last: datetime | None = None


@dataclass(frozen=True, slots=True)
class Ping:
    """What one poll measured of a device that answered.

    Attributes:
        at: When (UTC).
        delay_us: The median delay of its probes.
        jitter_us: Their jitter; ``None`` when too few probes came back.
    """

    at: datetime
    delay_us: float
    jitter_us: float | None


def check_devices(devices: Collection[DeviceId]) -> None:
    """Refuse a read that names too many devices.

    Args:
        devices: The devices.

    Returns:
        None

    Raises:
        ValidationError: Beyond ``MAX_USUAL_DEVICES``.
    """
    if len(devices) > MAX_USUAL_DEVICES:
        raise ValidationError(f"name at most {MAX_USUAL_DEVICES} devices", field="devices")


class UsualLatency(Protocol):
    """The usual figures, and the readings around them, for many devices at once (E.60)."""

    def refresh(self, now: datetime, *, older_than: datetime, limit: int) -> int:
        """Work out the figures that are missing or older than a time, the oldest first.

        Args:
            now: The end of the 14 days (UTC).
            older_than: Figures worked out before this time are due.
            limit: Most series (a device at a collector) in this call.

        Returns:
            int: Series handled; fewer than ``limit`` when none is due any more.

        Raises:
            StorageError: If the store cannot be read or written.
        """
        ...

    def figures(
        self, collector_id: CollectorId, devices: Sequence[DeviceId]
    ) -> dict[DeviceId, UsualFigure]:
        """Return the stored figures; a device without a row is left out.

        Args:
            collector_id: The collector.
            devices: The devices.

        Returns:
            dict[DeviceId, UsualFigure]: By device.

        Raises:
            ValidationError: For too many devices.
            StorageError: If the store cannot be read.
        """
        ...

    def recent(
        self, collector_id: CollectorId, since: Mapping[DeviceId, datetime], *, most: int
    ) -> dict[DeviceId, tuple[Ping, ...]]:
        """Return the last readings of each device, the newest first.

        Args:
            collector_id: The collector.
            since: The devices, each with the time from which a reading counts.
            most: Most readings of a device.

        Returns:
            dict[DeviceId, tuple[Ping, ...]]: A device without a reading is left out.

        Raises:
            ValidationError: For too many devices.
            StorageError: If the store cannot be read.
        """
        ...

    def extremes(
        self, collector_id: CollectorId, devices: Sequence[DeviceId], window: TimeWindow
    ) -> dict[DeviceId, tuple[float, float]]:
        """Return the lowest and the highest delay of each device in a window.

        Args:
            collector_id: The collector.
            devices: The devices.
            window: The window.

        Returns:
            dict[DeviceId, tuple[float, float]]: The lowest and the highest median delay
            of a poll, in microseconds.

        Raises:
            ValidationError: For too many devices.
            StorageError: If the store cannot be read.
        """
        ...

    def paths(
        self, collector_id: CollectorId, devices: Sequence[DeviceId], window: TimeWindow
    ) -> dict[DeviceId, tuple[PathStep, ...]]:
        """Return the recent path of each device in 15-minute steps, gaps included.

        Args:
            collector_id: The collector.
            devices: The devices.
            window: The window; its start is on a 15-minute boundary.

        Returns:
            dict[DeviceId, tuple[PathStep, ...]]: One step for each quarter of an hour,
            oldest first; a device without a reading in the window is left out.

        Raises:
            ValidationError: For too many devices.
            StorageError: If the store cannot be read.
        """
        ...


class UsualBackend(TelemetryBackend, Protocol):
    """A telemetry backend that also keeps the usual figures."""

    @property
    def usual(self) -> UsualLatency:
        """The usual figures.

        Args:
            None

        Returns:
            UsualLatency: The port.

        Raises:
            None
        """
        ...
