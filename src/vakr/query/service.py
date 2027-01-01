"""``StatusQueries``: the current-state read service behind ``vakr status`` and ``vakr tui``.

Until the M4 API exists, the CLI and the TUI use this service in-process
(TUI-007 allows "application/query services"). It reads only through the
metadata and telemetry ports, judges each device per collector with the
Appendix E.2 table, merges positions (MPOS-007), and returns immutable
view models. Metadata trouble raises ``StorageError``; telemetry trouble is
reported inside the view, so inventory stays visible (13.4).

Dependencies:
    vakr.ports.metadata, vakr.ports.telemetry, vakr.ports.clock: Data and time.
    vakr.query.*: Snapshot reads, judgements, rows, listing, detail facts.

Safety:
    Read-only and synchronous: every method blocks on storage, so async callers
    (the TUI) run it with ``asyncio.to_thread``. Every read is bounded (E.29).

Example:
    >>> from vakr.adapters.memory import memory_telemetry_factory, memory_uow_factory
    >>> view = StatusQueries(memory_uow_factory(), memory_telemetry_factory()).device_list()
    >>> view.total, view.health.telemetry.text
    (0, 'ok')
"""

from collections.abc import Callable, Collection, Sequence
from datetime import datetime

from vakr.domain.collector_choice import CollectorMode
from vakr.domain.ids import CollectorId
from vakr.domain.inventory import Device
from vakr.ports.clock import Clock, SystemClock
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.ports.telemetry import TelemetryBackend
from vakr.query.catalog_index import IndexCache
from vakr.query.detail import (
    MISSING_NOTE,
    UPTIME_NOTE,
    facts,
    find_device,
    read_detail_inventory,
)
from vakr.query.detail_views import DeviceDetailView
from vakr.query.device_order import ordered
from vakr.query.device_rows import device_row
from vakr.query.hardware_memory import HardwareMemory
from vakr.query.hardware_rows import with_observed
from vakr.query.header_health import health_view
from vakr.query.interface_order import order_key
from vakr.query.interface_page import PageRead, page_rows
from vakr.query.labels import quality_words
from vakr.query.listing import DeviceListRequest, bucket_counts, matches, operators
from vakr.query.port_samples import SeenPorts
from vakr.query.positions import (
    Sight,
    Sights,
    TooManyDevicesError,
    every_position,
    newest,
    settled,
)
from vakr.query.seen import Seen, shown
from vakr.query.settings import QuerySettings
from vakr.query.snapshot import Inventory, TelemetrySnapshot, read_inventory, read_telemetry
from vakr.query.status_since import with_since
from vakr.query.views import DeviceListView, DeviceRow, HealthView, Reading


class StatusQueries:
    """Device list and device detail over the ports."""

    def __init__(
        self,
        metadata: MetadataUnitOfWorkFactory,
        telemetry: Callable[[], TelemetryBackend] | None,
        settings: QuerySettings | None = None,
        clock: Clock | None = None,
        replication: Callable[[], Reading | None] | None = None,
        index: IndexCache | None = None,
    ) -> None:
        """Bind the service to its stores.

        Args:
            metadata: Opens a metadata unit of work; only reads are made.
            telemetry: Opens a telemetry view; ``None`` when no store exists yet.
            settings: Defaults and bounds; packaged defaults when ``None``.
            clock: Time source; the system clock when ``None``.
            replication: Reads replication health for the header (MPOS-006);
                ``None`` shows none.
            index: Shared copy of the inventory; a private one when ``None``.

        Returns:
            None

        Raises:
            None
        """
        self._metadata = metadata
        self._telemetry = telemetry
        self._settings = settings or QuerySettings()
        self._clock = clock or SystemClock()
        self._replication = replication
        self._hardware = HardwareMemory()  # one copy for every list (E.49 #1, E.61 #23)
        self._index = index or IndexCache(metadata, self._settings)  # and one here (E.61 #22)

    def device_list(self, request: DeviceListRequest | None = None) -> DeviceListView:
        """Return one page of the device list in 7.7 order (or the requested sort).

        Args:
            request: Search, filter, sort, and page; defaults when ``None``.

        Returns:
            DeviceListView: Rows, counts, and health.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        request = request or DeviceListRequest()
        now = self._clock.now_utc()
        inv = self._index.inventory(include_retired=request.include_retired)
        snap = read_telemetry(self._telemetry, inv.collectors, now, self._settings)
        rows = [self._row(d, inv, snap, now)[0] for d in inv.devices]
        matching = ordered((r for r in rows if matches(r, request)), request.sort,
                           inv.last_changes)  # fmt: skip
        page = matching[request.offset : request.offset + request.limit]
        return DeviceListView(
            rows=self._finished(page, inv, now),
            total=len(matching),
            offset=request.offset,
            limit=request.limit,
            counts=bucket_counts(matching),
            truncated=inv.truncated,
            generated_at=now,
            health=self._health(inv, snap, now),
            operators=operators(inv.devices),
        )

    def device_detail(self, key: str) -> DeviceDetailView | None:
        """Return the device screen for one device (TUI-004..006).

        Args:
            key: Exact display name or device UUID.

        Returns:
            DeviceDetailView | None: ``None`` when no device matches.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        now = self._clock.now_utc()
        cap = self._settings.limits.max_device_interfaces
        with self._metadata() as uow:
            device = find_device(uow, key)
            if device is None:
                return None
            base = read_inventory(uow, self._settings, devices=False)
            inv, interfaces, truncated, system = read_detail_inventory(uow, device, cap, base)
        snap = read_telemetry(self._telemetry, inv.collectors, now, self._settings, (device.id,))
        row, seen = self._row(device, inv, snap, now)
        row = self._finished([row], inv, now)[0]
        best = shown(seen)
        states, problem = {}, snap.detail
        if best.collector is not None and snap.available:
            states, problem = SeenPorts().read(self._telemetry, interfaces, best.collector.id, now,
                                               cap)  # fmt: skip
        pinged = best.collector if best.mode is CollectorMode.PING else None
        unasked = f"Ping only at {pinged.position}: SNMP not polled" if pinged else None
        page = PageRead(self._telemetry, best.collector, now, self._settings, problem or unasked,
                        inv.collectors)  # fmt: skip
        table = page_rows(page, sorted(interfaces, key=order_key), {device.id: device}, states)
        state = best.judgement.state
        warnings = quality_words(state.quality) if state is not None else ()
        if problem:
            warnings = (*warnings, problem)
        return DeviceDetailView(
            row=row,
            facts=facts(device, row, best.judgement, system),
            warnings=warnings,
            interfaces=tuple(table),
            interfaces_total=len(interfaces),
            interfaces_truncated=truncated,
            generated_at=now,
            health=self._health(inv, snap, now),
            notes=(UPTIME_NOTE, MISSING_NOTE),
        )

    def sights(self, counted: Collection[CollectorId] | None = None) -> Sights:
        """Say what vakr sees of every device that is not retired (META-023).

        Args:
            counted: The collectors whose readings count; ``None`` for all of them.

        Returns:
            Sights: Each device, the merged status, and when it was seen. A reading from
            before the device's last change doesn't count.

        Raises:
            StorageError: If the metadata store cannot be read.
            TooManyDevicesError: If it holds more devices than one list reads: a report that
                leaves some out would say that they are gone.
        """
        now, limit = self._clock.now_utc(), self._settings.limits.max_devices
        with self._metadata() as uow:
            inv = read_inventory(uow, self._settings)
        if inv.truncated:
            why = f"vakr holds more than {limit} devices, and a report can't have them all"
            raise TooManyDevicesError(f"{why}; retire those that vakr need not watch")
        snap = settled(read_telemetry(self._telemetry, inv.collectors, now, self._settings),
                       inv.devices)  # fmt: skip
        having = [c for c in inv.collectors if counted is None or c.id in counted]
        judged = ((d, *every_position(d, having, snap, self._settings, now)) for d in inv.devices)
        devices = tuple(Sight(device, found, newest(seen)) for device, seen, found in judged)
        return Sights(devices, None if snap.available else snap.detail)

    def _finished(
        self, page: Sequence[DeviceRow], inv: Inventory, now: datetime
    ) -> tuple[DeviceRow, ...]:
        """Add to a page's rows what is read for the page alone: hardware, and since when.

        Args:
            page: The rows of the page.
            inv: The inventory they come from.
            now: Reference time (UTC).

        Returns:
            tuple[DeviceRow, ...]: The rows, in the same order.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        return self._dated(with_observed(self._metadata, page, self._hardware), inv, now)

    def _dated(
        self, page: Sequence[DeviceRow], inv: Inventory, now: datetime
    ) -> tuple[DeviceRow, ...]:
        """Add to rows since when each device is Down (E.56 #11).

        Args:
            page: The rows.
            inv: The inventory they come from.
            now: Reference time (UTC).

        Returns:
            tuple[DeviceRow, ...]: The rows, in the same order.

        Raises:
            None
        """
        devices = {d.id: d for d in inv.devices}
        return with_since(self._telemetry, page, devices, inv.collectors, now, self._settings)

    def _row(
        self, device: Device, inv: Inventory, snap: TelemetrySnapshot, now: datetime
    ) -> tuple[DeviceRow, list[Seen]]:
        """Judge a device at every position and build its row.

        Args:
            device: The device.
            inv: Inventory with collectors, sites, tags, and counts.
            snap: Telemetry snapshot.
            now: Reference time (UTC).

        Returns:
            tuple: The row, and every position's judgement in position order.

        Raises:
            None
        """
        seen, found = every_position(device, inv.collectors, snap, self._settings, now)
        return device_row(device, inv, seen, found.status, now), seen

    def _health(self, inv: Inventory, snap: TelemetrySnapshot, now: datetime) -> HealthView:
        """Summarise storage and collector health for the header (13.2, TUI-009).

        Args:
            inv: Inventory with collectors.
            snap: Telemetry snapshot.
            now: Reference time (UTC).

        Returns:
            HealthView: Metadata, telemetry, and per-collector health.

        Raises:
            None
        """
        return health_view(inv.collectors, snap, now, self._settings, self._replication)
