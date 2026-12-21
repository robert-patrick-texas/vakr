"""Interface annotations and vakr tags: read, change one, tag many (META-007, META-011, META-013).

- ``GET /api/v1/interfaces/{uuid}/annotation`` (operator): the owned
  fields, vakr tags apart from description tags, whether the interface is
  still "not yet classified", the owner, and the version.
- ``PATCH /api/v1/interfaces/{uuid}/annotation`` (admin): change them; the
  body carries the ``version`` it is based on (DB-003). ``high_priority``
  sets ``interest``: true is ``high`` (META-011, E.42).
- ``POST /api/v1/interfaces/tags`` (admin): add and remove vakr tags on up
  to 500 interfaces at once, all or nothing: the web UI's bulk
  select-and-tag (META-013).
- ``POST /api/v1/devices/{uuid}/interfaces/tier`` (admin): set the tier of up
  to 1,000 interfaces of one device, or clear Ignore, all or nothing: the
  check boxes of a device's page (E.45 #20).
- ``POST /api/v1/devices/{uuid}/interfaces/order`` (operator): set or clear the
  number that orders up to 1,000 interfaces of one device inside their tiers,
  all or nothing: the number boxes of a device's page (E.49 #12).

An interface ``inventory.toml`` governs (claimed, E.19) is refused with 409
``managed_by_file`` naming the file and each field (META-008); a peer
refuses every write with 409 ``peer_read_only`` (MPOS-003). Writes need
the CSRF token over the cookie and are audited (SEC-018).

Dependencies:
    fastapi: Routing.
    vakr.inventory.edits.annotations: ``AnnotationEditor``.

Safety:
    Bounded: one interface, or at most 500 (tags) or 1,000 (tiers, numbers) in one unit of work.

Example:
    >>> sorted({r.path for r in router.routes})[:2]
    ['/devices/{device_uuid}/interfaces/order', '/devices/{device_uuid}/interfaces/tier']
"""

from dataclasses import replace
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from vakr.api.context import ApiContext, call, get_context
from vakr.api.edit_calls import edit_call
from vakr.api.errors import ApiError, ErrorEnvelope, Responses, request_id_of
from vakr.api.principals import Admin, Orderer, Viewer
from vakr.api.routes_identity import principal_actor
from vakr.api.schemas_annotations import (
    AnnotationOut,
    AnnotationPatch,
    OrderChange,
    TagChange,
    TagChangeOut,
    TierChange,
    annotation_json,
    named_twice,
)
from vakr.domain.errors import ValidationError
from vakr.domain.ids import DeviceId, InterfaceId
from vakr.inventory.edits.annotation_order import set_order
from vakr.inventory.edits.annotation_tiers import set_tiers
from vakr.inventory.edits.annotations import AnnotationEditor
from vakr.inventory.edits.bulk import TagOutcome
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


def _editor(context: ApiContext) -> AnnotationEditor:
    """Return the annotation editor over the process's metadata store.

    Args:
        context: The services.

    Returns:
        AnnotationEditor: Stateless; cheap to build per request.

    Raises:
        None
    """
    return AnnotationEditor(context.metadata, context.clock, context.upstream)


def _outcome(done: TagOutcome) -> JSONResponse:
    """Answer a change of many interfaces.

    Args:
        done: What changed, and what had the result already.

    Returns:
        JSONResponse: ``TagChangeOut``.

    Raises:
        None
    """
    return JSONResponse({"changed": [str(i) for i in done.changed],
                         "unchanged": [str(i) for i in done.unchanged]})  # fmt: skip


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
    found = await call(_editor(context).get, InterfaceId(interface_uuid))
    if found is None:
        raise ApiError(404, "not_found", f"no interface {interface_uuid}")
    return await _answer(context, found)


@router.patch("/interfaces/{interface_uuid}/annotation", response_model=AnnotationOut,
              responses=WRITES,
              summary="Annotate an interface (admin; carries its version)")  # fmt: skip
async def annotate(
    request: Request, interface_uuid: UUID, body: AnnotationPatch, principal: Admin,
    context: Context,
) -> JSONResponse:  # fmt: skip
    """Change an interface's annotation, if nobody changed it since ``version`` (DB-003).

    Args:
        request: The request.
        interface_uuid: The interface.
        body: ``version`` and the fields that change.
        principal: The administrator.
        context: The services.

    Returns:
        JSONResponse: ``AnnotationOut``; ``changes`` is empty when nothing changed.

    Raises:
        NotFoundError: An unknown interface (404).
        ConflictError: A stale version (409).
        ApiError: 409 ``managed_by_file`` or 422, naming each field.
    """
    changes = body.model_dump(mode="json", exclude_unset=True, exclude={"version"})
    made = await edit_call(_editor(context).annotate, InterfaceId(interface_uuid), changes,
                           version=body.version, actor=principal_actor(principal),
                           request_id=request_id_of(request))  # fmt: skip
    return await _answer(context, made)


@router.post("/interfaces/tags", response_model=TagChangeOut, responses=WRITES,
             summary="Add and remove vakr tags on many interfaces (admin)")  # fmt: skip
async def tag(request: Request, body: TagChange, principal: Admin, context: Context
              ) -> JSONResponse:  # fmt: skip
    """Add and remove vakr tags on up to 500 interfaces, all or nothing (META-013).

    Args:
        request: The request.
        body: The interfaces and the tags to add and remove.
        principal: The administrator.
        context: The services.

    Returns:
        JSONResponse: ``TagChangeOut``.

    Raises:
        NotFoundError: An unknown interface (404).
        ValidationError: Nothing to do, a repeat, or a tag both added and removed (422).
        ApiError: 409 ``managed_by_file`` naming ``interfaces[n]``, or 422 for a tag name.
    """
    done = await edit_call(_editor(context).tag, [InterfaceId(i) for i in body.interfaces],
                           add=body.add, remove=body.remove, actor=principal_actor(principal),
                           request_id=request_id_of(request))  # fmt: skip
    return _outcome(done)


@router.post("/devices/{device_uuid}/interfaces/tier", response_model=TagChangeOut,
             responses=WRITES,
             summary="Set the tier of many interfaces, or clear Ignore (admin)")  # fmt: skip
async def tier(request: Request, device_uuid: UUID, body: TierChange, principal: Admin,
               context: Context) -> JSONResponse:  # fmt: skip
    """Set one tier on up to 1,000 interfaces of a device, all or nothing (E.45 #20).

    Args:
        request: The request.
        device_uuid: The device.
        body: The interfaces and the tier; a null tier clears Ignore.
        principal: The administrator.
        context: The services.

    Returns:
        JSONResponse: ``TagChangeOut``.

    Raises:
        NotFoundError: An unknown device, or an interface not of it (404).
        ValidationError: An interface named twice (422).
        ApiError: 409 ``managed_by_file`` or 422 for a circuit, naming ``interfaces[n]``.
    """
    done = await edit_call(set_tiers, context.metadata, context.clock, DeviceId(device_uuid),
                           [InterfaceId(i) for i in body.interfaces], body.tier,
                           actor=principal_actor(principal),
                           request_id=request_id_of(request))  # fmt: skip
    return _outcome(done)


@router.post("/devices/{device_uuid}/interfaces/order", response_model=TagChangeOut,
             responses=WRITES,
             summary="Set the number that orders many interfaces (operator)")  # fmt: skip
async def order(request: Request, device_uuid: UUID, body: OrderChange, principal: Orderer,
                context: Context) -> JSONResponse:  # fmt: skip
    """Set or clear the number of up to 1,000 interfaces of a device, all or nothing (E.49 #12).

    Args:
        request: The request.
        device_uuid: The device.
        body: Each interface with its number; null clears it.
        principal: An operator or an administrator (``Permission.SET_ORDER``).
        context: The services.

    Returns:
        JSONResponse: ``TagChangeOut``.

    Raises:
        NotFoundError: An unknown device, or an interface not of it (404).
        ValidationError: An interface named twice, by its UUID (422, E.50).
        ApiError: 409 ``managed_by_file``, naming ``interfaces[n]``.
    """
    if twice := named_twice(await request.body()):
        raise ValidationError(f"interface {twice} is named twice", field="interfaces")
    numbers = [(InterfaceId(i), n) for i, n in body.interfaces.items()]
    done = await edit_call(set_order, context.metadata, context.clock, DeviceId(device_uuid),
                           numbers, actor=principal_actor(principal),
                           request_id=request_id_of(request))  # fmt: skip
    return _outcome(done)
