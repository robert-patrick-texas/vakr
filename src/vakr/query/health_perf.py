"""The Health page's performance part: graphs and the slowest devices (OBS-001, OBS-004, E.45).

``HealthQueries.perf`` reads every collector's health reports over a range
of 1 h, 24 h, or 7 d and builds their graphs (``health_graphs``), and ranks
the devices by the time their latest poll took. The API adds its own
slowest requests (``vakr.metrics.requests``), which only its process knows.

Slowest devices (E.45 #42): each polled device's latest poll from each
collector, from its start to its end. A Disabled or Retired device is left
out, since it is not polled; a Maintenance device is listed, since it is;
a Ping device's time is its ICMP cycle alone. A collector that is Off for
the device is left out too: its last poll is from before the choice
(MPOS-009). A poll that did not run has no time and is left out (invariant 2).

Dependencies:
    vakr.ports: Metadata and telemetry reads.
    vakr.query.snapshot, health_graphs: Inventory, current state, and graphs.

Safety:
    Synchronous and read-only; the API runs it in a worker thread.

Example:
    >>> SLOWEST_DEVICES, MAX_REPORTS
    (20, 20160)
"""

import heapq
from collections.abc import Callable, Collection
from dataclasses import dataclass
from datetime import datetime, timedelta

from vakr.domain.catalog import Collector
from vakr.domain.collector_choice import CollectorMode
from vakr.domain.enums import ObservationType
from vakr.domain.errors import StorageError
from vakr.domain.ids import CollectorId, DeviceId
from vakr.domain.observations import CollectorHealthObservation
from vakr.domain.series import TimeWindow
from vakr.domain.source import POLLED
from vakr.metrics.requests import SlowRequest
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.ports.telemetry import TelemetryBackend
from vakr.query.health_graphs import RANGES, health_graphs
from vakr.query.history_views import GraphView, WindowView
from vakr.query.settings import QuerySettings
from vakr.query.snapshot import Inventory, TelemetrySnapshot, pages, read_inventory, read_telemetry

SLOWEST_DEVICES = 20
"""Rows of the slowest-devices list (E.45 #42)."""
MAX_REPORTS = 20_160
"""Health reports read for one collector at most: 7 d at one report each 30 s."""


@dataclass(frozen=True, slots=True)
class SlowDevice:
    """One device's latest poll, as the slowest-devices list shows it.

    Attributes:
        device_id: The device.
        name: Its name.
        state: Its admin state.
        position: The collector's position.
        seconds: How long the poll took.
        at: When it ended (UTC).
    """

    device_id: DeviceId
    name: str
    state: str
    position: str
    seconds: float
    at: datetime


@dataclass(frozen=True, slots=True)
class HealthPerfView:
    """The performance part of the Health page.

    Attributes:
        window: The range and the master time zone.
        graphs: CPU, memory, lag, polls, and spool, one series a collector and measure.
        devices: The slowest devices, slowest first.
        requests: The API's slowest recent requests, slowest first.
    """

    window: WindowView
    graphs: tuple[GraphView, ...]
    devices: tuple[SlowDevice, ...]
    requests: tuple[SlowRequest, ...] = ()


def slowest_devices(inventory: Inventory, snapshot: TelemetrySnapshot,
                    limit: int = SLOWEST_DEVICES) -> tuple[SlowDevice, ...]:  # fmt: skip
    """Rank the polled devices by the time their latest poll took.

    Args:
        inventory: Devices and collectors.
        snapshot: Each device's current state from each collector.
        limit: Rows wanted.

    Returns:
        tuple[SlowDevice, ...]: Slowest first; ties by name.

    Raises:
        None
    """
    devices = {d.id: d for d in inventory.devices}
    positions = {c.id: c.position for c in inventory.collectors}
    rows = []
    for (collector, device_id), state in snapshot.states.items():
        device, poll = devices.get(device_id), state.poll
        if device is None or device.admin_state not in POLLED or poll is None:
            continue
        if device.mode_at(collector) is CollectorMode.OFF:
            continue
        if poll.started_at is None or poll.completed_at is None:
            continue
        took = (poll.completed_at - poll.started_at) / timedelta(seconds=1)
        rows.append(SlowDevice(device_id, device.name, device.admin_state.value,
                               positions.get(collector, "?"), took, poll.completed_at))  # fmt: skip
    return tuple(heapq.nsmallest(limit, rows, key=lambda r: (-r.seconds, r.name)))


class HealthQueries:
    """Reads for the performance part of the Health page."""

    def __init__(
        self, metadata: MetadataUnitOfWorkFactory, telemetry: Callable[[], TelemetryBackend] | None,
        settings: QuerySettings, clock: Clock,
    ) -> None:  # fmt: skip
        """Bind the reads to their stores.

        Args:
            metadata: Opens a metadata unit of work; only reads are made.
            telemetry: Opens a telemetry view; ``None`` when no store exists yet.
            settings: Bounds and the master time zone.
            clock: Time source.

        Returns:
            None

        Raises:
            None
        """
        self._metadata, self._telemetry = metadata, telemetry
        self._settings, self._clock = settings, clock

    def last_reports(
        self, collectors: Collection[CollectorId]
    ) -> dict[CollectorId, datetime | None]:
        """Say when collectors last reported; see ``last_reports``.

        Args:
            collectors: The collectors.

        Returns:
            dict[CollectorId, datetime | None]: The times.

        Raises:
            StorageError: If the store cannot be read, or there is none yet.
        """
        return last_reports(self._telemetry, collectors)

    def perf(self, range_key: str) -> HealthPerfView:
        """Build the graphs over one range, and the slowest devices now.

        Args:
            range_key: ``1h``, ``24h``, or ``7d``.

        Returns:
            HealthPerfView: The view, without the API's requests.

        Raises:
            KeyError: If ``range_key`` is not a range.
            StorageError: If a store cannot be read, or there is no telemetry store yet.
        """
        now = self._clock.now_utc()
        start = now - timedelta(seconds=RANGES[range_key])
        window = WindowView(start, now, range_key, self._settings.timezone)
        if self._telemetry is None:
            raise StorageError("no telemetry database yet", retryable=False)
        with self._metadata() as uow:
            inventory = read_inventory(uow, self._settings)
        backend = self._telemetry()
        found = [(c, _reports(backend, c, TimeWindow(start, now))) for c in inventory.collectors]
        snapshot = read_telemetry(self._telemetry, inventory.collectors, now, self._settings)
        return HealthPerfView(window, health_graphs(found, window, now),
                              slowest_devices(inventory, snapshot))  # fmt: skip


def last_reports(
    telemetry: Callable[[], TelemetryBackend] | None, collectors: Collection[CollectorId]
) -> dict[CollectorId, datetime | None]:
    """Say when collectors last reported, retired ones too (MPOS-012).

    Args:
        telemetry: Opens a telemetry view; ``None`` when no store exists yet.
        collectors: The collectors.

    Returns:
        dict[CollectorId, datetime | None]: The time of each one's newest health report (UTC);
        ``None`` where retention took it. One that never sent anything is not there.

    Raises:
        StorageError: If the store cannot be read, or there is none yet.
    """
    if telemetry is None:
        raise StorageError("no telemetry database yet", retryable=False)
    health, found = telemetry().collector_health, dict[CollectorId, datetime | None]()
    for i in collectors:
        report = health.latest(i)
        if report is not None or health.known(i):
            found[i] = None if report is None else report.timestamp
    return found


def _reports(backend: TelemetryBackend, collector: Collector, window: TimeWindow
             ) -> list[CollectorHealthObservation]:  # fmt: skip
    """Read one collector's health reports in a window, oldest first, bounded.

    Args:
        backend: The telemetry view.
        collector: The collector.
        window: The window.

    Returns:
        list[CollectorHealthObservation]: At most ``MAX_REPORTS``.

    Raises:
        StorageError: If the store cannot be read.
    """
    found, _cut = pages(lambda p: backend.query.read_raw(
        ObservationType.COLLECTOR_HEALTH, collector.id, window, p, collector_id=collector.id),
        MAX_REPORTS)  # fmt: skip
    return [r for r in found if isinstance(r, CollectorHealthObservation)]
