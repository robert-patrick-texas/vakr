"""Latency against usual, for a set of devices (E.60, MPOS-008).

- ``GET /api/v1/latency``: delay, loss and jitter now, the lowest and the
  highest delay of 24 hours, the usual delay and jitter, and whether the
  device is far from usual, for each collector apart. It takes the filters of
  ``GET /api/v1/devices``, or up to 100 devices by ID. ``counts`` covers every
  device that the filters take, so a plot that draws only what stands out can say
  how many are within their usual.

Needs the viewer role, which every role has.

Dependencies:
    fastapi: Routing.
    vakr.query.delays: ``DelayQueries``.

Safety:
    Bounded by the device list's own bound and a page of at most 500 rows (E.19, E.29).
    Trouble with telemetry is told inside the 200 answer, never as a device that is down.

Example:
    >>> [r.path for r in router.routes]
    ['/latency']
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from vakr.api.context import ApiContext, call, get_context
from vakr.api.paging import offset_of
from vakr.api.params import DEFAULT_LIMIT, Cursor, Limit, Search, device_scope
from vakr.api.params_devices import DeviceFilter, device_filter
from vakr.api.principals import Viewer
from vakr.api.responses import next_offset, paged, view_response
from vakr.api.schemas_sets import DelayPage
from vakr.domain.ids import DeviceId
from vakr.query import DeviceListRequest, DeviceScope
from vakr.query.delay_views import DelayRequest, DelaySort, PerSite

MAX_NAMED = 100
"""Devices one request names by ID (E.60)."""

router = APIRouter(tags=["devices"])
Context = Annotated[ApiContext, Depends(get_context)]
Named = Annotated[
    list[UUID],
    Query(max_length=MAX_NAMED,
          description=f"Only these devices, up to {MAX_NAMED}; repeat the parameter."),
]  # fmt: skip


def delay_choice(
    device: Named = [],  # noqa: B006 - FastAPI copies it
    sort: Annotated[
        DelaySort, Query(description="unusual: the worst first; delay: the highest first; name.")
    ] = DelaySort.UNUSUAL,
    stands_out: Annotated[
        bool,
        Query(description="Only devices with no answer, a loss, far from usual, or high jitter."),
    ] = False,
    per_site: Annotated[
        PerSite,
        Query(
            description="one: the first in our order that has a delay now, key devices first; "
            "two: the best and worst two; all."
        ),
    ] = PerSite.ALL,
) -> DelayRequest:
    """Read what the latency answer has beside the device list's own filters.

    Args:
        device: Only these devices.
        sort: The order.
        stands_out: Only devices that stand out.
        per_site: How many devices of each site.

    Returns:
        DelayRequest: The choice, with the default list request.

    Raises:
        None
    """
    named = frozenset(DeviceId(d) for d in device) if device else None
    return DelayRequest(devices=named, sort=sort, stands_out=stands_out, per_site=per_site)


@router.get("/latency", response_model=DelayPage, summary="Latency now against usual (E.60)")
async def latency(
    _: Viewer,
    context: Context,
    scope: Annotated[DeviceScope | None, Depends(device_scope)],
    filters: Annotated[DeviceFilter, Depends(device_filter)],
    choice: Annotated[DelayRequest, Depends(delay_choice)],
    search: Search = "",
    limit: Limit = DEFAULT_LIMIT,
    cursor: Cursor = None,
) -> JSONResponse:
    """Return delay now against usual, for each collector apart.

    Args:
        _: The caller.
        context: The services.
        scope: Place, tag, group, circuit, operator, state, or ``hid`` filter, if any.
        filters: Bucket, retired and freshness filters; ``collector`` leaves out what every
            other collector saw.
        choice: Devices by ID, the order, and which devices to keep.
        search: Substring of name, address, site, or tag.
        limit: Page size.
        cursor: ``page.next_cursor`` of the previous page.

    Returns:
        JSONResponse: ``DelayPage``.

    Raises:
        ValidationError: If a bound is broken (422).
    """
    listed = DeviceListRequest(search, filters.buckets, offset=offset_of(cursor), limit=limit,
                               include_retired=filters.include_retired,
                               freshness=filters.freshness,
                               collector=filters.collector, states=filters.states,
                               reached_by_one=filters.reached_by_one,
                               not_on_everywhere=filters.not_on_everywhere)  # fmt: skip
    request = DelayRequest(listed, choice.devices, choice.sort, choice.stands_out, choice.per_site)
    view = await call(context.overview.delays.view, scope, request)
    following = next_offset(view.offset, view.limit, view.total)
    return view_response(paged(DelayPage, view, view.limit, view.total, following))
