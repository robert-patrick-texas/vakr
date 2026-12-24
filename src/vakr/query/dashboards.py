"""``DashboardQueries``: a custom dashboard resolved into one bounded view (UI-004, DASH-010).

Each widget is answered by the query services the built-in pages use, so a
dashboard says exactly what those pages say: pinned interfaces through
``CatalogQueries.pinned``, interface selections through the interface list,
device selections through ``OverviewQueries.browse``, and rankings through
``RankingQueries``. Every part is bounded by its widget (Appendix E.31):
50 pinned interfaces, 100 selection rows, and two rankings of at most 25
rows; and by the page as a whole (E.61). All rows show one position
(MPOS-008): the one asked for, else the local collector, else the first.
The kinds that came with custom pages are worked out in
``vakr.query.page_sections``. A page for any device is opened for one
device, and the answer names the device before it and the one after it.

Dependencies:
    vakr.query.overview, catalog_order, catalog_scope, listing, ranking_views,
    dashboard_views, dashboard_criteria, page_basis, page_sections: Services,
    requests, and views.
    vakr.ports.metadata: Reads the dashboard definition.

Safety:
    Read-only and bounded; telemetry trouble leaves rows with "—" and the
    reason (UI-014), never zeros.

Example:
    >>> from vakr.adapters.memory import memory_uow_factory
    >>> factory = memory_uow_factory()
    >>> from vakr.domain.ids import DashboardId, new_id
    >>> DashboardQueries(factory, OverviewQueries(factory, None)).view(new_id(DashboardId)) is None
    True
"""

from dataclasses import replace

from vakr.domain.dashboard_frame import PageAbout
from vakr.domain.dashboard_sections import Section
from vakr.domain.dashboard_widgets import (
    DeviceSelection,
    InterfaceSelection,
    PinnedInterfaces,
    RankingKind,
    RankingWidget,
    Widget,
)
from vakr.domain.dashboards import Dashboard
from vakr.domain.errors import NotFoundError, ValidationError
from vakr.domain.ids import CollectorId, DashboardId, DeviceId
from vakr.ports.clock import Clock, SystemClock
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.query.catalog_index import CatalogIndex
from vakr.query.catalog_order import OK, InterfaceListRequest
from vakr.query.dashboard_criteria import criteria_view, device_scope, interface_scope
from vakr.query.dashboard_views import (
    DashboardView,
    DeviceWidgetView,
    PinnedWidgetView,
    RankingWidgetView,
    SelectionWidgetView,
    WidgetView,
)
from vakr.query.history_limits import RankingWindow
from vakr.query.listing import DeviceListRequest
from vakr.query.overview import OverviewQueries
from vakr.query.page_basis import PageBasis
from vakr.query.page_sections import section_view
from vakr.query.ranking_views import RankingRequest
from vakr.query.section_sites import beside, device_ref
from vakr.query.views import Reading

type SelectedWidget = PinnedInterfaces | InterfaceSelection | DeviceSelection | RankingWidget


class DashboardQueries:
    """Custom dashboards, resolved for display."""

    def __init__(
        self,
        metadata: MetadataUnitOfWorkFactory,
        overview: OverviewQueries,
        clock: Clock | None = None,
    ) -> None:
        """Bind the service.

        Args:
            metadata: Opens metadata units of work (for the definition).
            overview: The shared overview services (catalog, rankings, browsing).
            clock: Time source of ``generated_at``; give the overview's.

        Returns:
            None

        Raises:
            None
        """
        self._metadata = metadata
        self._overview = overview
        self._clock = clock or SystemClock()

    def view(
        self, dashboard_id: DashboardId, collector_id: CollectorId | None = None,
        device_id: DeviceId | None = None,
    ) -> DashboardView | None:  # fmt: skip
        """Return a dashboard with every widget resolved.

        Args:
            dashboard_id: The dashboard.
            collector_id: Position whose current values to show.
            device_id: The device to open a page for any device for.

        Returns:
            DashboardView | None: The view, or ``None`` when no such dashboard exists.

        Raises:
            NotFoundError, ValidationError, StorageError: As for ``resolve``.
        """
        with self._metadata() as uow:
            board = uow.dashboards.get(dashboard_id)
        return None if board is None else self.resolve(board, collector_id, device_id)

    def resolve(
        self, board: Dashboard, collector_id: CollectorId | None = None,
        device_id: DeviceId | None = None,
    ) -> DashboardView:  # fmt: skip
        """Resolve a dashboard definition (``view`` without the lookup).

        Args:
            board: The definition; one that is not stored gives a preview.
            collector_id: Position whose current values to show.
            device_id: The device to open a page for any device for.

        Returns:
            DashboardView: The view.

        Raises:
            NotFoundError: If there is no such device.
            ValidationError: If the page is for a set of devices and a device is given.
            StorageError: If the metadata store cannot be read.
        """
        if device_id is not None and board.about is PageAbout.SET:
            raise ValidationError("this page is for a set of devices, not for one", field="device")
        catalog = self._overview.catalog
        index = catalog.inventory()
        device = None if device_id is None else index.devices.get(device_id)
        if device_id is not None and device is None:
            raise NotFoundError("device", device_id)
        probe = catalog.pinned((), collector_id)  # the position every widget shows
        chosen = probe.collector_id
        basis = PageBasis(self._overview, device, chosen, board.about)
        parts = [self._section(w, basis) for w in board.widgets]
        views = tuple(view for view, _ in parts)
        trouble = next((r for _, r in parts if r.value != OK.value), OK)
        before, after = (None, None) if board.about is PageAbout.SET else beside(index, device)
        return DashboardView(
            dashboard_id=board.id, name=board.name, description=board.description,
            refresh_s=board.refresh_s, version=board.version, widgets=views,
            collector_id=chosen, position=probe.position, telemetry=trouble,
            truncated=index.truncated, generated_at=self._clock.now_utc(),
            about=board.about.value, collectors=basis.collectors,
            device=device_ref(index, device) if device else None, previous=before, next=after,
        )  # fmt: skip

    def _section(self, widget: Widget, basis: PageBasis) -> tuple[WidgetView, Reading]:
        """Resolve one section, of any kind, with its width and height.

        Args:
            widget: The section.
            basis: What the whole answer reads.

        Returns:
            tuple[WidgetView, Reading]: The view and its telemetry state.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        if isinstance(widget, Section):
            return section_view(basis, widget)
        view, telemetry = self._widget(widget, basis)
        return replace(view, width=widget.width.value, height=widget.height.value), telemetry

    def _widget(self, widget: SelectedWidget, basis: PageBasis) -> tuple[WidgetView, Reading]:
        """Resolve one widget of the kinds that dashboards had before E.61.

        Args:
            widget: The widget.
            basis: What the whole answer reads: the inventory, the devices, the position.

        Returns:
            tuple[WidgetView, Reading]: The view and its telemetry state.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        catalog, index, collector_id = basis.catalog, basis.index, basis.collector_id
        match widget:
            case PinnedInterfaces():
                rows = catalog.pinned(widget.interfaces, collector_id)
                return PinnedWidgetView(widget.title, widget.graphs, rows.entries), rows.telemetry
            case InterfaceSelection():
                scope = interface_scope(widget.criteria)
                page = catalog.interface_list(
                    InterfaceListRequest(scope=scope, limit=widget.limit, collector_id=collector_id)
                )
                more = page.total - len(page.rows)
                view = SelectionWidgetView(widget.title, criteria_view(index, widget.criteria),
                                           page.rows, page.total, more)  # fmt: skip
                return view, page.telemetry
            case DeviceSelection():
                listed = self._overview.browse(device_scope(widget.criteria),
                                               DeviceListRequest(limit=widget.limit))  # fmt: skip
                more = listed.total - len(listed.rows)
                view = DeviceWidgetView(widget.title, criteria_view(index, widget.criteria),
                                        listed.rows, listed.counts, listed.total, more)  # fmt: skip
                return view, listed.health.telemetry
            case RankingWidget():
                return self._ranking(widget, index, collector_id), OK

    def _ranking(
        self, widget: RankingWidget, index: CatalogIndex, collector_id: CollectorId | None
    ) -> RankingWidgetView:
        """Resolve a ranking widget with the rankings page's exact computation.

        Args:
            widget: The widget.
            index: The inventory, for filter names.
            collector_id: The position.

        Returns:
            RankingWidgetView: The view.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        rankings = self._overview.rankings
        request = RankingRequest(RankingWindow(widget.window), widget.limit, collector_id,
                                 interface_scope(widget.criteria))  # fmt: skip
        criteria = criteria_view(index, widget.criteria)
        if widget.ranking is RankingKind.UTILIZATION:
            return RankingWidgetView(widget.title, widget.ranking.value, criteria,
                                     rankings.top_utilization(request), None)  # fmt: skip
        return RankingWidgetView(widget.title, widget.ranking.value, criteria, None,
                                 rankings.top_errors(request))  # fmt: skip
