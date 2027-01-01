"""What the routes of operations share: a batch, and the description (E.32, E.48, E.85).

``request_batch`` queues one operation for each device of a request, all or
none, for **Discover now** and for **Check now**. ``described`` turns
operations into the shape that the API answers.

Dependencies:
    vakr.api.schemas_operations: The shapes.
    vakr.operations: Requests and reads.

Safety:
    Operation records hold no secret; errors are operator words.

Example:
    >>> request_batch.__name__
    'request_batch'
"""

from collections.abc import Iterable, Sequence
from uuid import UUID

from fastapi import Request
from fastapi.responses import JSONResponse

from vakr.api.context import ApiContext, call
from vakr.api.errors import ApiError, FieldProblem, request_id_of
from vakr.api.responses import view_response
from vakr.api.schemas_operations import OperationBatch, OperationOut
from vakr.auth import Principal
from vakr.domain.ids import CollectorId, DeviceId
from vakr.domain.operations import Operation, OperationKind
from vakr.operations import Batch, BatchRefusedError, OperationService, RefusedError
from vakr.query.catalog_index import read_collectors


def service_of(context: ApiContext) -> OperationService:
    """Return the process's operation service.

    Args:
        context: The services.

    Returns:
        OperationService: The configured service, or one with the default strategy.

    Raises:
        None
    """
    if context.operations is None:
        context.operations = OperationService(context.metadata, context.clock)
    return context.operations


def described(context: ApiContext, ops: Iterable[Operation]) -> tuple[OperationOut, ...]:
    """Describe operations with their devices' current names and the positions (blocking).

    Args:
        context: The services.
        ops: The operations, at most one page.

    Returns:
        tuple[OperationOut, ...]: The shapes.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    ops, names = tuple(ops), dict[DeviceId, str | None]()
    with context.metadata() as uow:
        # Only a check that has ended names its collectors.
        found = read_collectors(uow) if any(op.answer for op in ops) else ()
        for op in ops:
            if op.device_id not in names:
                device = uow.devices.get(op.device_id)
                names[op.device_id] = None if device is None else device.name
    positions = {c.id: c.position for c in found}
    return tuple(OperationOut.of(op, names[op.device_id], positions) for op in ops)


async def request_batch(
    request: Request, context: ApiContext, devices: Sequence[UUID], principal: Principal,
    kind: OperationKind = OperationKind.REDISCOVERY, target: UUID | None = None,
) -> JSONResponse:  # fmt: skip
    """Queue one operation for each device, all or none, and answer at once (E.48, E.85).

    Args:
        request: The request, for its ID.
        context: The services.
        devices: The devices; a repeated one counts once.
        principal: Who asks.
        kind: A rediscovery or a check.
        target: The one collector that shall do it, if not every one.

    Returns:
        JSONResponse: 202 when anything was queued; 200 when every device already waited.

    Raises:
        ApiError: 422 naming each refused device; 409 when the queue is full.
    """
    collector = None if target is None else CollectorId(target)
    try:
        done: Batch = await call(service_of(context).request_many, [DeviceId(i) for i in devices],
                                 actor=principal.name, request_id=request_id_of(request),
                                 kind=kind, target_id=collector)  # fmt: skip
    except BatchRefusedError as exc:
        fields = [FieldProblem(f"body.devices[{r.position}]", r.reason) for r in exc.refused]
        raise ApiError(422, "invalid_request", str(exc), fields=fields) from None
    except RefusedError as exc:
        raise ApiError(409, "refused", str(exc)) from None
    queued, waiting = ([OperationOut.of(op, name) for op, name in ops]
                       for ops in (done.queued, done.waiting))  # fmt: skip
    out = OperationBatch(tuple(queued), tuple(waiting))
    return view_response(out, 202 if done.queued else 200)
