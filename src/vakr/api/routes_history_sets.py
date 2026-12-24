"""History of several devices or interfaces in one answer (E.60, API-006, MPOS-008).

- ``GET /api/v1/devices/history/reachability?device=...``: the pings of 1 to
  24 devices on one time grid, at most 300 points for each series.
  ``GET /api/v1/interfaces/history/traffic`` with ``grid=true`` uses the same grid
  for the same range and ``max_points``, so the graphs line up.
- ``GET /api/v1/interfaces/history/volume?interface=...``: the octets of 1 to 12
  interfaces over a window of at most 90 days, and the minutes that were not
  measured.

Both need the viewer role, which every role has.

Dependencies:
    fastapi: Routing.
    vakr.query.history_sets: ``SetHistory``.

Safety:
    Bounded by the subjects, the points and the span of a request.

Example:
    >>> sorted(r.path for r in router.routes)
    ['/devices/history/reachability', '/interfaces/history/volume']
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from vakr.api.context import ApiContext, call, get_context
from vakr.api.params import graph_request
from vakr.api.principals import Viewer
from vakr.api.responses import view_response
from vakr.api.routes_interfaces import Interfaces
from vakr.domain.ids import DeviceId, InterfaceId
from vakr.query import GraphRequest
from vakr.query.history_limits import DEVICES_PER_REQUEST, GRAPHS_PER_REQUEST
from vakr.query.latency_views import LatencyBatchView
from vakr.query.volume_views import VolumeBatchView

router = APIRouter()
Context = Annotated[ApiContext, Depends(get_context)]
Graph = Annotated[GraphRequest, Depends(graph_request)]
Devices = Annotated[
    list[UUID],
    Query(min_length=1, max_length=DEVICES_PER_REQUEST,
          description=f"Device UUIDs, 1 to {DEVICES_PER_REQUEST}; repeat the parameter."),
]  # fmt: skip


@router.get(
    "/devices/history/reachability",
    tags=["devices"],
    response_model=LatencyBatchView,
    summary=f"Latency, loss and jitter of 1 to {DEVICES_PER_REQUEST} devices, on one time grid",
)
async def reachabilities(
    _: Viewer, context: Context, request: Graph, device: Devices
) -> JSONResponse:
    """Return the reachability graphs of several devices on one time grid (E.60).

    Args:
        _: The caller.
        context: The services.
        request: Range (at most 7 days), source, point cap (at most 300), and position.
        device: The devices.

    Returns:
        JSONResponse: ``LatencyBatchView``.

    Raises:
        ValidationError: If a bound is broken (422).
    """
    ids = [DeviceId(d) for d in device]
    return view_response(await call(context.history.sets.reachability, ids, request))


@router.get(
    "/interfaces/history/volume",
    tags=["interfaces"],
    response_model=VolumeBatchView,
    summary=f"Octets in and out of 1 to {GRAPHS_PER_REQUEST} interfaces over a window",
)
async def volumes(
    _: Viewer, context: Context, request: Graph, interface: Interfaces
) -> JSONResponse:
    """Return the traffic volume of several interfaces (E.60).

    Args:
        _: The caller.
        context: The services.
        request: Range (at most 90 days) and position; the source and the point cap have
            no effect.
        interface: The interfaces.

    Returns:
        JSONResponse: ``VolumeBatchView``.

    Raises:
        ValidationError: If a bound is broken (422).
    """
    ids = [InterfaceId(i) for i in interface]
    return view_response(await call(context.history.sets.volumes, ids, request))
