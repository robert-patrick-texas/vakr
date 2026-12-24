"""Change many interfaces at once: vakr tags, tiers, and numbers (META-011, META-013, LIFE-007).

- ``POST /api/v1/interfaces/tags`` (admin): add and remove vakr tags on up
  to 500 interfaces at once, all or nothing: the web UI's bulk
  select-and-tag (META-013).
- ``POST /api/v1/devices/{uuid}/interfaces/tier`` (admin): set the tier of up
  to 1,000 interfaces of one device, or clear Ignore, all or nothing: the
  check boxes of a device's page (E.45 #20).
- ``POST /api/v1/devices/{uuid}/interfaces/order`` (operator): set or clear the
  number that orders up to 1,000 interfaces of one device inside their tiers,
  all or nothing: the number boxes of a device's page (E.49 #12).

An interface that ``inventory.toml`` governs refuses the whole change with 409
``managed_by_file`` (META-008); a peer refuses every write (MPOS-003). Writes
need the CSRF token over the cookie and are audited (SEC-018).

Dependencies:
    fastapi: Routing.
    vakr.inventory.edits: The tag, tier and number changes.

Safety:
    Bounded: at most 500 (tags) or 1,000 (tiers, numbers) in one unit of work.

Example:
    >>> sorted({r.path for r in router.routes})[:2]
    ['/devices/{device_uuid}/interfaces/order', '/devices/{device_uuid}/interfaces/tier']
"""

from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from vakr.api.edit_calls import edit_call
from vakr.api.errors import request_id_of
from vakr.api.principals import Admin, Orderer
from vakr.api.routes_annotations import WRITES, Context, editor
from vakr.api.routes_identity import principal_actor
from vakr.api.schemas_annotations import (
    OrderChange,
    TagChange,
    TagChangeOut,
    TierChange,
    named_twice,
)
from vakr.domain.errors import ValidationError
from vakr.domain.ids import DeviceId, InterfaceId
from vakr.inventory.edits.annotation_order import set_order
from vakr.inventory.edits.annotation_tiers import set_tiers
from vakr.inventory.edits.bulk import TagOutcome

router = APIRouter(tags=["interfaces"])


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
    done = await edit_call(editor(context).tag, [InterfaceId(i) for i in body.interfaces],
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
        body: Each interface with its number, null to clear it; and the numbers seen.
        principal: An operator or an administrator (``Permission.SET_ORDER``).
        context: The services.

    Returns:
        JSONResponse: ``TagChangeOut``.

    Raises:
        NotFoundError: An unknown device, or an interface not of it (404).
        ValidationError: An interface named twice, by its UUID (422, E.50).
        ApiError: 409 ``managed_by_file``, naming ``interfaces[n]``, or 409 ``conflict``
            when a stored number is not the one seen (E.56 #18).
    """
    if twice := named_twice(await request.body()):
        raise ValidationError(f"interface {twice} is named twice", field="interfaces")
    numbers = [(InterfaceId(i), n) for i, n in body.interfaces.items()]
    seen = {InterfaceId(i): n for i, n in (body.seen or {}).items()}
    done = await edit_call(set_order, context.metadata, context.clock, DeviceId(device_uuid),
                           numbers, seen=seen, actor=principal_actor(principal),
                           request_id=request_id_of(request))  # fmt: skip
    return _outcome(done)
