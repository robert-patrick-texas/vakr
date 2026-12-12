"""Region writes: add, change, retire, and restore regions (META-014, E.41).

- ``POST /api/v1/regions`` (admin): add an API-managed region; 201.
- ``PATCH /api/v1/regions/{uuid}`` (admin): change or move it; the body
  carries the ``version`` it is based on, and a stale one is 409 ``conflict``
  (DB-003). ``"retired": false`` restores a removed region.
- ``DELETE /api/v1/regions/{uuid}`` (admin): remove it, the soft delete
  (META-009). While it holds a site or a region in use the answer is 409
  ``refused``, with the counts.

A region ``inventory.toml`` manages is 409 ``managed_by_file`` naming the file
and each field (META-008). On a peer every write is 409 ``peer_read_only``
naming the primary (MPOS-003, ``peer_guard``). Writes need the CSRF token over
the cookie and are audited with the caller (SEC-018).

Dependencies:
    fastapi: Routing.
    vakr.inventory.edits.regions: ``RegionEditor``.

Safety:
    One region per request; every read is bounded (E.41).

Example:
    >>> sorted({r.path for r in router.routes})
    ['/regions', '/regions/{region_uuid}']
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse

from vakr.api.context import ApiContext, get_context
from vakr.api.edit_calls import edit_call
from vakr.api.errors import ErrorEnvelope, Responses, request_id_of
from vakr.api.principals import Admin
from vakr.api.routes_identity import principal_actor
from vakr.api.schemas_regions import RegionCreate, RegionPatch, RegionRecordOut, region_json
from vakr.domain.ids import RegionId
from vakr.inventory.edits.regions import RegionEditor

router = APIRouter(tags=["catalog"])
Context = Annotated[ApiContext, Depends(get_context)]
NOT_FOUND: Responses = {404: {"model": ErrorEnvelope, "description": "no such region"}}
WRITES: Responses = {
    **NOT_FOUND,
    409: {"model": ErrorEnvelope,
          "description": "managed by a file, a stale version, a region in use, or a peer"},
}  # fmt: skip


def _editor(context: ApiContext) -> RegionEditor:
    """Return the region editor over the process's metadata store.

    Args:
        context: The services.

    Returns:
        RegionEditor: Stateless; cheap to build per request.

    Raises:
        None
    """
    return RegionEditor(context.metadata, context.clock)


@router.post("/regions", status_code=201, response_model=RegionRecordOut, responses=WRITES,
             summary="Add a region (admin)")  # fmt: skip
async def create(request: Request, body: RegionCreate, principal: Admin, context: Context
                 ) -> JSONResponse:  # fmt: skip
    """Create an API-managed region (SEC-018: audited with the administrator).

    Args:
        request: The request.
        body: The ``[[regions]]`` fields.
        principal: The administrator.
        context: The services.

    Returns:
        JSONResponse: 201 ``RegionRecordOut``.

    Raises:
        ApiError: 422 naming each refused field.
    """
    made = await edit_call(_editor(context).create, body.model_dump(mode="json", exclude_none=True),
                           actor=principal_actor(principal),
                           request_id=request_id_of(request))  # fmt: skip
    return JSONResponse(region_json(made), status_code=201)


@router.patch("/regions/{region_uuid}", response_model=RegionRecordOut, responses=WRITES,
              summary="Change or restore a region (admin; carries its version)")  # fmt: skip
async def change(
    request: Request, region_uuid: UUID, body: RegionPatch, principal: Admin, context: Context
) -> JSONResponse:
    """Change a region, if a file does not manage it and nobody changed it since ``version``.

    Args:
        request: The request.
        region_uuid: The region.
        body: ``version`` and the fields that change; ``null`` clears one.
        principal: The administrator.
        context: The services.

    Returns:
        JSONResponse: ``RegionRecordOut``; ``changes`` is empty when nothing changed.

    Raises:
        NotFoundError: An unknown region (404).
        ConflictError: A stale version (409).
        ApiError: 409 ``managed_by_file`` or ``refused``, or 422, naming each field.
    """
    changes = body.model_dump(mode="json", exclude_unset=True, exclude={"version"})
    made = await edit_call(_editor(context).update, RegionId(region_uuid), changes,
                           version=body.version, actor=principal_actor(principal),
                           request_id=request_id_of(request))  # fmt: skip
    return JSONResponse(region_json(made))


@router.delete("/regions/{region_uuid}", response_model=RegionRecordOut, responses=WRITES,
               summary="Remove a region (admin; soft delete; not while in use)")  # fmt: skip
async def retire(
    request: Request, region_uuid: UUID, principal: Admin, context: Context,
    version: Annotated[int | None, Query(ge=1, description="Refuse if changed since.")] = None,
) -> JSONResponse:  # fmt: skip
    """Remove a region (META-009); refused while it holds a site or a region in use (E.41).

    Args:
        request: The request.
        region_uuid: The region.
        principal: The administrator.
        context: The services.
        version: The version the removal is based on, if the caller has one.

    Returns:
        JSONResponse: ``RegionRecordOut`` of the retired region.

    Raises:
        NotFoundError: An unknown region (404).
        ConflictError: A stale version (409).
        ApiError: 409 ``managed_by_file`` or ``refused``.
    """
    made = await edit_call(_editor(context).retire, RegionId(region_uuid), version=version,
                           actor=principal_actor(principal),
                           request_id=request_id_of(request))  # fmt: skip
    return JSONResponse(region_json(made))
