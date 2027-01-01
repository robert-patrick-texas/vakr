"""The four kinds of widget that dashboards had before E.61, worked out for one answer (E.31 #17).

Pinned interfaces keep their order and their place. A selection of interfaces says what the
interface list says, and a selection of devices what the device list says, from the devices
that the answer judged once (E.61 #13). A ranking is the rankings page's own.

Dependencies:
    vakr.domain.dashboard_widgets: The widgets.
    vakr.query.catalog_order, dashboard_criteria, dashboard_views, page_basis, rankings.

Safety:
    Read-only and bounded by each widget; missing values stay missing, with a reason.

Example:
    >>> widget_view.__name__
    'widget_view'
"""

from vakr.domain.dashboard_widgets import (
    DeviceSelection,
    InterfaceSelection,
    PinnedInterfaces,
    RankingKind,
    RankingWidget,
)
from vakr.domain.ids import CollectorId
from vakr.query.catalog_index import CatalogIndex
from vakr.query.catalog_order import OK, InterfaceListRequest
from vakr.query.dashboard_criteria import criteria_view, device_scope, interface_scope
from vakr.query.dashboard_views import (
    DeviceWidgetView,
    PinnedWidgetView,
    RankingWidgetView,
    SelectionWidgetView,
    WidgetView,
)
from vakr.query.history_limits import RankingWindow
from vakr.query.listing import bucket_counts
from vakr.query.page_basis import PageBasis
from vakr.query.ranking_views import RankingRequest
from vakr.query.rankings import RankingQueries
from vakr.query.views import Reading

type SelectedWidget = PinnedInterfaces | InterfaceSelection | DeviceSelection | RankingWidget


def widget_view(
    basis: PageBasis, rankings: RankingQueries, widget: SelectedWidget
) -> tuple[WidgetView, Reading]:
    """Resolve one widget of the kinds that dashboards had before E.61.

    Args:
        basis: What the whole answer reads: the inventory, the devices, the position.
        rankings: The rankings page's service.
        widget: The widget.

    Returns:
        tuple[WidgetView, Reading]: The view and its telemetry state.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    catalog, index, collector_id = basis.catalog, basis.index, basis.asked
    match widget:
        case PinnedInterfaces():
            rows = catalog.pinned(widget.interfaces, collector_id)
            return PinnedWidgetView(widget.title, widget.graphs, rows.entries), rows.telemetry
        case InterfaceSelection():
            scope = interface_scope(widget.criteria)
            request = InterfaceListRequest(limit=widget.limit, collector_id=collector_id)
            page = catalog.interface_list(request, basis.ports.in_scope(scope))
            more = page.total - len(page.rows)
            view = SelectionWidgetView(widget.title, criteria_view(index, widget.criteria),
                                       page.rows, page.total, more)  # fmt: skip
            return view, page.telemetry
        case DeviceSelection():
            chosen = device_scope(widget.criteria)
            sites = index.sites_at(chosen.site_id, chosen.region_id)
            found = [r for r in basis.standing.rows
                     if (d := index.devices.get(r.device_id)) and chosen.matches(d, sites)
                     ]  # fmt: skip
            rows = basis.finished(found[: widget.limit])
            view = DeviceWidgetView(widget.title, criteria_view(index, widget.criteria), rows,
                                    bucket_counts(found), len(found), len(found) - len(rows),
                                    )  # fmt: skip
            return view, basis.standing.health.telemetry
        case RankingWidget():
            return _ranking(rankings, widget, index, collector_id), OK


def _ranking(
    rankings: RankingQueries, widget: RankingWidget, index: CatalogIndex,
    collector_id: CollectorId | None,
) -> RankingWidgetView:  # fmt: skip
    """Resolve a ranking widget with the rankings page's exact computation.

    Args:
        rankings: The rankings page's service.
        widget: The widget.
        index: The inventory, for filter names.
        collector_id: The collector that a person asked for, if any.

    Returns:
        RankingWidgetView: The view.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    request = RankingRequest(RankingWindow(widget.window), widget.limit, collector_id,
                             interface_scope(widget.criteria))  # fmt: skip
    criteria = criteria_view(index, widget.criteria)
    if widget.ranking is RankingKind.UTILIZATION:
        return RankingWidgetView(widget.title, widget.ranking.value, criteria,
                                 rankings.top_utilization(request), None)  # fmt: skip
    return RankingWidgetView(widget.title, widget.ranking.value, criteria, None,
                             rankings.top_errors(request))  # fmt: skip
