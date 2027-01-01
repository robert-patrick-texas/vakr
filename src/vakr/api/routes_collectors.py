"""The collectors for admins: list them, retire one, restore one, set how one starts (E.89, E.90).

- ``GET /api/v1/collectors/records`` (admin): every collector, the retired ones too, with what it
  does now and how many devices it polls. ``GET /api/v1/collectors`` (``routes_catalog``) has those
  in use alone.
- ``POST /api/v1/collectors/{id}/retire`` and ``.../restore`` (admin): the body carries the
  ``version``, and a stale one is 409 ``conflict`` (DB-003). 409 ``refused`` says why it can't be
  done now, and what to do first.
- ``POST /api/v1/collectors/{id}/start`` (admin): what a device gets that is added later.

No endpoint adds a collector: that prints a token, so it is a command (``vakr collector add``).

The changes are audited with the caller (SEC-018), and a peer refuses them and names the primary
(MPOS-003). Over the cookie they need the CSRF token.

Dependencies:
    fastapi: Routing.
    vakr.inventory.edits.collectors: The rules.

Safety:
    Answers carry names, positions, IDs, times and counts only.

Example:
    >>> sorted({r.path for r in router.routes})[0]
    '/collectors/records'
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from vakr.api.context import ApiContext, call, get_context
from vakr.api.edit_calls import edit_call
from vakr.api.errors import ErrorEnvelope, Responses, request_id_of
from vakr.api.principals import Admin
from vakr.api.schemas_collectors import (
    CollectorChanged,
    CollectorRecord,
    CollectorRecords,
    CollectorStart,
    CollectorVersion,
)
from vakr.domain.ids import CollectorId
from vakr.inventory.edits.collectors import CollectorEditor
from vakr.query.text import display_zone

router = APIRouter(tags=["catalog"])
Context = Annotated[ApiContext, Depends(get_context)]
WRITES: Responses = {
    404: {"model": ErrorEnvelope, "description": "no such collector"},
    409: {"model": ErrorEnvelope, "description": "a stale version, or refused with the reason"},
}


def _editor(context: ApiContext) -> CollectorEditor:
    """Return the editor over the process's stores.

    Args:
        context: The services.

    Returns:
        CollectorEditor: A stateless service; cheap to build per request.

    Raises:
        None
    """
    source = context.observations
    return CollectorEditor(context.metadata, context.clock, context.history.health.last_reports,
                           source.own_ids if source is not None else tuple,
                           display_zone(context.settings.timezone),
                           context.node.peer_url, context.filed)  # fmt: skip


@router.get("/collectors/records", response_model=CollectorRecords,
            summary="Every collector, the retired ones too (admin)")  # fmt: skip
async def records(_: Admin, context: Context) -> JSONResponse:
    """List every collector with what it does now and how many devices it polls.

    Args:
        _: The administrator.
        context: The services.

    Returns:
        JSONResponse: ``CollectorRecords``.

    Raises:
        StorageError: If the store cannot be read (503).
    """
    rows = await call(_editor(context).rows)
    answer = CollectorRecords(rows=[CollectorRecord.of(r) for r in rows])
    return JSONResponse(answer.model_dump(mode="json"))


@router.post("/collectors/{collector_uuid}/retire", response_model=CollectorChanged,
             responses=WRITES,
             summary="Retire a collector (admin; carries its version)")  # fmt: skip
async def retire(request: Request, collector_uuid: UUID, body: CollectorVersion, principal: Admin,
                 context: Context) -> JSONResponse:  # fmt: skip
    """Retire a collector that is gone for good; its history stays.

    Args:
        request: The request.
        collector_uuid: The collector.
        body: The version that the administrator saw.
        principal: The administrator.
        context: The services.

    Returns:
        JSONResponse: ``CollectorChanged`` with its new name.

    Raises:
        NotFoundError: An unknown collector (404).
        ConflictError: A stale version (409).
        ApiError: 409 ``refused``: this node's own, one that still reports, or one without which
            a device would have no collector.
    """
    stored = await edit_call(_editor(context).retire, CollectorId(collector_uuid),
                             version=body.version, actor=principal.name,
                             request_id=request_id_of(request))  # fmt: skip
    return JSONResponse(CollectorChanged.of(stored).model_dump(mode="json"))


@router.post("/collectors/{collector_uuid}/restore", response_model=CollectorChanged,
             responses=WRITES,
             summary="Restore a collector (admin; carries its version)")  # fmt: skip
async def restore(request: Request, collector_uuid: UUID, body: CollectorVersion, principal: Admin,
                  context: Context) -> JSONResponse:  # fmt: skip
    """Bring a retired collector back, with its old name and its choices.

    Args:
        request: The request.
        collector_uuid: The collector.
        body: The version that the administrator saw.
        principal: The administrator.
        context: The services.

    Returns:
        JSONResponse: ``CollectorChanged``.

    Raises:
        NotFoundError: An unknown collector (404).
        ConflictError: A stale version (409).
        ApiError: 409 ``refused``: it is in use, or another one has its name.
    """
    stored = await edit_call(_editor(context).restore, CollectorId(collector_uuid),
                             version=body.version, actor=principal.name,
                             request_id=request_id_of(request))  # fmt: skip
    return JSONResponse(CollectorChanged.of(stored).model_dump(mode="json"))


@router.post(
    "/collectors/{collector_uuid}/start",
    response_model=CollectorChanged,
    responses=WRITES,
    summary="Set what a new device gets from a collector (admin; carries its version)",
)
async def start(request: Request, collector_uuid: UUID, body: CollectorStart, principal: Admin,
                context: Context) -> JSONResponse:  # fmt: skip
    """Set what a device gets from a collector when it is added later; the others keep theirs.

    Args:
        request: The request.
        collector_uuid: The collector.
        body: The mode, and the version that the administrator saw.
        principal: The administrator.
        context: The services.

    Returns:
        JSONResponse: ``CollectorChanged``.

    Raises:
        NotFoundError: An unknown collector (404).
        ConflictError: A stale version (409).
        ApiError: 409 ``refused``: it is retired, or every collector would start Off.
    """
    done = await edit_call(_editor(context).start, CollectorId(collector_uuid), body.mode,
                           version=body.version, actor=principal.name,
                           request_id=request_id_of(request))  # fmt: skip
    return JSONResponse(CollectorChanged.of(done).model_dump(mode="json"))
