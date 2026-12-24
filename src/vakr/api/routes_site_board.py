"""Every site at a glance, and our order of a site's devices (E.60, UI-008).

- ``GET /api/v1/site-summaries`` (viewer): for each site, its devices by state
  and by kind, and the names of those in trouble, from one read of the stores.
- ``POST /api/v1/sites/{uuid}/devices/order`` (operator): give the devices of a
  site their numbers and key marks, all or nothing. The body also has what the
  page showed; where a stored value differs, nothing changes and the answer is
  409 ``conflict``, so nobody undoes another person's order without a word.

There is one order for everybody. It never changes what is collected, and a
device keeps its number whoever manages its record. Writes need the CSRF token
over the cookie and are audited (SEC-018).

Dependencies:
    fastapi: Routing.
    vakr.query.site_boards: ``SiteBoards``.
    vakr.inventory.edits.site_order: The change of the order.

Safety:
    Bounded: the devices of one list (E.29), and at most 600 devices in one change.

Example:
    >>> sorted(r.path for r in router.routes)
    ['/site-summaries', '/sites/{site_uuid}/devices/order']
"""

from collections.abc import Mapping, Sequence
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from vakr.api.context import ApiContext, call, get_context
from vakr.api.edit_calls import edit_call
from vakr.api.errors import ErrorEnvelope, Responses, request_id_of
from vakr.api.principals import Orderer, Viewer
from vakr.api.responses import view_response
from vakr.api.routes_identity import principal_actor
from vakr.api.schemas_annotations import named_twice
from vakr.api.schemas_sets import SiteOrderChange, SiteOrderOut
from vakr.domain.errors import ValidationError
from vakr.domain.ids import DeviceId, SiteId
from vakr.inventory.edits.site_order import Arranged, set_site_order
from vakr.query.site_views import SiteBoardView

router = APIRouter()
Context = Annotated[ApiContext, Depends(get_context)]
WRITES: Responses = {
    404: {"model": ErrorEnvelope, "description": "no such site or device"},
    409: {
        "model": ErrorEnvelope,
        "description": "someone else changed the order, a device is at another site, or a peer",
    },
}


@router.get("/site-summaries", tags=["dashboards"], response_model=SiteBoardView,
            summary="Each site: devices by state and kind, and those in trouble")  # fmt: skip
async def summaries(_: Viewer, context: Context) -> JSONResponse:
    """Return every site at a glance.

    Args:
        _: The caller.
        context: The services.

    Returns:
        JSONResponse: ``SiteBoardView``.

    Raises:
        StorageError: If the metadata store cannot be read (503).
    """
    return view_response(await call(context.overview.boards.view))


def _places(numbers: Mapping[UUID, int | None], marked: Sequence[UUID], field: str
            ) -> dict[DeviceId, Arranged]:  # fmt: skip
    """Join the numbers and the key marks of a body.

    Args:
        numbers: Each device with its number.
        marked: Those with the mark of a key device.
        field: The body's name for the marks.

    Returns:
        dict[DeviceId, Arranged]: Each device's number and mark.

    Raises:
        ValidationError: If a marked device has no entry in ``numbers`` (422).
    """
    keys = set(marked)
    if strange := keys - numbers.keys():
        raise ValidationError(f"{field} names device {min(strange)}, which has no number or null "
                              "beside it", field=field)  # fmt: skip
    return {DeviceId(i): (n, i in keys) for i, n in numbers.items()}


@router.post("/sites/{site_uuid}/devices/order", tags=["devices"], response_model=SiteOrderOut,
             responses=WRITES, summary="Set our order of a site's devices (operator)")  # fmt: skip
async def order(request: Request, site_uuid: UUID, body: SiteOrderChange, principal: Orderer,
                context: Context) -> JSONResponse:  # fmt: skip
    """Set the numbers and the key marks of a site's devices, all or nothing.

    Args:
        request: The request.
        site_uuid: The site.
        body: Each device with its number and key mark, and what the page showed.
        principal: An operator or an administrator (``Permission.SET_ORDER``).
        context: The services.

    Returns:
        JSONResponse: ``SiteOrderOut``.

    Raises:
        NotFoundError: An unknown site or device (404).
        ValidationError: A device named twice by its UUID, or one that ``seen`` lacks (422).
        ApiError: 409 ``conflict`` when a stored value is not the one seen, or a device is at
            another site.
    """
    raw = await request.body()
    if twice := named_twice(raw):
        raise ValidationError(f"device {twice} is named twice", field="devices")
    done = await edit_call(set_site_order, context.metadata, context.clock, SiteId(site_uuid),
                           _places(body.devices, body.key, "key"),
                           _places(body.seen, body.seen_key, "seen_key"),
                           actor=principal_actor(principal),
                           request_id=request_id_of(request))  # fmt: skip
    return JSONResponse({"changed": [str(i) for i in done.changed],
                         "unchanged": [str(i) for i in done.unchanged]})  # fmt: skip
