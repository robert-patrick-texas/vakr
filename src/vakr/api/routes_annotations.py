"""One interface's annotation and vakr tags: read, change (META-007, META-011, META-013).

- ``GET /api/v1/interfaces/{uuid}/annotation`` (operator): the owned
  fields, vakr tags apart from description tags, whether the interface is
  still "not yet classified", the owner, and the version.
- ``PATCH /api/v1/interfaces/{uuid}/annotation`` (admin): change them; the
  body carries the ``version`` it is based on (DB-003). ``high_priority``
  sets ``interest``: true is ``high`` (META-011, E.42). An operator changes
  ``comment`` and ``tags`` alone (E.56 #15); any other field refuses the
  whole body with 403, naming it.

The changes of many interfaces at once are in ``vakr.api.routes_interface_bulk``.

An interface ``inventory.toml`` governs (claimed, E.19) is refused with 409
``managed_by_file`` naming the file and each field (META-008); a peer
refuses every write with 409 ``peer_read_only`` (MPOS-003). Writes need
the CSRF token over the cookie and are audited (SEC-018).

Dependencies:
    fastapi: Routing.
    vakr.inventory.edits.annotations: ``AnnotationEditor``.

Safety:
    Bounded: one interface in one unit of work.

Example:
    >>> sorted({r.path for r in router.routes})
    ['/interfaces/{interface_uuid}/annotation']
"""

from dataclasses import replace
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from vakr.api.context import ApiContext, call, get_context
from vakr.api.edit_calls import edit_call
from vakr.api.errors import ApiError, ErrorEnvelope, Responses, request_id_of
from vakr.api.principals import NOTE_FIELDS, Annotator, Viewer, require_fields
from vakr.api.routes_identity import principal_actor
from vakr.api.schemas_annotations import AnnotationOut, AnnotationPatch, annotation_json
from vakr.domain.ids import DeviceId, InterfaceId
from vakr.inventory.edits.annotations import AnnotationEditor
from vakr.inventory.edits.records import AnnotationRecord
from vakr.inventory.reads import device_interfaces
from vakr.keywords import KeywordService
from vakr.keywords.apply import deciding
from vakr.query.catalog_views import InterfaceListView

router = APIRouter(tags=["interfaces"])
Context = Annotated[ApiContext, Depends(get_context)]
NOT_FOUND: Responses = {404: {"model": ErrorEnvelope, "description": "no such interface"}}
WRITES: Responses = {
    **NOT_FOUND,
    409: {"model": ErrorEnvelope, "description": "managed by a file, a stale version, or a peer"},
}


def editor(context: ApiContext) -> AnnotationEditor:
    """Return the annotation editor over the process's metadata store.

    Args:
        context: The services.

    Returns:
        AnnotationEditor: Stateless; cheap to build per request.

    Raises:
        None
    """
    return AnnotationEditor(context.metadata, context.clock, context.upstream)


async def _answer(context: ApiContext, record: AnnotationRecord) -> JSONResponse:
    """Answer an annotation with the keyword that gives its tier, if any (E.48).

    Args:
        context: The services.
        record: The annotation.

    Returns:
        JSONResponse: ``AnnotationOut``.

    Raises:
        StorageError: If the store cannot be read.
    """
    keywords = KeywordService(context.metadata, context.clock, context.keywords)
    body = annotation_json(record)
    body["keyword"] = await call(keywords.deciding, record.interface)
    return JSONResponse(body)


def keyword_reasons(context: ApiContext, device_id: DeviceId,
                    view: InterfaceListView) -> InterfaceListView:  # fmt: skip
    """Name on each row of a device's Ignored list the keyword that ignores it (E.48).

    One read of the device's interfaces and one of the keywords, not one per row.

    Args:
        context: The services.
        device_id: The device.
        view: One page of its Ignored interfaces.

    Returns:
        InterfaceListView: The same page; a row a keyword ignores names the keyword.

    Raises:
        StorageError: If the store cannot be read.
    """
    keywords = KeywordService(context.metadata, context.clock, context.keywords).effective()
    with context.metadata() as uow:
        found = {i.id: i for i in device_interfaces(uow, device_id)}
    rows = []
    for row in view.rows:
        interface = found.get(row.ref.interface_id)
        named = deciding(interface, keywords) if interface else None
        rows.append(replace(row, ref=replace(row.ref, keyword=named)))
    return replace(view, rows=tuple(rows))


@router.get("/interfaces/{interface_uuid}/annotation", response_model=AnnotationOut,
            responses=NOT_FOUND, summary="An interface's annotation and vakr tags")  # fmt: skip
async def annotation(interface_uuid: UUID, _: Viewer, context: Context) -> JSONResponse:
    """Return an interface's owned fields.

    Args:
        interface_uuid: The interface.
        _: The caller.
        context: The services.

    Returns:
        JSONResponse: ``AnnotationOut``.

    Raises:
        ApiError: 404 for an unknown interface.
    """
    found = await call(editor(context).get, InterfaceId(interface_uuid))
    if found is None:
        raise ApiError(404, "not_found", f"no interface {interface_uuid}")
    return await _answer(context, found)


@router.patch("/interfaces/{interface_uuid}/annotation", response_model=AnnotationOut,
              responses=WRITES,
              summary="Annotate an interface (admin; operator: comment, tags)")  # fmt: skip
async def annotate(
    request: Request, interface_uuid: UUID, body: AnnotationPatch, principal: Annotator,
    context: Context,
) -> JSONResponse:  # fmt: skip
    """Change an interface's annotation, if nobody changed it since ``version`` (DB-003).

    Args:
        request: The request.
        interface_uuid: The interface.
        body: ``version`` and the fields that change.
        principal: An admin; an operator for ``comment`` and ``tags`` (E.56 #15).
        context: The services.

    Returns:
        JSONResponse: ``AnnotationOut``; ``changes`` is empty when nothing changed.

    Raises:
        NotFoundError: An unknown interface (404).
        ConflictError: A stale version (409).
        ApiError: 403 for an operator who changes anything else, 409
            ``managed_by_file`` or 422, naming each field.
    """
    changes = body.model_dump(mode="json", exclude_unset=True, exclude={"version"})
    require_fields(principal, changes, NOTE_FIELDS)
    made = await edit_call(editor(context).annotate, InterfaceId(interface_uuid), changes,
                           version=body.version, actor=principal_actor(principal),
                           request_id=request_id_of(request))  # fmt: skip
    return await _answer(context, made)
