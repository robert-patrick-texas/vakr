"""A device's hardware: what it reports, beside what hirdir declares (ADR-038, E.46).

- ``GET /api/v1/devices/{device_uuid}/hardware``: the system group, the
  chassis and stack entries, the observed form beside the declared ``form``,
  a stack's members, the observed vendor, PID and serial number, hirdir's
  declared hardware, each difference between the two, and a stack's ports. A
  missing value is ``null``, and ``reasons`` says why (DISC-008).
- ``GET /api/v1/devices/{device_uuid}/hardware/history``: the changes of
  what the device reports, newest first, at most 200 (E.46 #8, #63).

It needs the viewer role, which every role has.

Dependencies:
    fastapi: Routing.
    vakr.query.hardware: The read and the view.

Safety:
    Read-only, and bounded to one device: a few dozen values, or 200 changes
    (E.46). Text a device reports is bounded by the store and sent as JSON text.

Example:
    >>> [r.path for r in router.routes]
    ['/devices/{device_uuid}/hardware', '/devices/{device_uuid}/hardware/history']
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from vakr.api.context import ApiContext, call, get_context
from vakr.api.principals import Viewer
from vakr.api.responses import view_response
from vakr.api.routes_devices import NOT_FOUND, missing
from vakr.query.hardware import read_hardware
from vakr.query.hardware_history import HardwareHistory, read_hardware_history
from vakr.query.hardware_views import HardwareView

router = APIRouter(tags=["devices"])
Context = Annotated[ApiContext, Depends(get_context)]


@router.get(
    "/devices/{device_uuid}/hardware",
    response_model=HardwareView,
    responses=NOT_FOUND,
    summary="A device's hardware, observed and declared",
)
async def hardware(device_uuid: UUID, _: Viewer, context: Context) -> JSONResponse:
    """Return what the device reports of its hardware, beside what hirdir declares.

    Args:
        device_uuid: The device.
        _: The caller.
        context: The services.

    Returns:
        JSONResponse: ``HardwareView``.

    Raises:
        ApiError: 404 for an unknown device.
    """
    view = await call(read_hardware, context.metadata, str(device_uuid))
    if view is None:
        raise missing(device_uuid)
    return view_response(view)


@router.get(
    "/devices/{device_uuid}/hardware/history",
    response_model=HardwareHistory,
    responses=NOT_FOUND,
    summary="A device's hardware changes, newest first",
)
async def hardware_history(device_uuid: UUID, _: Viewer, context: Context) -> JSONResponse:
    """Return the changes of what the device reports, newest first (E.46 #63).

    The history has a route of its own: the view stays small for each refresh
    of the device page, and only a reader that asks gets up to 200 changes.

    Args:
        device_uuid: The device.
        _: The caller.
        context: The services.

    Returns:
        JSONResponse: ``HardwareHistory``.

    Raises:
        ApiError: 404 for an unknown device.
    """
    found = await call(read_hardware_history, context.metadata, str(device_uuid))
    if found is None:
        raise missing(device_uuid)
    return view_response(found)
