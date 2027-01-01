"""``DashboardQueries``: a custom dashboard resolved into one bounded view (UI-004, DASH-010).

Each widget is answered by the query services the built-in pages use, so a
dashboard says exactly what those pages say: pinned interfaces through
``CatalogQueries.pinned``, interface selections through the interface list,
device selections from the devices that the answer judged once (E.61 #13),
and rankings through ``RankingQueries`` (``vakr.query.page_widgets``).
Every part is bounded by its widget (Appendix E.31):
50 pinned interfaces, 100 selection rows, and two rankings of at most 25
rows; and by the page as a whole (E.61). All rows show the collector that was
asked for. Where nobody asked, they show the local collector, else the first, and the
rows of a device that this one does not read name the one that does (E.87).
The kinds that came with custom pages are worked out in
``vakr.query.page_sections``. A page for any device is opened for one
device, and the answer names the device before it and the one after it.

Dependencies:
    vakr.query.overview, dashboard_views, page_basis, page_refs, page_sections,
    page_widgets, section_views: Services and views.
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

from dataclasses import dataclass, replace

from vakr.domain.dashboard_frame import PageAbout
from vakr.domain.dashboard_kinds import SectionKind
from vakr.domain.dashboard_sections import Section
from vakr.domain.dashboard_widgets import Widget
from vakr.domain.dashboards import Dashboard
from vakr.domain.errors import ConflictError, NotFoundError, ValidationError
from vakr.domain.ids import CollectorId, DashboardId, DeviceId
from vakr.ports.clock import Clock, SystemClock
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.query.catalog_order import OK
from vakr.query.dashboard_views import DashboardView, WidgetView
from vakr.query.overview import OverviewQueries
from vakr.query.page_basis import PageBasis
from vakr.query.page_refs import beside, device_ref
from vakr.query.page_sections import section_view
from vakr.query.page_widgets import widget_view
from vakr.query.section_views import SectionView
from vakr.query.views import Reading


@dataclass(frozen=True, slots=True)
class SectionPage:
    """Which part of a stored page to work out alone.

    Attributes:
        number: The section's place, from 0, as in ``widgets[0]``.
        version: The version of the page that the caller shows.
        offset: Rows, graphs, sites or devices to pass over.
    """

    number: int
    version: int
    offset: int = 0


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
        basis, position = self._basis(board, collector_id, device_id)
        index, device = basis.index, basis.device
        parts = [self._section(w, basis) for w in board.widgets]
        views = tuple(view for view, _ in parts)
        trouble = next((r for _, r in parts if r.value != OK.value), OK)
        before, after = (None, None) if board.about is PageAbout.SET else beside(index, device)
        return DashboardView(
            dashboard_id=board.id, name=board.name, description=board.description,
            refresh_s=board.refresh_s, version=board.version, widgets=views,
            collector_id=basis.collector_id, position=position, telemetry=trouble,
            truncated=index.truncated, generated_at=self._clock.now_utc(),
            about=board.about.value, collectors=basis.standing.collectors,
            device=device_ref(index, device) if device else None, previous=before, next=after,
        )  # fmt: skip

    def section(
        self, dashboard_id: DashboardId, at: SectionPage, collector_id: CollectorId | None = None,
        device_id: DeviceId | None = None,
    ) -> SectionView | None:  # fmt: skip
        """Work out one section of a stored page alone, from any of its items on (E.61 #13).

        Args:
            dashboard_id: The dashboard.
            at: Which section, of which version of the page, and what to pass over.
            collector_id: Position whose current values to show.
            device_id: The device to open a page for any device for.

        Returns:
            SectionView | None: The section, or ``None`` when no such dashboard exists.

        Raises:
            NotFoundError: If the page has no such section, or there is no such device.
            ConflictError: If the page was changed since ``at.version`` (DB-003).
            ValidationError: If the section has no next page, or takes no device.
            StorageError: If the metadata store cannot be read.
        """
        with self._metadata() as uow:
            board = uow.dashboards.get(dashboard_id)
        if board is None:
            return None
        if board.version != at.version:
            raise ConflictError("dashboard", board.id, expected_version=at.version,
                                actual_version=board.version)  # fmt: skip
        if at.number >= len(board.widgets):
            raise NotFoundError("section", at.number)
        widget = board.widgets[at.number]
        if not isinstance(widget, Section) or not (
            widget.limit or widget.per_site or widget.kind is SectionKind.GROUP_DELAY
        ):
            raise ValidationError("this section has no next page", field="number")
        basis, _ = self._basis(board, collector_id, device_id)
        return section_view(basis, widget, at.offset)[0]

    def _basis(
        self, board: Dashboard, collector_id: CollectorId | None, device_id: DeviceId | None
    ) -> tuple[PageBasis, str]:
        """Prepare what one answer reads, and the position that it shows.

        Args:
            board: The definition.
            collector_id: Position whose current values to show.
            device_id: The device to open a page for any device for.

        Returns:
            tuple[PageBasis, str]: The basis, and the position's name.

        Raises:
            NotFoundError, ValidationError, StorageError: As for ``resolve``.
        """
        if device_id is not None and board.about is PageAbout.SET:
            raise ValidationError("this page is for a set of devices, not for one", field="device")
        catalog = self._overview.catalog
        device = None if device_id is None else catalog.inventory().devices.get(device_id)
        if device_id is not None and device is None:
            raise NotFoundError("device", device_id)
        probe = catalog.pinned((), collector_id)  # the collector of the page
        return (PageBasis(self._overview, device, probe.collector_id, board.about,
                          asked=collector_id), probe.position)  # fmt: skip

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
        view, telemetry = widget_view(basis, self._overview.rankings, widget)
        return replace(view, width=widget.width.value, height=widget.height.value), telemetry
