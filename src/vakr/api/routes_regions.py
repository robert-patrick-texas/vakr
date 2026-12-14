"""Regions: the list, one record, and the writes (META-014, E.41).

- ``GET /api/v1/regions`` (operator): every region, retired ones included, in
  name-ordered pages with stable keyset cursors (API-005), from the inventory
  index. A UUID from it is the ``region`` filter of the lists, the rankings
  and their export.
- ``GET /api/v1/regions/{uuid}`` (operator): the editable record.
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
    vakr.query: The inventory index, for the list.

Safety:
    One page or one region per request; every read is bounded (E.19, E.41).

Example:
    >>> sorted({r.path for r in router.routes})
    ['/regions', '/regions/{region_uuid}']
"""

from collections import Counter
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse

from vakr.api.context import ApiContext, call, get_context
from vakr.api.edit_calls import edit_call
from vakr.api.errors import ApiError, ErrorEnvelope, Responses, request_id_of
from vakr.api.paging import PageInfo
from vakr.api.params import DEFAULT_LIMIT, Cursor, Limit
from vakr.api.principals import Admin, Viewer
from vakr.api.routes_identity import principal_actor
from vakr.api.schemas_regions import (
    RegionCreate,
    RegionPage,
    RegionPatch,
    RegionRecordOut,
    region_json,
    region_out,
)
from vakr.domain.ids import RegionId
from vakr.domain.paging import PageRequest, paginate
from vakr.domain.regions import join_path
from vakr.inventory.edits.region_writes import RegionRecord
from vakr.inventory.edits.regions import RegionEditor
from vakr.query import to_jsonable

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
    return RegionEditor(context.metadata, context.clock, context.upstream)


def regions_page(context: ApiContext, page: PageRequest) -> dict[str, Any]:
    """Read one page of regions (blocking).

    The paths and the counts come from the inventory index, which is read again
    after every metadata change, so a page never reads every site.

    Args:
        context: The services.
        page: Limit and cursor.

    Returns:
        dict[str, Any]: The ``RegionPage`` JSON object.

    Raises:
        ValidationError: If the cursor is not valid.
        StorageError: If the metadata store cannot be read.
    """
    index = context.overview.catalog.inventory()
    tree = index.regions
    found = paginate(tree.regions, lambda r: (r.name, str(r.id)), page)
    sites = Counter(s.region_id for s in index.sites.values() if not s.retired)
    inner = Counter(r.parent_id for r in tree.regions if not r.retired)
    items = [region_out(RegionRecord(r, join_path(tree.names(r.id)), tree.ref(r.parent_id),
                                     sites[r.id], inner[r.id]))
             for r in found.items]  # fmt: skip
    paging = PageInfo(page.limit, found.total, found.next_cursor)
    return {"items": items, "page": to_jsonable(paging)}


@router.get("/regions", response_model=RegionPage, summary="Regions")
async def regions(
    _: Viewer, context: Context, limit: Limit = DEFAULT_LIMIT, cursor: Cursor = None
) -> JSONResponse:
    """Return a page of regions.

    Args:
        _: The caller (operator or admin).
        context: The services.
        limit: Page size.
        cursor: ``page.next_cursor`` of the previous page.

    Returns:
        JSONResponse: ``RegionPage``.

    Raises:
        ValidationError: If the cursor is not valid (422).
    """
    return JSONResponse(await call(regions_page, context, PageRequest(limit, cursor)))


@router.get("/regions/{region_uuid}", response_model=RegionRecordOut, responses=NOT_FOUND,
            summary="A region's editable record")  # fmt: skip
async def record(region_uuid: UUID, _: Viewer, context: Context) -> JSONResponse:
    """Return the region's fields, what is in it, the owner, and the version.

    Args:
        region_uuid: The region.
        _: The caller.
        context: The services.

    Returns:
        JSONResponse: ``RegionRecordOut``.

    Raises:
        ApiError: 404 for an unknown region.
    """
    found = await call(_editor(context).get, RegionId(region_uuid))
    if found is None:
        raise ApiError(404, "not_found", f"no region {region_uuid}")
    return JSONResponse(region_json(found))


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
