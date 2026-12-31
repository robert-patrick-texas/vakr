"""What the editor of custom pages asks for: templates, devices to choose, a preview (E.61).

- ``GET /api/v1/dashboards/templates/{page}`` (viewer): a standard page as the body of a new
  page, with every section and a name that is free. ``POST`` it to copy the page.
- ``GET /api/v1/dashboards/choices`` (viewer): the terms that fit a text, each with the
  number of devices that it covers.
- ``GET /api/v1/dashboards/{uuid}/sections/{number}`` (viewer): one section of a stored page
  alone, from any row, graph, site or device on: its next page.
- ``POST /api/v1/dashboards/preview`` (viewer): a page that is not saved, worked out as
  ``view`` does it, after the checks of a save. It stores nothing, so whoever may read may ask:
  **Graph together** shows its section by it (E.81).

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

from fastapi import APIRouter, Depends, Path, Query
from fastapi.responses import JSONResponse

from vakr.api.context import ApiContext, call, get_context
from vakr.api.errors import ApiError, ErrorEnvelope, Responses
from vakr.api.params import Collector, collector_id
from vakr.api.principals import Viewer
from vakr.api.responses import view_response
from vakr.api.routes_dashboards import PageDevice, draft_of
from vakr.api.schemas_dashboards import DashboardCreate
from vakr.dashboards import DashboardService
from vakr.dashboards.templates import StandardPage, template
from vakr.domain.dashboard_codec import widgets_to_json
from vakr.domain.dashboards import MAX_WIDGETS
from vakr.domain.ids import DashboardId, DeviceId, SiteId
from vakr.domain.paging import MAX_INTERFACES
from vakr.query.dashboard_views import DashboardView
from vakr.query.dashboards import DashboardQueries, SectionPage
from vakr.query.device_choices import (
    DEFAULT_CHOICES,
    MAX_CHOICES,
    DeviceChoices,
    device_choices,
)
from vakr.query.history_limits import SEARCH_TEXT_MAX
from vakr.query.section_views import SectionView

router = APIRouter(tags=["dashboards"])
MAX_OFFSET = MAX_INTERFACES
"""As many interfaces as one index holds (E.29); an offset past the end answers no row."""
Context = Annotated[ApiContext, Depends(get_context)]
Text = Annotated[
    str,
    Query(max_length=SEARCH_TEXT_MAX, description="Part of a name, or a pattern: `*` and `?`."),
]
Many = Annotated[int, Query(ge=1, le=MAX_CHOICES, description="Most answers, 1 to 50.")]
OfSite = Annotated[UUID | None, Query(description="The site, for the page `site` alone.")]
Version = Annotated[
    int, Query(ge=1, description="The page's version that you show; 409 when it changed since.")
]
Number = Annotated[int, Path(ge=0, lt=MAX_WIDGETS, description="Its place, from 0.")]
Offset = Annotated[
    int, Query(ge=0, le=MAX_OFFSET, description="Rows, graphs, sites or devices to pass over.")
]
CHANGED: Responses = {409: {"model": ErrorEnvelope, "description": "the page changed since"}}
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
             summary="A page that is not saved, with current values")  # fmt: skip
async def preview(
    body: DashboardCreate, principal: Viewer, context: Context,
    collector: Collector = None, device: PageDevice = None,
) -> JSONResponse:  # fmt: skip
    """Work out a page as ``view`` does, without storing it.

    Args:
        body: The page.
        principal: The caller.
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


@router.get("/dashboards/{dashboard_uuid}/sections/{number}", response_model=SectionView,
            responses={**NOT_FOUND, **CHANGED},
            summary="One section of a page, from any item on")  # fmt: skip
async def section(
    dashboard_uuid: UUID, number: Number, version: Version, _: Viewer, context: Context,
    offset: Offset = 0, collector: Collector = None, device: PageDevice = None,
) -> JSONResponse:  # fmt: skip
    """Work out the next page of one section, so that no graph or row is out of reach (E.61 #13).

    Args:
        dashboard_uuid: The page.
        number: The section's place, from 0, as in ``widgets[0]``.
        version: The version that the caller shows, so that the number means the same section.
        _: The caller (viewer, operator, admin, or kiosk).
        context: The services.
        offset: What to pass over: the ``offset`` of the last answer and what it showed.
        collector: Show this position's values; the local one by default.
        device: The device to open a page for any device for.

    Returns:
        JSONResponse: ``SectionView``.

    Raises:
        ApiError: 404 for an unknown page.
        NotFoundError: No such section, or an unknown device (404).
        ConflictError: The page changed since (409).
        ValidationError: A section without a next page (422).
    """
    queries = DashboardQueries(context.metadata, context.overview, context.clock)
    one = DeviceId(device) if device is not None else None
    at = SectionPage(number, version, offset)
    answer = await call(queries.section, DashboardId(dashboard_uuid), at, collector_id(collector),
                        one)  # fmt: skip
    if answer is None:
        raise ApiError(404, "not_found", f"no dashboard {dashboard_uuid}")
    return view_response(answer)
