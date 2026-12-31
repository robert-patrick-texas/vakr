"""The global interface list, interface detail, and interface history (12.5, 12.6, API-006).

- ``GET /api/v1/interfaces``: every interface across devices, filterable by
  site, region, tag, group, carrier, WAN, interest, and lifecycle, sorted by
  priority (the tiers of E.42, High priority first), name, traffic, or
  utilization, paged (API-005, UI-017).
- ``GET /api/v1/interfaces/{interface_uuid}``: identity, annotations, and
  current values from one position.
- ``GET /api/v1/interfaces/{interface_uuid}/history/{traffic|packets|errors|utilization}``:
  a graph over a preset or custom range, with one series per position and
  direction, never merged (MPOS-008). Each answer says which tiers it read
  (``resolutions``: native or 15-minute rollups, and the bucket width), the
  display timezone, per-point quality flags and gap markers, and whether a
  series was truncated (API-006, UI-010). A missing value is ``null``.
- ``GET /api/v1/interfaces/{interface_uuid}/history/status``: the admin/oper
  timeline of the last 7 days of the range (12.5).
- ``GET /api/v1/interfaces/history/{traffic|packets|errors}?interface=...``: one graph of
  each of 1 to 12 interfaces in one answer, for lists and sums (DASH-001, E.52).

All need the viewer role, which every role has.

Dependencies:
    fastapi: Routing.
    vakr.query: ``CatalogQueries``, ``HistoryQueries``.

Safety:
    Ranges are 1 minute to 400 days, ending at most 5 minutes ahead; at
    most 1,200 points per series (E.19, E.28, SEC-019), and at most 12
    interfaces in one request for several graphs (E.52).

Example:
    >>> any(r.path.endswith("/history/traffic") for r in router.routes)
    True
"""

from collections.abc import Awaitable, Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from vakr.api.context import ApiContext, call, get_context
from vakr.api.errors import ApiError, ErrorEnvelope, Responses
from vakr.api.interface_detail import InterfaceDetail, interface_detail
from vakr.api.paging import offset_of
from vakr.api.params import (
    DEFAULT_LIMIT,
    Collector,
    Cursor,
    Limit,
    Search,
    collector_id,
    graph_request,
    interface_list_scope,
)
from vakr.api.principals import Viewer
from vakr.api.responses import paged, view_response
from vakr.api.schemas import InterfaceListPage
from vakr.domain.ids import InterfaceId
from vakr.logic.link_state import LinkWord
from vakr.query import GraphKind, GraphRequest, InterfaceListRequest, InterfaceScope, InterfaceSort
from vakr.query.history_limits import GRAPHS_PER_REQUEST
from vakr.query.history_views import GraphBatchView, GraphView
from vakr.query.latency_views import TimelineView

router = APIRouter(tags=["interfaces"])
Context = Annotated[ApiContext, Depends(get_context)]
Graph = Annotated[GraphRequest, Depends(graph_request)]
Interfaces = Annotated[
    list[UUID],
    Query(min_length=1, max_length=GRAPHS_PER_REQUEST,
          description=f"Interface UUIDs, 1 to {GRAPHS_PER_REQUEST}; repeat the parameter."),
]  # fmt: skip
Grid = Annotated[
    bool,
    Query(description="Every series on one time grid, at most 300 points each (E.60): the grid of "
          "/devices/history/reachability for the same range and max_points."),
]  # fmt: skip
NOT_FOUND: Responses = {404: {"model": ErrorEnvelope, "description": "no such interface"}}


def missing(interface_uuid: UUID) -> ApiError:
    """Build the 404 for an unknown interface.

    Args:
        interface_uuid: The UUID asked for.

    Returns:
        ApiError: 404 ``not_found``.

    Raises:
        None
    """
    return ApiError(404, "not_found", f"no interface {interface_uuid}")


@router.get("/interfaces", response_model=InterfaceListPage, summary="All interfaces")
async def interfaces(
    _: Viewer,
    context: Context,
    scope: Annotated[InterfaceScope, Depends(interface_list_scope)],
    search: Search = "",
    sort: InterfaceSort = InterfaceSort.PRIORITY,
    state: Annotated[
        LinkWord | None, Query(description="Only ports in this state (`link.word`).")
    ] = None,
    collector: Collector = None,
    limit: Limit = DEFAULT_LIMIT,
    cursor: Cursor = None,
) -> JSONResponse:
    """Return one page of the global interface list.

    Args:
        _: The caller (operator or admin).
        context: The services.
        scope: Site, region, tag, group, carrier, WAN, interest, lifecycle, not yet classified.
        search: Substring of device, interface, alias, description, carrier, circuit, or site.
        sort: ``priority``, ``attention``, ``name``, or a measured order (E.59 #7, #9).
        state: Only the ports that the shown position has in this state.
        collector: Position whose current values to show.
        limit: Page size.
        cursor: ``page.next_cursor`` of the previous page.

    Returns:
        JSONResponse: ``InterfaceListPage``.

    Raises:
        ValidationError: If a bound is broken (422).
    """
    request = InterfaceListRequest(search, scope, sort, offset_of(cursor), limit,
                                   collector_id(collector), state)  # fmt: skip
    view = await call(context.overview.catalog.interface_list, request)
    return view_response(paged(InterfaceListPage, view, view.limit, view.total, view.next_offset))


@router.get(
    "/interfaces/{interface_uuid}",
    response_model=InterfaceDetail,
    responses=NOT_FOUND,
    summary="Interface identity, annotations, and current values",
)
async def interface(
    interface_uuid: UUID, _: Viewer, context: Context, collector: Collector = None
) -> JSONResponse:
    """Return one interface.

    Args:
        interface_uuid: The interface.
        _: The caller.
        context: The services.
        collector: Position whose current values to show.

    Returns:
        JSONResponse: ``InterfaceDetail``.

    Raises:
        ApiError: 404 for an unknown interface.
    """
    found = await call(interface_detail, context, InterfaceId(interface_uuid),
                       collector_id(collector))  # fmt: skip
    if found is None:
        raise missing(interface_uuid)
    return view_response(found)


@router.get(
    "/interfaces/{interface_uuid}/history/status",
    response_model=TimelineView,
    responses=NOT_FOUND,
    summary="Admin/oper status timeline (last 7 days of the range)",
)
async def status_history(
    interface_uuid: UUID, _: Viewer, context: Context, request: Graph
) -> JSONResponse:
    """Return the interface's status timeline from one position.

    Args:
        interface_uuid: The interface.
        _: The caller.
        context: The services.
        request: Range and position.

    Returns:
        JSONResponse: ``TimelineView``.

    Raises:
        ApiError: 404 for an unknown interface.
    """
    view = await call(context.history.interface_timeline, InterfaceId(interface_uuid), request)
    if view is None:
        raise missing(interface_uuid)
    return view_response(view)


def _graph_route(kind: GraphKind) -> Callable[..., Awaitable[JSONResponse]]:
    """Build the history endpoint of one graph kind.

    Args:
        kind: Traffic, packets, errors, or utilization.

    Returns:
        Callable: The endpoint.

    Raises:
        None
    """

    async def graph(
        interface_uuid: UUID, _: Viewer, context: Context, request: Graph
    ) -> JSONResponse:
        """Return one graph of the interface (API-006, MPOS-008).

        Args:
            interface_uuid: The interface.
            _: The caller.
            context: The services.
            request: Range, source, point cap, and optional position.

        Returns:
            JSONResponse: ``GraphView`` with resolutions, zone, quality, truncation.

        Raises:
            ApiError: 404 for an unknown interface.
        """
        view = await call(context.history.interface_graph, InterfaceId(interface_uuid), kind,
                          request)  # fmt: skip
        if view is None:
            raise missing(interface_uuid)
        return view_response(view)

    graph.__name__ = f"{kind.value}_history"
    return graph


def _graphs_route(kind: GraphKind) -> Callable[..., Awaitable[JSONResponse]]:
    """Build the history endpoint of one graph kind for several interfaces.

    Args:
        kind: Traffic, packets, or errors.

    Returns:
        Callable: The endpoint.

    Raises:
        None
    """

    async def graphs(
        _: Viewer, context: Context, request: Graph, interface: Interfaces, grid: Grid = False
    ) -> JSONResponse:
        """Return one graph of each of several interfaces (DASH-001, E.52).

        Args:
            _: The caller.
            context: The services.
            request: Range, source, point cap, and optional position of every graph.
            interface: The interfaces, in the order the answer keeps.
            grid: Put every series on one time grid, as the pings of several devices are.

        Returns:
            JSONResponse: ``GraphBatchView``; an interface that does not exist is in ``missing``.

        Raises:
            ValidationError: If a bound is broken (422).
        """
        ids = [InterfaceId(i) for i in interface]
        view = await call(context.history.sets.graphs, ids, kind, request, grid=grid)
        return view_response(view)

    graphs.__name__ = f"{kind.value}_histories"
    return graphs


for _kind in (GraphKind.TRAFFIC, GraphKind.PACKETS, GraphKind.ERRORS):
    router.add_api_route(
        f"/interfaces/history/{_kind.value}",
        _graphs_route(_kind),
        methods=["GET"],
        response_model=GraphBatchView,
        summary=f"{_kind.value.capitalize()} graphs of 1 to {GRAPHS_PER_REQUEST} interfaces, "
        "in one answer",
    )

for _kind in GraphKind:
    router.add_api_route(
        f"/interfaces/{{interface_uuid}}/history/{_kind.value}",
        _graph_route(_kind),
        methods=["GET"],
        response_model=GraphView,
        responses=NOT_FOUND,
        summary=f"{_kind.value.capitalize()} graph, one series per position",
    )
