"""``OverviewQueries``: the overview dashboard and device browsing by group (12.2, UI-008, UI-009).

The overview reuses the status machinery of ``StatusQueries`` (E.2 per
position, MPOS-007 composite, collector/spool/database health), so the web
overview, ``vakr status``, and the TUI agree about every device. It adds
the 12.2 widgets from the catalog and ranking services, and the event
feeds the stores can support today:

- restarts: management-agent restarts (``sysUpTime`` reset, UPTIME-003)
  detected within ``status.recent_restart_window``, per position;
- identity reviews: open reviews (IFID-004), newest first;
- telemetry loss: spool incidents (STORE-007) from the injected reader,
  within the last 24 hours; "not available" without one;
- rediscovery: no store records discovery runs yet, so the feed says
  "not available" rather than showing an empty list.

``browse`` is the device list filtered by site, region (every region inside
it included, META-014), tag, group, carrier (any interface with that carrier),
or admin state (UI-009).

Dependencies:
    vakr.query.service and the M4 query services; vakr.ingest.incidents (type only).

Safety:
    Read-only and bounded (E.28, E.29). Synchronous: async callers use
    ``asyncio.to_thread``.

Example:
    >>> from vakr.adapters.memory import memory_telemetry_factory, memory_uow_factory
    >>> view = OverviewQueries(memory_uow_factory(), memory_telemetry_factory()).overview()
    >>> view.devices.total, [f.available for f in view.events]
    (0, [True, True, True, False])
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from uuid import UUID

from vakr.domain.enums import AdminState
from vakr.domain.ids import GroupId, RegionId, SiteId, TagId
from vakr.domain.inventory import Device
from vakr.ingest.incidents import LossIncident
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.ports.telemetry import TelemetryBackend
from vakr.query.catalog import CatalogQueries
from vakr.query.catalog_index import IndexCache
from vakr.query.catalog_scope import InterfaceScope, operated_by
from vakr.query.hardware_rows import of_model, with_observed
from vakr.query.history_limits import OVERVIEW_ROWS, RankingWindow
from vakr.query.listing import DeviceListRequest, bucket_counts, matches, operators, ordered
from vakr.query.overview_events import events
from vakr.query.overview_parts import filter_options, summary
from vakr.query.overview_views import OverviewView
from vakr.query.ranking_views import RankingRequest
from vakr.query.rankings import RankingQueries
from vakr.query.service import StatusQueries
from vakr.query.settings import QuerySettings
from vakr.query.snapshot import Inventory, TelemetrySnapshot, read_inventory, read_telemetry
from vakr.query.views import DeviceListView, DeviceRow, Reading

type IncidentReader = Callable[[], Sequence[LossIncident]]


@dataclass(frozen=True, slots=True)
class DeviceScope:
    """Which devices to browse (UI-009); ``None`` fields do not filter.

    Attributes:
        site_id: Only devices at this site.
        region_id: Only devices at a site in this region or in a region inside it.
        tag_id: Only devices with this tag.
        group_id: Only devices in this group.
        carrier: Only devices with an interface of this carrier (case-insensitive).
        enterprise_circuit_id: Only devices with an interface of this circuit, compared
            whole (case-insensitive); with a carrier, the same interface has both.
        admin_state: Only devices in this admin state.
        hid: Only the device with this key in hirdir (META-016).
        operator: Only devices that this operator runs (case-insensitive).
        circuit_hid: Only devices with an interface of this circuit in hirdir.
        model: Only devices whose recognized model is this catalog entry (E.49 #2).
    """

    site_id: SiteId | None = None
    region_id: RegionId | None = None
    tag_id: TagId | None = None
    group_id: GroupId | None = None
    carrier: str | None = None
    admin_state: AdminState | None = None
    enterprise_circuit_id: str | None = None
    hid: UUID | None = None
    operator: str | None = None
    circuit_hid: UUID | None = None
    model: UUID | None = None

    def circuits(self) -> InterfaceScope | None:
        """Return the filter that one of a device's interfaces must pass.

        Args:
            None

        Returns:
            InterfaceScope | None: ``None`` when no circuit filter is set.

        Raises:
            None
        """
        if not (self.carrier or self.enterprise_circuit_id or self.circuit_hid):
            return None
        return InterfaceScope(
            carrier=self.carrier,
            enterprise_circuit_id=self.enterprise_circuit_id,
            circuit_hid=self.circuit_hid,
        )

    def matches(self, device: Device, sites: frozenset[SiteId] | None) -> bool:
        """Tell whether a device is in scope, apart from its circuits.

        Args:
            device: The device.
            sites: The sites in scope (``CatalogIndex.sites_at``), or ``None`` for any and none.

        Returns:
            bool: True when every set filter of the device itself matches.

        Raises:
            None
        """
        return (
            (sites is None or device.site_id in sites)
            and (self.tag_id is None or self.tag_id in device.tags)
            and (self.group_id is None or self.group_id in device.groups)
            and (self.admin_state is None or device.admin_state is self.admin_state)
            and (self.hid is None or device.hid == self.hid)
            and operated_by(device, self.operator)
        )


@dataclass(frozen=True, slots=True)
class _Judged:
    """Every device judged once, with what was read to judge them.

    Attributes:
        rows: Device rows in inventory order.
        view: An empty list view carrying counts, health, and truncation.
        inv: The inventory read.
        snap: The telemetry snapshot read.
    """

    rows: list[DeviceRow]
    view: DeviceListView
    inv: Inventory
    snap: TelemetrySnapshot


class OverviewQueries(StatusQueries):
    """The overview and grouped device browsing, on top of ``StatusQueries``."""

    def __init__(
        self,
        metadata: MetadataUnitOfWorkFactory,
        telemetry: Callable[[], TelemetryBackend] | None,
        settings: QuerySettings | None = None,
        clock: Clock | None = None,
        *,
        index: IndexCache | None = None,
        incidents: IncidentReader | None = None,
        replication: Callable[[], Reading | None] | None = None,
    ) -> None:
        """Bind the service and the M4 services it composes.

        Args:
            metadata: Opens a metadata unit of work.
            telemetry: Opens a telemetry view; ``None`` when no store exists yet.
            settings: Defaults and bounds.
            clock: Time source.
            index: Shared inventory index; a private one when ``None``.
            incidents: Reads recorded telemetry-loss incidents; ``None`` when unavailable.
            replication: Reads replication health for the header (MPOS-006).

        Returns:
            None

        Raises:
            None
        """
        super().__init__(metadata, telemetry, settings, clock, replication)
        self._index = index or IndexCache(metadata, self._settings)
        self._incidents = incidents
        self.rankings = RankingQueries(
            metadata, telemetry, self._settings, self._clock, self._index
        )
        self.catalog = CatalogQueries(metadata, telemetry, self._settings, self._clock, self._index)

    def _judge(self, include_retired: bool = False) -> _Judged:
        """Judge every device once, with the health and truncation around the list.

        Args:
            include_retired: Also judge retired devices.

        Returns:
            _Judged: Rows, an empty list view carrying health, inventory, and snapshot.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        now = self._clock.now_utc()
        with self._metadata() as uow:
            inv = read_inventory(uow, self._settings, include_retired=include_retired, count=True)
        snap = read_telemetry(self._telemetry, inv.collectors, now, self._settings)
        rows = [self._row(d, inv, snap, now)[0] for d in inv.devices]
        view = DeviceListView((), len(rows), 0, 1, bucket_counts(rows), inv.truncated, now,
                              self._health(inv, snap, now), operators(inv.devices))  # fmt: skip
        return _Judged(rows, view, inv, snap)

    def overview(self, window: RankingWindow = RankingWindow.M15) -> OverviewView:
        """Return the overview dashboard (12.2).

        Args:
            window: Window of the top-utilization and top-error widgets (15 minutes by default).

        Returns:
            OverviewView: Every widget.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        judged = self._judge()
        view = judged.view
        index = self._index.get()
        ranking = RankingRequest(window=window)
        return OverviewView(
            devices=summary(judged.rows, view.truncated),
            health=view.health,
            high_priority=self.catalog.high_priority(OVERVIEW_ROWS),
            wan=self.catalog.wan_circuits(limit=OVERVIEW_ROWS),
            top_utilization=self.rankings.top_utilization(ranking),
            top_errors=self.rankings.top_errors(ranking),
            events=events(
                self._metadata,
                judged.inv,
                judged.snap,
                self._incidents,
                view.generated_at,
                self._settings.restart_window_s,
            ),
            filters=filter_options(index),
            generated_at=view.generated_at,
        )

    def browse(
        self, scope: DeviceScope, request: DeviceListRequest | None = None
    ) -> DeviceListView:
        """Return the device list filtered by place, tag, group, carrier, or state (UI-009).

        Args:
            scope: The grouping filter.
            request: Search, buckets, sort, and page, as for ``device_list``.

        Returns:
            DeviceListView: The filtered, ordered page with counts and health.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        request = request or DeviceListRequest()
        ended = request.include_retired or scope.admin_state is AdminState.RETIRED
        include = ended or scope.hid is not None
        judged = self._judge(include_retired=include)
        index = self._index.get()
        wanted = scope.circuits()
        on_circuit = {
            i.device_id for i in index.interfaces if wanted and wanted.circuit_ok(i.annotation)
        }
        devices = {d.id: d for d in judged.inv.devices}
        sites = index.sites_at(scope.site_id, scope.region_id)
        chosen = [
            r
            for r in judged.rows
            if matches(r, request)
            and scope.matches(devices[r.device_id], sites)
            and (wanted is None or r.device_id in on_circuit)
        ]
        if scope.model is not None:
            chosen = of_model(self._metadata, chosen, scope.model, self._catalog)
        if scope.hid is not None and not ended:  # a key may have been a retired device's before
            chosen = [r for r in chosen if r.admin_state is not AdminState.RETIRED] or chosen
        listed = ordered(chosen, request.sort, judged.inv.last_changes)
        page = listed[request.offset : request.offset + request.limit]
        return replace(
            judged.view,
            rows=with_observed(self._metadata, page, self._catalog),
            total=len(listed),
            offset=request.offset,
            limit=request.limit,
            counts=bucket_counts(listed),
        )
