"""Custom pages: list, define, change, delete, and view (UI-004, DASH-007, DASH-T06, ADR-041).

The routes keep the word dashboard; the web pages say page.

- ``GET /api/v1/dashboards`` (viewer): dashboards by name, paged.
- ``POST /api/v1/dashboards`` (operator): create one; 201 with the definition.
- ``GET /api/v1/dashboards/{uuid}`` (viewer): the definition.
- ``PATCH /api/v1/dashboards/{uuid}`` (operator): change it; the body carries
  the ``version`` the change is based on, and a stale one is 409
  ``conflict`` (DB-003): reload and apply the change again.
- ``DELETE /api/v1/dashboards/{uuid}`` (operator): delete it; 204.
- ``GET /api/v1/dashboards/{uuid}/view`` (viewer, so kiosk displays too):
  every widget resolved with current values in one bounded answer, so a
  refresh is one request plus the graph cards a page shows (DASH-T06).

``vakr.api.routes_pages`` holds the templates, the search for devices, and the preview.
Everyone signed in sees every page; none is private (E.61 #17).

Writes are audited with the caller (SEC-018) and, over the cookie, need the
CSRF token like every change. Widgets naming inventory that does not exist
are refused with the widget's field path (422). ``POST
/dashboards/{uuid}/publish`` (14) is not offered: public dashboards are
deferred (27.4).

Dependencies:
    fastapi: Routing.
    vakr.dashboards: ``DashboardService``.
    vakr.query.dashboards: ``DashboardQueries``.

Safety:
    Answers carry display names, UUIDs, and measurements only.

Example:
    >>> sorted({r.path for r in router.routes})[0]
    '/dashboards'
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse, Response

from vakr.api.context import ApiContext, call, get_context
from vakr.api.errors import ApiError, ErrorEnvelope, Responses, request_id_of
from vakr.api.paging import PageInfo, offset_cursor, offset_of
from vakr.api.params import DEFAULT_LIMIT, Collector, Cursor, Limit, collector_id
from vakr.api.principals import PageEditor, Viewer
from vakr.api.responses import next_offset, view_response
from vakr.api.schemas_dashboards import (
    DashboardCreate,
    DashboardOut,
    DashboardPage,
    DashboardPatch,
    DashboardSummary,
    definition,
    widgets_json,
)
from vakr.dashboards import DashboardDraft, DashboardService
from vakr.domain.dashboard_codec import widgets_from_json, widgets_to_json
from vakr.domain.dashboard_frame import PageAbout
from vakr.domain.dashboards import WIDGET_SCHEMA, Dashboard
from vakr.domain.ids import DashboardId, DeviceId
from vakr.query.dashboard_views import DashboardView
from vakr.query.dashboards import DashboardQueries

router = APIRouter(tags=["dashboards"])
Context = Annotated[ApiContext, Depends(get_context)]
PageDevice = Annotated[
    UUID | None, Query(description="Open a page for any device for this one; its UUID.")
]
NOT_FOUND: Responses = {404: {"model": ErrorEnvelope, "description": "no such dashboard"}}
WRITES: Responses = {
    **NOT_FOUND,
    409: {"model": ErrorEnvelope, "description": "the name is taken, or a stale version"},
}


def _service(context: ApiContext) -> DashboardService:
    """Return the dashboard writer over the process's metadata store.

    Args:
        context: The services.

    Returns:
        DashboardService: A stateless service; cheap to build per request.

    Raises:
        None
    """
    return DashboardService(context.metadata, context.clock)


def _missing(dashboard_uuid: UUID) -> ApiError:
    """Return the 404 for an unknown dashboard.

    Args:
        dashboard_uuid: The UUID asked for.

    Returns:
        ApiError: 404 ``not_found``.

    Raises:
        None
    """
    return ApiError(404, "not_found", f"no dashboard {dashboard_uuid}")


def draft_of(
    body: DashboardCreate | DashboardPatch, stored: Dashboard | None = None
) -> DashboardDraft:
    """Merge a body with the stored dashboard into the full new content.

    Args:
        body: A create body, or a patch whose absent fields keep ``stored``'s.
        stored: The current dashboard, for a patch.

    Returns:
        DashboardDraft: Name, description, refresh, decoded widgets, and what it is about.

    Raises:
        ValidationError: If a widget breaks a codec rule (422 with its path).
    """
    base = stored
    raw = widgets_json(body.widgets) if body.widgets is not None else (
        widgets_to_json(base.widgets) if base is not None else [])  # fmt: skip
    return DashboardDraft(
        name=body.name if body.name is not None else base.name if base else "",
        description=body.description if body.description is not None
        else base.description if base else "",
        refresh_s=body.refresh_s if body.refresh_s is not None
        else base.refresh_s if base else 60,
        widgets=widgets_from_json(WIDGET_SCHEMA, raw),
        about=PageAbout(body.about) if body.about is not None
        else base.about if base else PageAbout.SET,
    )  # fmt: skip


@router.get("/dashboards", response_model=DashboardPage, summary="Custom dashboards")
async def dashboards(
    _: Viewer, context: Context, limit: Limit = DEFAULT_LIMIT, cursor: Cursor = None
) -> JSONResponse:
    """List dashboards by name.

    Args:
        _: The caller (operator, admin, or kiosk).
        context: The services.
        limit: Page size.
        cursor: ``page.next_cursor`` of the previous page.

    Returns:
        JSONResponse: ``DashboardPage``.

    Raises:
        ValidationError: If the cursor is not valid (422).
    """
    start = offset_of(cursor)
    every = await call(_service(context).list)  # at most MAX_DASHBOARDS (E.31)
    rows = tuple(DashboardSummary.of(b) for b in every[start : start + limit])
    following = offset_cursor(next_offset(start, limit, len(every)))
    return view_response(DashboardPage(rows, PageInfo(limit, len(every), following)))


@router.post("/dashboards", status_code=201, response_model=DashboardOut, responses=WRITES,
             summary="Create a dashboard (operator)")  # fmt: skip
async def create(
    request: Request, body: DashboardCreate, principal: PageEditor, context: Context
) -> JSONResponse:
    """Create a dashboard (SEC-018: audited with its maker).

    Args:
        request: The request.
        body: Name, description, refresh, and widgets.
        principal: The operator or admin.
        context: The services.

    Returns:
        JSONResponse: 201 ``DashboardOut``.

    Raises:
        ValidationError: Bounds, missing inventory, or the dashboard limit (422).
        DuplicateError: The name is taken (409).
    """
    board = await call(_service(context).create, draft_of(body), actor=principal.name,
                       request_id=request_id_of(request))  # fmt: skip
    return JSONResponse(definition(board), status_code=201)


@router.get("/dashboards/{dashboard_uuid}", response_model=DashboardOut, responses=NOT_FOUND,
            summary="A dashboard's definition")  # fmt: skip
async def dashboard(dashboard_uuid: UUID, _: Viewer, context: Context) -> JSONResponse:
    """Return a dashboard's definition.

    Args:
        dashboard_uuid: The dashboard.
        _: The caller.
        context: The services.

    Returns:
        JSONResponse: ``DashboardOut``.

    Raises:
        ApiError: 404 for an unknown dashboard.
    """
    board = await call(_service(context).get, DashboardId(dashboard_uuid))
    if board is None:
        raise _missing(dashboard_uuid)
    return JSONResponse(definition(board))


@router.patch("/dashboards/{dashboard_uuid}", response_model=DashboardOut, responses=WRITES,
              summary="Change a dashboard (operator; carries its version)")  # fmt: skip
async def change(
    request: Request, dashboard_uuid: UUID, body: DashboardPatch, principal: PageEditor,
    context: Context,
) -> JSONResponse:  # fmt: skip
    """Change a dashboard, if nobody changed it since ``body.version`` (DB-003).

    Args:
        request: The request.
        dashboard_uuid: The dashboard.
        body: ``version`` and the fields that change.
        principal: The operator or admin.
        context: The services.

    Returns:
        JSONResponse: ``DashboardOut``, one version later.

    Raises:
        ApiError: 404 for an unknown dashboard.
        ConflictError: A stale version (409).
        ValidationError, DuplicateError: As for ``POST`` (422, 409).
    """
    service = _service(context)
    stored = await call(service.get, DashboardId(dashboard_uuid))
    if stored is None:
        raise _missing(dashboard_uuid)
    board = await call(service.update, stored.id, draft_of(body, stored), version=body.version,
                       actor=principal.name, request_id=request_id_of(request))  # fmt: skip
    return JSONResponse(definition(board))


@router.delete("/dashboards/{dashboard_uuid}", status_code=204, responses=NOT_FOUND,
               summary="Delete a dashboard (operator)")  # fmt: skip
async def delete(
    request: Request, dashboard_uuid: UUID, principal: PageEditor, context: Context
) -> Response:
    """Delete a dashboard; kiosk displays showing it say so at their next refresh.

    Args:
        request: The request.
        dashboard_uuid: The dashboard.
        principal: The operator or admin.
        context: The services.

    Returns:
        Response: 204.

    Raises:
        NotFoundError: An unknown dashboard (404).
    """
    await call(_service(context).delete, DashboardId(dashboard_uuid), actor=principal.name,
               request_id=request_id_of(request))  # fmt: skip
    return Response(status_code=204)


@router.get("/dashboards/{dashboard_uuid}/view", response_model=DashboardView,
            responses=NOT_FOUND, summary="A dashboard with current values")  # fmt: skip
async def view(
    dashboard_uuid: UUID, _: Viewer, context: Context, collector: Collector = None,
    device: PageDevice = None,
) -> JSONResponse:  # fmt: skip
    """Return every widget resolved with current values, in one bounded answer.

    Args:
        dashboard_uuid: The dashboard.
        _: The caller (operator, admin, or kiosk).
        context: The services.
        collector: Show this position's values; the local one by default.
        device: The device to open a page for any device for.

    Returns:
        JSONResponse: ``DashboardView``.

    Raises:
        ApiError: 404 for an unknown dashboard.
        NotFoundError: An unknown device (404).
        ValidationError: A device for a page about a set of devices (422).
    """
    queries = DashboardQueries(context.metadata, context.overview, context.clock)
    one = DeviceId(device) if device is not None else None
    answer = await call(queries.view, DashboardId(dashboard_uuid), collector_id(collector), one)
    if answer is None:
        raise _missing(dashboard_uuid)
    return view_response(answer)
