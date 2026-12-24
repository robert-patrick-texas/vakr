"""What the editor of custom pages asks for: templates, devices to choose, a preview (E.61).

- ``GET /api/v1/dashboards/templates/{page}`` (viewer): a standard page as the body of a new
  page, with every section and a name that is free. ``POST`` it to copy the page.
- ``GET /api/v1/dashboards/choices`` (viewer): the terms that fit a text, each with the
  number of devices that it covers.
- ``POST /api/v1/dashboards/preview`` (operator): a page that is not saved, worked out as
  ``view`` does it, after the checks of a save. It stores nothing.

These routes come before ``/dashboards/{dashboard_uuid}`` in the app, whose UUID the word
``choices`` would fail.

Dependencies:
    fastapi: Routing.
    vakr.dashboards: The checks and the templates.
    vakr.query: ``DashboardQueries`` and the search.

Safety:
    Read-only. Answers carry display names, UUIDs, and measurements only.

Example:
    >>> sorted({r.path for r in router.routes})[0]
    '/dashboards/choices'
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from vakr.api.context import ApiContext, call, get_context
from vakr.api.errors import ApiError, ErrorEnvelope, Responses
from vakr.api.params import Collector, collector_id
from vakr.api.principals import PageEditor, Viewer
from vakr.api.responses import view_response
from vakr.api.routes_dashboards import PageDevice, draft_of
from vakr.api.schemas_dashboards import DashboardCreate
from vakr.dashboards import DashboardService
from vakr.dashboards.templates import StandardPage, template
from vakr.domain.dashboard_codec import widgets_to_json
from vakr.domain.ids import DeviceId, SiteId
from vakr.query.dashboard_views import DashboardView
from vakr.query.dashboards import DashboardQueries
from vakr.query.device_choices import (
    DEFAULT_CHOICES,
    MAX_CHOICES,
    DeviceChoices,
    device_choices,
)
from vakr.query.history_limits import SEARCH_TEXT_MAX

router = APIRouter(tags=["dashboards"])
Context = Annotated[ApiContext, Depends(get_context)]
Text = Annotated[
    str,
    Query(max_length=SEARCH_TEXT_MAX, description="Part of a name, or a pattern: `*` and `?`."),
]
Many = Annotated[int, Query(ge=1, le=MAX_CHOICES, description="Most answers, 1 to 50.")]
OfSite = Annotated[UUID | None, Query(description="The site, for the page `site` alone.")]
NOT_FOUND: Responses = {404: {"model": ErrorEnvelope, "description": "no such site or device"}}


@router.get("/dashboards/choices", response_model=DeviceChoices,
            summary="Devices to choose for a section, by a text")  # fmt: skip
async def choices(
    _: Viewer, context: Context, q: Text = "", limit: Many = DEFAULT_CHOICES
) -> JSONResponse:
    """Find the sites, regions, kinds, names and patterns that fit a text.

    Args:
        _: The caller.
        context: The services.
        q: What a person typed.
        limit: Most answers.

    Returns:
        JSONResponse: ``DeviceChoices``.

    Raises:
        StorageError: If the metadata store cannot be read (503).
    """
    return view_response(await call(device_choices, context.overview, q, limit))


@router.get("/dashboards/templates/{page}", response_model=DashboardCreate, responses=NOT_FOUND,
            summary="A standard page as the body of a copy")  # fmt: skip
async def standard_page(
    page: StandardPage, _: Viewer, context: Context, site: OfSite = None
) -> JSONResponse:
    """Return a standard page with every section, ready to ``POST`` as a new page.

    Args:
        page: ``overview``, ``site`` or ``device``.
        _: The caller.
        context: The services.
        site: The site, for a site's page.

    Returns:
        JSONResponse: ``DashboardCreate``.

    Raises:
        ApiError: 404 for an unknown site.
        ValidationError: A site's page without a site, or another page with one (422).
    """
    index = await call(context.overview.catalog.inventory)
    record = index.sites.get(SiteId(site)) if site is not None else None
    if site is not None and record is None:
        raise ApiError(404, "not_found", f"no site {site}")
    stored = await call(DashboardService(context.metadata, context.clock).list)
    draft = template(page, record, {board.name for board in stored})
    return JSONResponse({
        "name": draft.name, "description": draft.description, "refresh_s": draft.refresh_s,
        "widgets": widgets_to_json(draft.widgets), "about": draft.about.value,
    })  # fmt: skip


@router.post("/dashboards/preview", response_model=DashboardView, responses=NOT_FOUND,
             summary="A page that is not saved, with current values (operator)")  # fmt: skip
async def preview(
    body: DashboardCreate, principal: PageEditor, context: Context,
    collector: Collector = None, device: PageDevice = None,
) -> JSONResponse:  # fmt: skip
    """Work out a page as ``view`` does, without storing it.

    Args:
        body: The page.
        principal: The operator or admin.
        context: The services.
        collector: Show this position's values; the local one by default.
        device: The device to open a page for any device for.

    Returns:
        JSONResponse: ``DashboardView``, version 1, under an ID that nothing has.

    Raises:
        ValidationError: Bounds, missing inventory, or a device for a page about a set (422).
        NotFoundError: An unknown device (404).
    """
    service = DashboardService(context.metadata, context.clock)
    board = await call(service.check, draft_of(body), actor=principal.name)
    queries = DashboardQueries(context.metadata, context.overview, context.clock)
    one = DeviceId(device) if device is not None else None
    return view_response(await call(queries.resolve, board, collector_id(collector), one))
