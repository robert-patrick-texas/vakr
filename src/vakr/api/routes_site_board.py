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

Safety:
    Bounded: the devices of one list (E.29), and at most 1,000 devices in one change.

Example:
    >>> sorted(r.path for r in router.routes)
    ['/site-summaries', '/sites/{site_uuid}/devices/order']
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from vakr.api.context import ApiContext, call, get_context
from vakr.api.errors import ApiError, ErrorEnvelope, Responses
from vakr.api.principals import Orderer, Viewer
from vakr.api.responses import view_response
from vakr.api.schemas_sets import SiteOrderChange, SiteOrderOut
from vakr.query.site_views import SiteBoardView

router = APIRouter()
Context = Annotated[ApiContext, Depends(get_context)]
WRITES: Responses = {
    404: {"model": ErrorEnvelope, "description": "no such site, or a device that is not at it"},
    409: {"model": ErrorEnvelope, "description": "someone else changed the order, or a peer"},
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
        NotFoundError: An unknown site, or a device that is not at it (404).
        ApiError: 409 ``conflict`` when a stored value is not the one seen.
    """
    del request, site_uuid, body, principal, context  # the next commit stores the order
    raise ApiError(503, "unavailable", "the order of devices is not stored yet")
