"""Manual rediscovery of many devices in one request, all or none (DISC-003, DISC-010, E.48).

The device list's **Discover now**, ``POST /api/v1/devices/rediscovery`` and
``vakr device rediscover`` name 1 to ``MAX_BATCH`` devices. Each device is
checked with ``refusal``'s rules first, and an unknown device is refused
too: when any device is refused, nothing is queued, and ``BatchRefusedError``
lists each one with its reason. A device that already has a rediscovery
queued or running is not queued again: the answer lists it as waiting. Each
device gets its own operation, as in E.32, so ``vakr inventory operations``
and the device page follow it as before.

Dependencies:
    vakr.domain: Devices, operations, enums.
    vakr.operations.rules, limits: The reasons and the bounds.

Safety:
    Pure, but for ``queue_moving``'s one read. Reasons name the device, never a secret.

Example:
    >>> distinct(["b", "a", "b"])
    ('b', 'a')
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from vakr.domain.control import AuditEvent
from vakr.domain.enums import AuditOutcome, ReachabilityStrategy
from vakr.domain.ids import AuditEventId, DeviceId, new_id
from vakr.domain.inventory import Device
from vakr.domain.operations import Operation
from vakr.domain.plurals import counted
from vakr.operations import limits
from vakr.operations.rules import RefusedError, refusal
from vakr.ports.metadata import MetadataUnitOfWork


@dataclass(frozen=True, slots=True)
class Refused:
    """One device of a request that no collector would rediscover.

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
    """Some devices may not be rediscovered, so nothing was queued.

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
             default: ReachabilityStrategy) -> tuple[Refused, ...]:  # fmt: skip
    """Say why each named device may not be rediscovered, if it may not.

    Args:
        device_ids: The request, repeats included.
        found: Each named device, or ``None`` when it does not exist.
        default: ``polling.reachability_strategy``.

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
        elif (why := refusal(device, default)) is not None:
            out.append(Refused(n, device_id, why))
    return tuple(out)


def audit_event(done: Batch, devices: Sequence[Device], actor: str, rid: str | None,
                now: datetime) -> AuditEvent:  # fmt: skip
    """Record one request in one audit event (SEC-018, E.48).

    Args:
        done: What it queued and what was waiting.
        devices: The devices, in request order.
        actor: The cleaned requester name.
        rid: API request ID, if any.
        now: When it was asked.

    Returns:
        AuditEvent: ``device.rediscover``, on the device when there is one.

    Raises:
        None
    """
    only = devices[0].id if len(devices) == 1 else None
    summary = _summary(done, [d.name for d in devices])
    return AuditEvent(new_id(AuditEventId), now, actor, "device.rediscover", "device", only,
                      AuditOutcome.SUCCESS, summary, rid)  # fmt: skip


def _summary(done: Batch, names: Sequence[str]) -> str:
    """Say what one request did: the names, then the counts.

    Args:
        done: What it queued and what was waiting.
        names: The devices' names, in request order.

    Returns:
        str: One line; at most ``AUDIT_NAMES`` names, then the count of the rest.

    Raises:
        None
    """
    if len(names) == 1:
        op, what = (done.queued or done.waiting)[0][0], "queued" if done.queued else "joined"
        return f"manual rediscovery of {names[0]}: {what} operation {op.id}"
    shown = ", ".join(names[: limits.AUDIT_NAMES])
    rest = len(names) - limits.AUDIT_NAMES
    more = f" and {rest} more" if rest > 0 else ""
    return (f"manual rediscovery of {len(names)} devices ({shown}{more}): "
            f"{len(done.queued)} queued, {len(done.waiting)} already waiting")  # fmt: skip


def queue_moving(uow: MetadataUnitOfWork, cutoff: datetime) -> bool:
    """Tell whether a collector claimed any operation after ``cutoff`` (E.48).

    A batch waits its turn behind ``discovery_concurrency``, so its last device
    may wait longer than ``PICKUP_LIMIT``; only a queue that stands still expires.

    Args:
        uow: The open unit of work.
        cutoff: One ``PICKUP_LIMIT`` ago.

    Returns:
        bool: True while the queue moves, so nothing queued expires.

    Raises:
        StorageError: If the metadata store fails.
    """
    claimed = uow.operations.last_claimed()
    return claimed is not None and claimed > cutoff
