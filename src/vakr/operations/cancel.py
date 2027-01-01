"""Cancelling a queued operation: the API's, the page's and the CLI's side (DISC-003, E.49).

An operator or an admin may take back a manual rediscovery or a check that no
collector has claimed yet. The cancel is one compare-and-set on the
operation's ``version``, the same write with which a collector claims it
(E.32 #2): of a claim and a cancel at the same moment, exactly one commits.
A running one is never stopped: the cancel is refused with the
operation's state. Each cancel is audited as ``device.rediscover.cancel`` or
``device.check.cancel`` with who asked and which device (SEC-018). Operations are an operational
log, so a cancel never moves the metadata change counter.

Dependencies:
    vakr.domain: Operations, audit events, errors.
    vakr.operations.rules: The refusal type and the requester's cleaned name.
    vakr.ports: The metadata unit of work and the clock.

Safety:
    Synchronous and blocking; the API calls it in a worker thread. One
    operation, read and written by key, in one unit of work. The audit
    summary holds the device's name and the operation's ID only.

Example:
    >>> NotQueuedError.__mro__[1].__name__
    'RefusedError'
"""

from vakr.domain.control import AuditEvent
from vakr.domain.enums import AuditOutcome
from vakr.domain.errors import ConflictError, NotFoundError
from vakr.domain.ids import AuditEventId, OperationId, new_id
from vakr.domain.operations import Operation, OperationState
from vakr.operations.rules import WORDS, RefusedError, clean_actor
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWorkFactory

_WALK = {"rediscovery": "discovery"}
"""What runs of an operation, where it has another name than the operation."""


class NotQueuedError(RefusedError):
    """The operation is no longer queued, so it can't be cancelled.

    Attributes:
        operation: The operation as it is now.
    """

    def __init__(self, operation: Operation) -> None:
        """Keep the operation; the message names its state.

        Args:
            operation: The operation as it is now.

        Returns:
            None

        Raises:
            None
        """
        self.operation = operation
        state, why = operation.state.value, "only a queued one can be cancelled"
        what = operation.kind.value
        if operation.state is OperationState.RUNNING:
            super().__init__(f"the {what} is {state}: {why}, and a running {_WALK.get(what, what)} "
                             "is never stopped")  # fmt: skip
        else:
            super().__init__(f"the {what} has ended ({state}): {why}")


def cancel_queued(
    uow_factory: MetadataUnitOfWorkFactory,
    clock: Clock,
    operation_id: OperationId,
    actor: str,
    request_id: str | None,
) -> Operation:
    """Cancel one queued operation in one conditional write, and audit it (E.49).

    Args:
        uow_factory: Opens units of work.
        clock: Time source.
        operation_id: The operation.
        actor: Who asks: a username, ``local:<account>``, or ``cli:<login>``.
        request_id: API request ID for the audit record, if any.

    Returns:
        Operation: The cancelled operation.

    Raises:
        NotFoundError: If there is no such operation.
        NotQueuedError: If it is running or has ended, also when a collector claimed it
            between the read and the write.
        StorageError: If the metadata store fails.
    """
    who, now = clean_actor(actor), clock.now_utc()
    try:
        with uow_factory() as uow:
            op = _queued(uow.operations.get(operation_id), operation_id)
            done = uow.operations.update(op.cancelled(now, who))
            device = uow.devices.get(op.device_id)
            name = str(op.device_id) if device is None else device.name
            action, what = WORDS[op.kind]
            summary = f"cancelled the {what} of {name} (operation {op.id})"
            event = AuditEvent(new_id(AuditEventId), now, who, f"{action}.cancel", "device",
                               op.device_id, AuditOutcome.SUCCESS, summary,
                               request_id)  # fmt: skip
            uow.audit.append(event)
            uow.commit()
    except ConflictError:  # a collector claimed it first: its compare-and-set won
        with uow_factory() as uow:
            _queued(uow.operations.get(operation_id), operation_id)  # refuses with its state
        raise  # unreachable: every write that moves the version also moves it out of queued
    return done


def _queued(op: Operation | None, operation_id: OperationId) -> Operation:
    """Return the operation when it is queued; refuse it otherwise.

    Args:
        op: The operation as read, or ``None``.
        operation_id: The ID asked for, for the message.

    Returns:
        Operation: The queued operation.

    Raises:
        NotFoundError: If there is no such operation.
        NotQueuedError: If it is not queued.
    """
    if op is None:
        raise NotFoundError("operation", operation_id)
    if op.state is not OperationState.QUEUED:
        raise NotQueuedError(op)
    return op
