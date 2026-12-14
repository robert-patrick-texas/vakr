"""Site management: read one site's record, add, change, remove, and restore sites (META-006, E.37).

- ``GET /api/v1/sites/{uuid}`` (operator): the editable record, with the
  number of devices that name the site, ``managed_by``, and ``editable``.
- ``POST /api/v1/sites`` (admin): add an API-managed site; 201.
- ``PATCH /api/v1/sites/{uuid}`` (admin): change it; the body carries the
  ``version`` it is based on, and a stale one is 409 ``conflict`` (DB-003).
  ``"retired": false`` restores a removed site.
- ``DELETE /api/v1/sites/{uuid}`` (admin): remove it, the soft delete
  (META-009). While any device, retired ones included, names the site the
  answer is 409 ``refused`` (the owner's decision of 2026-11-26).

The list is ``GET /api/v1/sites`` (``routes_catalog``). A site
``inventory.toml`` manages is 409 ``managed_by_file`` naming the file and
each field (META-008). On a peer every write is 409 ``peer_read_only``
naming the primary (MPOS-003, ``peer_guard``). Writes need the CSRF token
over the cookie and are audited with the caller (SEC-018).

Dependencies:
    fastapi: Routing.
    vakr.inventory.edits.sites: ``SiteEditor``.

Safety:
    One site per request; every read is bounded (E.26).

Example:
    >>> sorted({r.path for r in router.routes})
    ['/sites', '/sites/{site_uuid}']
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse

from vakr.api.context import ApiContext, call, get_context
from vakr.api.edit_calls import edit_call
from vakr.api.errors import ApiError, ErrorEnvelope, Responses, request_id_of
from vakr.api.principals import Admin, Viewer
from vakr.api.routes_identity import principal_actor
from vakr.api.schemas_sites import SiteCreate, SitePatch, SiteRecordOut, site_json
from vakr.domain.ids import SiteId
from vakr.inventory.edits.sites import SiteEditor

router = APIRouter(tags=["catalog"])
Context = Annotated[ApiContext, Depends(get_context)]
NOT_FOUND: Responses = {404: {"model": ErrorEnvelope, "description": "no such site"}}
WRITES: Responses = {
    **NOT_FOUND,
    409: {"model": ErrorEnvelope,
          "description": "managed by a file, a stale version, devices at the site, or a peer"},
}  # fmt: skip


def _editor(context: ApiContext) -> SiteEditor:
    """Return the site editor over the process's metadata store.

    Args:
        context: The services.

    Returns:
        SiteEditor: Stateless; cheap to build per request.

    Raises:
        None
    """
    return SiteEditor(context.metadata, context.clock, context.upstream)


@router.get("/sites/{site_uuid}", response_model=SiteRecordOut, responses=NOT_FOUND,
            summary="A site's editable record")  # fmt: skip
async def record(site_uuid: UUID, _: Viewer, context: Context) -> JSONResponse:
    """Return the site's fields, its device count, the owner, and the version.

    Args:
        site_uuid: The site.
        _: The caller.
        context: The services.

    Returns:
        JSONResponse: ``SiteRecordOut``.

    Raises:
        ApiError: 404 for an unknown site.
    """
    found = await call(_editor(context).get, SiteId(site_uuid))
    if found is None:
        raise ApiError(404, "not_found", f"no site {site_uuid}")
    return JSONResponse(site_json(found))


@router.post("/sites", status_code=201, response_model=SiteRecordOut, responses=WRITES,
             summary="Add a site (admin)")  # fmt: skip
async def create(request: Request, body: SiteCreate, principal: Admin, context: Context
                 ) -> JSONResponse:  # fmt: skip
    """Create an API-managed site (SEC-018: audited with the administrator).

    Args:
        request: The request.
        body: The ``[[sites]]`` fields.
        principal: The administrator.
        context: The services.

    Returns:
        JSONResponse: 201 ``SiteRecordOut``.

    Raises:
        ApiError: 422 naming each refused field.
    """
    made = await edit_call(_editor(context).create, body.model_dump(mode="json", exclude_none=True),
                           actor=principal_actor(principal),
                           request_id=request_id_of(request))  # fmt: skip
    return JSONResponse(site_json(made), status_code=201)


@router.patch("/sites/{site_uuid}", response_model=SiteRecordOut, responses=WRITES,
              summary="Change or restore a site (admin; carries its version)")  # fmt: skip
async def change(
    request: Request, site_uuid: UUID, body: SitePatch, principal: Admin, context: Context
) -> JSONResponse:
    """Change a site, if a file does not manage it and nobody changed it since ``version``.

    Args:
        request: The request.
        site_uuid: The site.
        body: ``version`` and the fields that change; ``null`` clears one.
        principal: The administrator.
        context: The services.

    Returns:
        JSONResponse: ``SiteRecordOut``; ``changes`` is empty when nothing changed.

    Raises:
        NotFoundError: An unknown site (404).
        ConflictError: A stale version (409).
        ApiError: 409 ``managed_by_file`` or ``refused``, or 422, naming each field.
    """
    changes = body.model_dump(mode="json", exclude_unset=True, exclude={"version"})
    made = await edit_call(_editor(context).update, SiteId(site_uuid), changes,
                           version=body.version, actor=principal_actor(principal),
                           request_id=request_id_of(request))  # fmt: skip
    return JSONResponse(site_json(made))


@router.delete("/sites/{site_uuid}", response_model=SiteRecordOut, responses=WRITES,
               summary="Remove a site (admin; soft delete; not while devices remain)")  # fmt: skip
async def retire(
    request: Request, site_uuid: UUID, principal: Admin, context: Context,
    version: Annotated[int | None, Query(ge=1, description="Refuse if changed since.")] = None,
) -> JSONResponse:  # fmt: skip
    """Remove a site (META-009); refused while any device names it (E.37).

    Args:
        request: The request.
        site_uuid: The site.
        principal: The administrator.
        context: The services.
        version: The version the removal is based on, if the caller has one.

    Returns:
        JSONResponse: ``SiteRecordOut`` of the retired site.

    Raises:
        NotFoundError: An unknown site (404).
        ConflictError: A stale version (409).
        ApiError: 409 ``managed_by_file`` or ``refused``.
    """
    made = await edit_call(_editor(context).retire, SiteId(site_uuid), version=version,
                           actor=principal_actor(principal),
                           request_id=request_id_of(request))  # fmt: skip
    return JSONResponse(site_json(made))
