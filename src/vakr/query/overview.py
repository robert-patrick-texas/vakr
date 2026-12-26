"""``OverviewQueries``: the overview dashboard and device browsing by group (12.2, UI-008, UI-009).

The overview reuses the status machinery of ``StatusQueries`` (E.2 per
position, MPOS-007 composite, collector/spool/database health), so the web
overview, ``vakr status``, and the TUI agree about every device. It adds
the 12.2 widgets from the catalog and ranking services, and the recent-event
feeds of ``vakr.query.overview_events``: devices and watched ports that went
down or came back, restarts, manual rediscoveries, identity reviews, and
telemetry loss, which is "not available" without an incident reader.

``browse`` is the device list filtered by site, region (every region inside
it included, META-014), tag, group, carrier (any interface with that carrier),
or admin state (UI-009).

Dependencies:
    vakr.query.service and the M4 query services; vakr.ingest.incidents (type only).

Safety:
    Read-only and bounded (E.28, E.29). Synchronous: async callers use
    ``asyncio.to_thread``. An overview ranks in two threads, which end with it (E.68).

Example:
    >>> from vakr.adapters.memory import memory_telemetry_factory, memory_uow_factory
    >>> view = OverviewQueries(memory_uow_factory(), memory_telemetry_factory()).overview()
    >>> view.devices.total, [f.available for f in view.events]
    (0, [True, True, True, True, True, False])
"""

from collections.abc import Callable, Collection, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from vakr.domain.enums import AdminState
from vakr.domain.ids import DeviceId
from vakr.ingest.incidents import LossIncident
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.ports.telemetry import TelemetryBackend
from vakr.query.catalog import CatalogQueries
from vakr.query.catalog_index import IndexCache
from vakr.query.catalog_order import InterfaceListRequest
from vakr.query.catalog_scope import InterfaceScope
from vakr.query.delays import DelayQueries
from vakr.query.device_order import ordered
from vakr.query.device_scope import DeviceScope, Judged, Selection
from vakr.query.event_read import EventRead
from vakr.query.hardware_rows import of_model, types_seen
from vakr.query.history_limits import OVERVIEW_ROWS, RankingWindow
from vakr.query.interface_sorts import InterfaceSort
from vakr.query.listing import DeviceListRequest, bucket_counts, matches, operators
from vakr.query.overview_events import events
from vakr.query.overview_parts import filter_options, summary
from vakr.query.overview_views import OverviewView
from vakr.query.ranking_views import RankingRequest
from vakr.query.rankings import RankingQueries
from vakr.query.service import StatusQueries
from vakr.query.settings import QuerySettings
from vakr.query.site_boards import SiteBoards
from vakr.query.snapshot import read_telemetry
from vakr.query.standing import Standing
from vakr.query.views import DeviceListView, Reading

type IncidentReader = Callable[[], Sequence[LossIncident]]

FULLEST_WAN = InterfaceListRequest(
    scope=InterfaceScope(wan_only=True),
    sort=InterfaceSort.ATTENTION_UTILIZATION,
    limit=OVERVIEW_ROWS,
)
"""The WAN circuits in the order of their own page: down first, then the fullest (E.62 #7)."""

RANKED_BESIDE = 2
"""Threads that rank by use and by errors while the overview reads its other parts (E.68 #1)."""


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
        super().__init__(metadata, telemetry, settings, clock, replication, index)
        self._incidents = incidents
        self.rankings = RankingQueries(
            metadata, telemetry, self._settings, self._clock, self._index
        )
        self.catalog = CatalogQueries(metadata, telemetry, self._settings, self._clock, self._index)
        self.delays = DelayQueries(self.select, metadata, telemetry)  # E.60
        self.boards = SiteBoards(self.select, self._dated, metadata, self._hardware)  # E.60

    def _judge(
        self, include_retired: bool = False, *, only: Collection[DeviceId] | None = None
    ) -> Judged:
        """Judge every device once, with the health and truncation around the list.

        Args:
            include_retired: Also judge retired devices.
            only: Judge just these devices, as if there were no other.

        Returns:
            Judged: Rows, an empty list view carrying health, inventory, and snapshot.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        now = self._clock.now_utc()
        inv = self._index.inventory(include_retired=include_retired)
        if only is not None:
            inv = replace(inv, devices=tuple(d for d in inv.devices if d.id in only))
        snap = read_telemetry(self._telemetry, inv.collectors, now, self._settings,
                              None if only is None else [d.id for d in inv.devices])  # fmt: skip
        judged = [self._row(d, inv, snap, now) for d in inv.devices]
        rows, seen = [row for row, _ in judged], {row.device_id: s for row, s in judged}
        view = DeviceListView((), len(rows), 0, 1, bucket_counts(rows), inv.truncated, now,
                              self._health(inv, snap, now), operators(inv.devices))  # fmt: skip
        return Judged(rows, view, inv, snap, dict(seen))

    def standing(self) -> Standing:
        """Judge every device once for a page of many sections (E.61 #13).

        Args:
            None

        Returns:
            Standing: Every device that is not retired, and what more the page may ask of it.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        judged = self._judge()
        return Standing(
            judged, self.delays, lambda: types_seen(self._metadata, judged.rows, self._hardware),
            lambda page: self._finished(page, judged.inv, judged.view.generated_at),
        )  # fmt: skip

    def overview(self, window: RankingWindow = RankingWindow.M15) -> OverviewView:
        """Return the overview dashboard (12.2).

        Args:
            window: Window of the top-utilization and top-error widgets (15 minutes by default).

        Returns:
            OverviewView: Every widget.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        ranking = RankingRequest(window=window)
        with ThreadPoolExecutor(RANKED_BESIDE, "overview") as beside:  # it waits for its threads
            use = beside.submit(self.rankings.top_utilization, ranking)
            errors = beside.submit(self.rankings.top_errors, ranking)
            judged = self._judge()
            view = judged.view
            index = self._index.get()
            read = EventRead(
                self._telemetry, judged.inv, index.interfaces, self._settings, view.generated_at
            )
            return OverviewView(
                devices=summary(judged.rows, view.truncated),
                health=view.health,
                high_priority=self.catalog.high_priority(OVERVIEW_ROWS),
                wan=self.catalog.interface_list(FULLEST_WAN),
                events=events(self._metadata, judged.inv, judged.snap, self._incidents,
                              view.generated_at, read, self._settings.restart_window_s),
                filters=filter_options(index, self.rankings.candidates(index, ranking.scope)),
                top_utilization=use.result(),
                top_errors=errors.result(),
                generated_at=view.generated_at,
            )  # fmt: skip

    def select(
        self, scope: DeviceScope | None, request: DeviceListRequest, *,
        only: Collection[DeviceId] | None = None,
    ) -> Selection:  # fmt: skip
        """Judge every device once, and keep those that a scope and a request take.

        Args:
            scope: The grouping filter; ``None`` takes every device.
            request: Search, buckets, freshness and collector; its sort and page are not used.
            only: Judge just these devices; a scope and a request take from them.

        Returns:
            Selection: The devices, and everything that was read.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        scope = scope or DeviceScope()
        ended = request.include_retired or scope.admin_state is AdminState.RETIRED
        judged = self._judge(include_retired=ended or scope.hid is not None, only=only)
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
            chosen = of_model(self._metadata, chosen, scope.model, self._hardware)
        if scope.hid is not None and not ended:  # a key may have been a retired device's before
            chosen = [r for r in chosen if r.admin_state is not AdminState.RETIRED] or chosen
        return Selection(judged, chosen)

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
        chosen = self.select(scope, request)
        judged = chosen.judged
        listed = ordered(chosen.rows, request.sort, judged.inv.last_changes)
        page = listed[request.offset : request.offset + request.limit]
        return replace(
            judged.view,
            rows=self._finished(page, judged.inv, judged.view.generated_at),
            total=len(listed),
            offset=request.offset,
            limit=request.limit,
            counts=bucket_counts(listed),
        )
