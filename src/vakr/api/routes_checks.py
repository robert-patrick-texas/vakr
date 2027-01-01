"""Asking for a check, by a person and by the other node (MPOS-010, MPOS-011, Appendix E.85).

- ``POST /api/v1/devices/check`` (operator or admin, CSRF token for browsers):
  one ping and one SNMP read of 1 to 100 devices, from one collector or from
  every one, all or none as for **Discover now**. It answers at once: 202 with
  the operations to follow (``GET /api/v1/operations/{id}``), 200 when every
  device already had one waiting. A peer takes it too: a check changes no
  metadata, and it is most useful while the two nodes can't reach each other.
- ``POST /api/v1/replication/operations`` (replication token): the other node
  asks for this node's own part of a check. A peer also takes a discovery of a
  device that the primary does not read. Devices that this node refuses or
  does not know yet are listed with the reason, and the others go on.
- ``GET /api/v1/replication/operations?id=`` (replication token): how those
  operations stand. It shows nothing but this node's own part.

Dependencies:
    fastapi: Routing.
    vakr.operations: Requests and reads.

Safety:
    The token can make this node ping and read a device that it knows, and
    walk one on a peer: nothing else, and never another address (E.85).

Example:
    >>> sorted({r.path for r in router.routes})
    ['/devices/check', '/replication/operations']
"""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse

from vakr.api.context import ApiContext, call, get_context
from vakr.api.errors import ApiError, ErrorEnvelope, Responses, request_id_of
from vakr.api.operation_calls import request_batch, service_of
from vakr.api.principals import Operator
from vakr.api.replication_auth import ObservationReader
from vakr.api.responses import view_response
from vakr.api.schemas_operations import (
    CheckRequest,
    OperationBatch,
    OperationOut,
    PartnerRequest,
)
from vakr.domain.collector_finder import find_collector
from vakr.domain.ids import CollectorId, DeviceId, OperationId
from vakr.domain.operations import MAX_ACTOR_LENGTH, Operation, OperationKind
from vakr.inventory.reads import expected_collectors
from vakr.operations import Batch, BatchRefusedError, OperationService, Refused, RefusedError
from vakr.operations.limits import MAX_CHECK_BATCH
from vakr.operations.rules import Ask

router = APIRouter(tags=["operations"])
NOT_COPIED = "the other node does not know this device yet; it copies the inventory each minute"
"""What a peer says of a device that it has not heard of: the page of the other node shows it."""
Context = Annotated[ApiContext, Depends(get_context)]
_CHECK: Responses = {
    200: {"model": OperationBatch, "description": "every device already had one waiting"},
    409: {"model": ErrorEnvelope, "description": "full: too many operations are active"},
    422: {
        "model": ErrorEnvelope,
        "description": "nothing queued: each refused device, by field, or an unknown collector",
    },
}


@router.post(
    "/devices/check",
    status_code=202,
    response_model=OperationBatch,
    responses=_CHECK,
    summary="Check devices now: one ping and one SNMP read (operator; asynchronous)",
)
async def check(
    request: Request, body: CheckRequest, principal: Operator, context: Context
) -> JSONResponse:
    """Queue a check of 1 to 100 devices from one collector or from every one, all or none.

    Args:
        request: The request, for its ID.
        body: The devices, and the collector.
        principal: An operator or an admin.
        context: The services.

    Returns:
        JSONResponse: 202 when anything was queued; 200 when every device already waited.

    Raises:
        ApiError: 422 naming each refused device; 409 when the queue is full.
        ValidationError: If vakr knows no such collector (422).
    """
    target = None if body.collector is None else await call(_named, context, body.collector)
    return await request_batch(request, context, body.devices, principal, OperationKind.CHECK,
                               target)  # fmt: skip


def _named(context: ApiContext, text: str) -> CollectorId:
    """Return the collector that a request names (blocking).

    Args:
        context: The services.
        text: Its name, position, or UUID.

    Returns:
        CollectorId: The collector.

    Raises:
        ValidationError: If no collector has it, or several do.
        StorageError: If the metadata store fails.
    """
    with context.metadata() as uow:
        return find_collector(text, expected_collectors(uow)).id


async def _own(context: ApiContext) -> CollectorId:
    """Return this node's own collector.

    Args:
        context: The services.

    Returns:
        CollectorId: The collector of this node's identity file.

    Raises:
        ApiError: 503 before vakr-collector first ran here.
    """
    found = () if context.observations is None else await call(context.observations.own_ids)
    if not found:
        raise ApiError(503, "unavailable", "this node has no collector yet; start vakr-collector")
    return found[0]


@router.post(
    "/replication/operations",
    status_code=202,
    tags=["replication"],
    summary="Ask this node for its part of a check (replication token)",
)
async def ask(
    request: Request, body: PartnerRequest, partner: ObservationReader, context: Context
) -> Any:
    """Queue what the other node asks of this node's own collector.

    Args:
        request: The request, for its ID.
        body: The kind, the devices, who asked, and the collector that is meant.
        partner: The other node.
        context: The services.

    Returns:
        JSONResponse: ``{operations: [...], refused: [{device, reason}]}``.

    Raises:
        ApiError: 409 for another collector's ID, for a discovery on a primary, and when the
            queue is full; 503 without a collector.
    """
    own = await _own(context)
    if body.collector not in (None, own):
        raise ApiError(409, "refused", "the collector that is meant is not this node's: was this "
                       "node built again?")  # fmt: skip
    if body.kind is OperationKind.REDISCOVERY and not context.node.is_peer:
        raise ApiError(409, "refused", "only a peer discovers a device for the other node")
    who = f" ({partner.label})"  # never cut: it tells the other node's people from this one's
    actor = f"{body.requested_by[: MAX_ACTOR_LENGTH - len(who)]}{who}"
    what = Ask(body.kind, actor, request_id_of(request), own)
    devices = [DeviceId(d) for d in body.devices]
    try:
        done, refused = await call(_queue, service_of(context), devices, what)
    except RefusedError as exc:
        raise ApiError(409, "refused", str(exc)) from None
    ops = [OperationOut.of(op, name) for op, name in (*done.queued, *done.waiting)]
    return view_response({"operations": ops, "refused": [
        {"device": str(r.device_id),
         "reason": r.reason if r.known or not context.node.is_peer else NOT_COPIED}
        for r in refused]}, 202)  # fmt: skip


def _queue(
    service: OperationService, devices: list[DeviceId], what: Ask
) -> tuple[Batch, list[Refused]]:
    """Queue what can be queued: one unknown device must not stop the others (blocking).

    Args:
        service: The request service.
        devices: The devices.
        what: What is asked, for this node's own collector.

    Returns:
        tuple[Batch, list[Refused]]: The operations, and each refused device.

    Raises:
        RefusedError: If the queue is full.
        StorageError: If the metadata store fails.
    """
    refused: list[Refused] = []
    while devices:
        try:
            done = service.request_many(devices, actor=what.actor, request_id=what.request_id,
                                        kind=what.kind, target_id=what.target_id)  # fmt: skip
        except BatchRefusedError as exc:
            refused += exc.refused
            gone = {r.device_id for r in exc.refused}
            devices = [d for d in devices if d not in gone]
            continue
        return done, refused
    return Batch((), ()), refused


@router.get(
    "/replication/operations",
    tags=["replication"],
    summary="How this node's part of a check stands (replication token)",
)
async def follow(
    _: ObservationReader,
    context: Context,
    id: Annotated[list[UUID], Query(min_length=1, max_length=MAX_CHECK_BATCH)],  # noqa: A002 - its name
) -> Any:
    """Describe operations that the other node asked for.

    Args:
        _: The other node.
        context: The services.
        id: The operations.

    Returns:
        JSONResponse: ``{operations: [...]}``, without the names of the devices, which the
        other node has; an operation that is gone, or that is not for this node's own
        collector alone, is left out.

    Raises:
        ApiError: 503 without a collector.
    """
    own = await _own(context)
    found: dict[OperationId, Operation] = await call(service_of(context).get_many,
                                                     [OperationId(i) for i in id])  # fmt: skip
    return view_response({"operations": [
        OperationOut.of(op, None) for op in found.values() if op.target_id == own]})  # fmt: skip
