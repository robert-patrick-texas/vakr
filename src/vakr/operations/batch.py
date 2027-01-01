"""One request for many devices, all or none (DISC-003, DISC-010, MPOS-011, E.48, E.85).

The device list's **Discover now** and **Check now**, their API routes and
``vakr device rediscover|check`` name 1 to ``limits.BATCH`` devices. Each
device is checked with the rules of ``rules`` first, and an unknown device is
refused too: when any device is refused, nothing is queued, and
``BatchRefusedError`` lists each one with its reason. A device that already
has the same operation queued or running is not queued again: the answer lists
it as waiting. Each device gets its own operation, as in E.32, so ``vakr
inventory operations`` and the device page follow it as before.

Dependencies:
    vakr.domain: Devices, operations, enums.
    vakr.operations.rules, limits: The reasons and the bounds.

Safety:
    ``queue_batch`` runs in the caller's unit of work, which commits. Reasons name the device,
    never a secret.

Example:
    >>> distinct(["b", "a", "b"])
    ('b', 'a')
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from vakr.domain.control import AuditEvent
from vakr.domain.enums import AuditOutcome, ReachabilityStrategy
from vakr.domain.ids import AuditEventId, DeviceId, OperationId, new_id
from vakr.domain.inventory import Device
from vakr.domain.operations import Operation, OperationKind, OperationState
from vakr.domain.plurals import counted
from vakr.operations import limits
from vakr.operations.rules import WORDS, Ask, RefusedError, check_refusal, refusal
from vakr.ports.metadata import MetadataUnitOfWork
from vakr.query.catalog_index import read_collectors


@dataclass(frozen=True, slots=True)
class Refused:
    """One device of a request that no collector would do anything for.

    Attributes:
        position: Its first place in the request, from 0.
        device_id: The device as named.
        reason: Why, in operator words.
        known: False when no such device exists.
    """

    position: int
    device_id: DeviceId
    reason: str
    known: bool = True


@dataclass(frozen=True, slots=True)
class Batch:
    """What one request did.

    Attributes:
        queued: New operations with their devices' names, in request order.
        waiting: Operations that were already queued or running, with their devices' names.
    """

    queued: tuple[tuple[Operation, str], ...]
    waiting: tuple[tuple[Operation, str], ...]


class BatchRefusedError(RefusedError):
    """Some devices may not have the operation, so nothing was queued.

    Attributes:
        refused: Each refused device with its reason, in request order.
    """

    def __init__(self, refused: Sequence[Refused]) -> None:
        """Keep the refusals; the message gives the count and the first reason.

        Args:
            refused: At least one refusal.

        Returns:
            None

        Raises:
            None
        """
        self.refused = tuple(refused)
        super().__init__(f"nothing was queued: {counted(len(refused), 'device')} refused; "
                         f"first: {refused[0].reason}")  # fmt: skip


def distinct[T](items: Sequence[T]) -> tuple[T, ...]:
    """Drop repeats, keeping the first of each in order: a repeated device counts once.

    Args:
        items: The request's devices.

    Returns:
        tuple: Each item once.

    Raises:
        None
    """
    return tuple(dict.fromkeys(items))


def refusals(device_ids: Sequence[DeviceId], found: Mapping[DeviceId, Device | None],
             why_not: Callable[[Device], str | None]) -> tuple[Refused, ...]:  # fmt: skip
    """Say why each named device may not have the operation, if it may not.

    Args:
        device_ids: The request, repeats included.
        found: Each named device, or ``None`` when it does not exist.
        why_not: Gives the reason of a device that exists, or ``None``.

    Returns:
        tuple[Refused, ...]: One per refused device, at its first position; empty when none.

    Raises:
        None
    """
    out: list[Refused] = []
    seen: set[DeviceId] = set()
    for n, device_id in enumerate(device_ids):
        if device_id in seen:
            continue
        seen.add(device_id)
        device = found.get(device_id)
        if device is None:
            out.append(Refused(n, device_id, f"no device {device_id}", known=False))
        elif (why := why_not(device)) is not None:
            out.append(Refused(n, device_id, why))
    return tuple(out)


def queue_batch(uow: MetadataUnitOfWork, device_ids: Sequence[DeviceId], ask: Ask,
                default: ReachabilityStrategy, now: datetime) -> Batch:  # fmt: skip
    """Queue one operation for each device that has none, with one audit record.

    Args:
        uow: The open unit of work; the caller commits.
        device_ids: The devices, repeats included.
        ask: What is wanted, and who asks.
        default: ``polling.reachability_strategy``.
        now: When it was asked.

    Returns:
        Batch: What it did.

    Raises:
        BatchRefusedError: If a device is unknown or may not have it.
        RefusedError: If the batch would pass ``MAX_ACTIVE``.
        DuplicateError: If another request wrote first.
        NotFoundError: If the collector of ``ask.target_id`` does not exist.
        StorageError: If the metadata store fails.
    """
    found = {i: uow.devices.get(i) for i in distinct(device_ids)}
    devices = [d for d in found.values() if d is not None]
    # One read more only where a person chose something: then a choice may refuse the device.
    collectors = read_collectors(uow) if any(d.collector_choices for d in devices) else ()
    check = ask.kind is OperationKind.CHECK
    refused = refusals(device_ids, found, check_refusal if check
                       else lambda d: refusal(d, default, collectors))  # fmt: skip
    if refused:
        raise BatchRefusedError(refused)
    active = {d.id: uow.operations.active_for_device(d.id, ask.kind, ask.target_id)
              for d in devices}  # fmt: skip
    fresh = [d for d in devices if active[d.id] is None]
    if fresh and uow.operations.count_active() + len(fresh) > limits.MAX_ACTIVE:
        raise RefusedError(f"{limits.MAX_ACTIVE} operations are already queued or "
                           "running; wait for some to finish (Appendix E.32)")  # fmt: skip
    queued = []
    for d in fresh:
        op = Operation(new_id(OperationId), ask.kind, d.id, OperationState.QUEUED, ask.actor, now,
                       target_id=ask.target_id)  # fmt: skip
        uow.operations.add(op)
        queued.append((op, d.name))
    waiting = tuple((op, d.name) for d in devices if (op := active[d.id]) is not None)
    done = Batch(tuple(queued), waiting)
    uow.audit.append(audit_event(done, devices, ask, now))
    return done


def audit_event(done: Batch, devices: Sequence[Device], ask: Ask, now: datetime) -> AuditEvent:
    """Record one request in one audit event (SEC-018, E.48).

    Args:
        done: What it queued and what was waiting.
        devices: The devices, in request order.
        ask: What was wanted, and who asked.
        now: When it was asked.

    Returns:
        AuditEvent: ``device.rediscover`` or ``device.check``, on the device when there is one.

    Raises:
        None
    """
    only = devices[0].id if len(devices) == 1 else None
    action, what = WORDS[ask.kind]
    summary = _summary(what, done, [d.name for d in devices])
    return AuditEvent(new_id(AuditEventId), now, ask.actor, action, "device", only,
                      AuditOutcome.SUCCESS, summary, ask.request_id)  # fmt: skip


def _summary(what: str, done: Batch, names: Sequence[str]) -> str:
    """Say what one request did: the names, then the counts.

    Args:
        what: What a person calls the operation.
        done: What it queued and what was waiting.
        names: The devices' names, in request order.

    Returns:
        str: One line; at most ``AUDIT_NAMES`` names, then the count of the rest.

    Raises:
        None
    """
    if len(names) == 1:
        op, did = (done.queued or done.waiting)[0][0], "queued" if done.queued else "joined"
        return f"{what} of {names[0]}: {did} operation {op.id}"
    shown = ", ".join(names[: limits.AUDIT_NAMES])
    rest = len(names) - limits.AUDIT_NAMES
    more = f" and {rest} more" if rest > 0 else ""
    return (f"{what} of {len(names)} devices ({shown}{more}): "
            f"{len(done.queued)} queued, {len(done.waiting)} already waiting")  # fmt: skip


def queue_moving(uow: MetadataUnitOfWork, cutoff: datetime) -> bool:
    """Tell whether a collector claimed any operation after ``cutoff`` (E.48).

    A batch waits its turn behind ``discovery_concurrency``, so its last device
    may wait longer than its ``PICKUP`` limit; only a queue that stands still expires.

    Args:
        uow: The open unit of work.
        cutoff: One ``PICKUP`` limit ago.

    Returns:
        bool: True while the queue moves, so nothing queued expires.

    Raises:
        StorageError: If the metadata store fails.
    """
    claimed = uow.operations.last_claimed()
    return claimed is not None and claimed > cutoff
