"""The display settings of the latency views: read by everybody, changed by an admin (E.60).

- ``GET /api/v1/settings/display`` (viewer): which moves from the usual delay
  count, and the most shadows of a view.
- ``PATCH /api/v1/settings/display`` (admin): change them; the body carries the
  ``version`` it is based on, and a stale one is 409 ``conflict`` (DB-003).

A change is audited with the admin's name (SEC-018), and over the cookie it
needs the CSRF token. On a peer it is 409 ``peer_read_only`` (MPOS-003).

Dependencies:
    fastapi: Routing.
    vakr.dashboards.display: The read and the change.

Safety:
    Two choices from fixed lists.

Example:
    >>> {r.path for r in router.routes}
    {'/settings/display'}
"""

from dataclasses import replace
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from vakr.api.context import ApiContext, call, get_context
from vakr.api.errors import ErrorEnvelope, Responses, request_id_of
from vakr.api.principals import Admin, Viewer
from vakr.api.routes_identity import principal_actor
from vakr.api.schemas_sets import DisplayOut, DisplayPatch
from vakr.dashboards.display import change_display, read_display

router = APIRouter(tags=["dashboards"])
Context = Annotated[ApiContext, Depends(get_context)]
WRITES: Responses = {409: {"model": ErrorEnvelope, "description": "a stale version, or a peer"}}


@router.get("/settings/display", response_model=DisplayOut,
            summary="Which moves count, and the most shadows")  # fmt: skip
async def display(_: Viewer, context: Context) -> JSONResponse:
    """Return the display settings.

    Args:
        _: The caller.
        context: The services.

    Returns:
        JSONResponse: ``DisplayOut``.

    Raises:
        StorageError: If the metadata store cannot be read (503).
    """
    found = await call(read_display, context.metadata)
    return JSONResponse(DisplayOut.of(found).model_dump(mode="json"))


@router.patch("/settings/display", response_model=DisplayOut, responses=WRITES,
              summary="Change the display settings (admin; carries their version)")  # fmt: skip
async def change(
    request: Request, body: DisplayPatch, principal: Admin, context: Context
) -> JSONResponse:
    """Change the display settings, if nobody changed them since ``version``.

    Args:
        request: The request.
        body: ``version`` and the fields that change.
        principal: The administrator.
        context: The services.

    Returns:
        JSONResponse: ``DisplayOut`` after the change.

    Raises:
        ConflictError: A stale version (409).
    """
    had = await call(read_display, context.metadata)
    wanted = replace(had, moves=body.moves or had.moves, shadows=body.shadows or had.shadows,
                     version=body.version)  # fmt: skip
    new = await call(change_display, context.metadata, context.clock, wanted,
                     actor=principal_actor(principal),
                     request_id=request_id_of(request))  # fmt: skip
    return JSONResponse(DisplayOut.of(new).model_dump(mode="json"))
