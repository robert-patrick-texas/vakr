"""Change many devices at once: their site, their state, how a collector polls them, or their end.

- ``POST /api/v1/devices/move`` and ``/devices/retire`` (admin), and
  ``/devices/state`` and ``/devices/collector`` (operator): give 1 to 500
  devices one site, one state or one collector's mode, or retire them, all or
  nothing and without a version (E.37, E.44, E.88).
- A device whose owner decides the field refuses the whole change with 409
  ``managed_by_file``. A file and hirdir decide the site and the end;
  a file decides how a collector polls its devices (ADR-042); vakr's own state is
  open on every device (ADR-040).

Writes need the CSRF token over the cookie, are refused on a peer
(``peer_guard``), and are audited with the caller (SEC-018).

Dependencies:
    fastapi: Routing.
    vakr.inventory.edits.device_bulk: ``DeviceBulkEditor``.

Safety:
    Bounded: 1 to 500 devices. Answers hold UUIDs only.

Example:
    >>> sorted({r.path for r in router.routes})
    ['/devices/collector', '/devices/move', '/devices/retire', '/devices/state']
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from vakr.api.context import ApiContext, get_context
from vakr.api.edit_calls import edit_call
from vakr.api.errors import request_id_of
from vakr.api.principals import Admin, Operator
from vakr.api.routes_identity import principal_actor
from vakr.api.routes_inventory import WRITES
from vakr.api.schemas_sites import (
    BulkOut,
    DeviceCollectors,
    DeviceMove,
    DeviceSelection,
    DeviceStates,
    bulk_json,
)
from vakr.auth import Permission, allows
from vakr.domain.enums import AdminState
from vakr.domain.ids import DeviceId
from vakr.inventory.edits.device_bulk import DeviceBulkEditor

router = APIRouter(tags=["devices"])
Context = Annotated[ApiContext, Depends(get_context)]


def _editor(context: ApiContext) -> DeviceBulkEditor:
    """Return the bulk editor over the process's metadata store.

    Args:
        context: The services.

    Returns:
        DeviceBulkEditor: Stateless; cheap to build per request.

    Raises:
        None
    """
    return DeviceBulkEditor(context.metadata, context.clock, context.inventory_checks,
                            context.upstream)  # fmt: skip


@router.post("/devices/move", response_model=BulkOut, responses=WRITES,
             summary="Give many devices one site, or none (admin; all or nothing)")  # fmt: skip
async def move(request: Request, body: DeviceMove, principal: Admin, context: Context
               ) -> JSONResponse:  # fmt: skip
    """Move 1 to 500 devices to one site in one change (META-006, E.37).

    Args:
        request: The request.
        body: The devices and the site's name, ``null`` for no site.
        principal: The administrator.
        context: The services.

    Returns:
        JSONResponse: ``BulkOut``.

    Raises:
        NotFoundError: An unknown device (404).
        ValidationError: A repeated device (422).
        ApiError: 409 ``managed_by_file`` naming ``devices[n]``, or 422 by field.
    """
    done = await edit_call(_editor(context).move, [DeviceId(i) for i in body.devices], body.site,
                           actor=principal_actor(principal),
                           request_id=request_id_of(request))  # fmt: skip
    return JSONResponse(bulk_json(done))


@router.post("/devices/state", response_model=BulkOut, responses=WRITES,
             summary="Set vakr's own state of many devices (operator; all or nothing)")  # fmt: skip
async def set_states(request: Request, body: DeviceStates, principal: Operator,
                     context: Context) -> JSONResponse:  # fmt: skip
    """Give 1 to 500 devices one state in one change: Active, Maintenance, Ping or Disabled (E.44).

    Args:
        request: The request.
        body: The devices and the state.
        principal: An operator or an admin (ADR-040).
        context: The services.

    Returns:
        JSONResponse: ``BulkOut``.

    Raises:
        NotFoundError: An unknown device (404).
        ValidationError: A repeated device (422).
        ApiError: 409 ``managed_by_file`` naming ``devices[n]``, or 422 by field.
    """
    done = await edit_call(_editor(context).set_state, [DeviceId(i) for i in body.devices],
                           AdminState(body.admin_state), actor=principal_actor(principal),
                           request_id=request_id_of(request),
                           restore=allows(principal.role, Permission.ADMINISTER))  # fmt: skip
    return JSONResponse(bulk_json(done))


@router.post("/devices/collector", response_model=BulkOut, responses=WRITES,
             summary="Set how a collector polls devices (operator; all or nothing)")  # fmt: skip
async def set_collector(request: Request, body: DeviceCollectors, principal: Operator,
                        context: Context) -> JSONResponse:  # fmt: skip
    """Set one collector to On, Ping only or Off for 1 to 500 devices (MPOS-009, E.88).

    Args:
        request: The request.
        body: The devices, the collector, and the mode.
        principal: An operator or an admin (ADR-042).
        context: The services.

    Returns:
        JSONResponse: ``BulkOut``.

    Raises:
        NotFoundError: An unknown device (404).
        ValidationError: An unknown collector or a repeated device (422).
        ApiError: 409 ``managed_by_file`` naming ``devices[n]``, or 422 by field.
    """
    done = await edit_call(_editor(context).set_collector, [DeviceId(i) for i in body.devices],
                           body.collector, body.mode, actor=principal_actor(principal),
                           request_id=request_id_of(request),
                           restore=allows(principal.role, Permission.ADMINISTER))  # fmt: skip
    return JSONResponse(bulk_json(done))


@router.post("/devices/retire", response_model=BulkOut, responses=WRITES,
             summary="Retire many devices (admin; soft delete; all or nothing)")  # fmt: skip
async def retire_many(request: Request, body: DeviceSelection, principal: Admin,
                      context: Context) -> JSONResponse:  # fmt: skip
    """Retire 1 to 500 devices in one change (META-009, E.37).

    Args:
        request: The request.
        body: The devices.
        principal: The administrator.
        context: The services.

    Returns:
        JSONResponse: ``BulkOut``.

    Raises:
        NotFoundError: An unknown device (404).
        ValidationError: A repeated device (422).
        ApiError: 409 ``managed_by_file`` naming ``devices[n]``.
    """
    done = await edit_call(_editor(context).retire, [DeviceId(i) for i in body.devices],
                           actor=principal_actor(principal),
                           request_id=request_id_of(request))  # fmt: skip
    return JSONResponse(bulk_json(done))
