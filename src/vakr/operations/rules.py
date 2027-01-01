"""Who may have a rediscovery or a check, and the shapes requests use (DISC-003, MPOS-011, SEC-018).

``refusal`` says, in operator words, why no collector would rediscover a
device, so the API and the CLI refuse at once instead of queueing an
operation that would only expire. ``check_refusal`` does the same for a
check, which every device may have but a retired one (E.85).
``clean_actor`` makes any requester name storable in an operation record.

Dependencies:
    vakr.domain: Devices, operations, enums, errors.
    vakr.query.reads_from: Which collector reads a device by SNMP (E.83 #4).

Safety:
    Pure.

Example:
    >>> clean_actor("  cli:alice   (sudo) ")
    'cli:alice (sudo)'
"""

from collections.abc import Sequence
from dataclasses import dataclass

from vakr.domain.catalog import Collector
from vakr.domain.enums import AdminState, ReachabilityStrategy
from vakr.domain.errors import DomainError
from vakr.domain.ids import CollectorId
from vakr.domain.inventory import Device
from vakr.domain.operations import MAX_ACTOR_LENGTH, Operation, OperationKind
from vakr.domain.source import SNMP_POLLED
from vakr.query.reads_from import reads_from

WORDS = {OperationKind.REDISCOVERY: ("device.rediscover", "manual rediscovery"),
         OperationKind.CHECK: ("device.check", "check")}  # fmt: skip
"""The audit action of each kind, and what a person calls it."""


class RefusedError(DomainError):
    """The request cannot become an operation; the message says why and what to do."""


@dataclass(frozen=True, slots=True)
class Requested:
    """The answer to a rediscovery request.

    Attributes:
        operation: The operation to follow.
        created: False when the device already had one queued or running.
    """

    operation: Operation
    created: bool


@dataclass(frozen=True, slots=True)
class Ask:
    """What one request wants done, for each of its devices.

    Attributes:
        kind: A rediscovery or a check.
        actor: The cleaned requester name.
        request_id: API request ID for the audit record, if any.
        target_id: The one collector that shall do it; ``None`` for every one (a check), or
            for the one that reads the device (a rediscovery).
    """

    kind: OperationKind
    actor: str
    request_id: str | None = None
    target_id: CollectorId | None = None


def clean_actor(actor: str) -> str:
    """Make a requester name storable: one line, trimmed, at most ``MAX_ACTOR_LENGTH``.

    Args:
        actor: Username, ``local:<account>``, or ``cli:<login>``.

    Returns:
        str: The cleaned name; ``unknown`` for an empty one.

    Raises:
        None
    """
    clean = " ".join("".join(c for c in actor if c.isprintable()).split())
    return (clean or "unknown")[:MAX_ACTOR_LENGTH].strip()


def refusal(
    device: Device, default: ReachabilityStrategy, collectors: Sequence[Collector] = ()
) -> str | None:
    """Say why no collector would rediscover a device, if none would (DISC-003, MPOS-010).

    Args:
        device: The device.
        default: ``polling.reachability_strategy``, for devices without an override.
        collectors: Every collector, where the device has a choice for one of them.

    Returns:
        str | None: The reason in operator words, or ``None`` when it may be rediscovered.

    Raises:
        None
    """
    if device.admin_state is AdminState.PING:
        return f"{device.name} is in the Ping state: ICMP only, so there is nothing to discover"
    if device.admin_state not in SNMP_POLLED:
        return (f"{device.name} is {device.admin_state.value}; rediscovery runs only for "
                "enabled devices and devices in maintenance")  # fmt: skip
    if device.credential_ref is None:
        return f"{device.name} has no SNMP credential, so there is nothing to discover"
    if (device.reachability or default) is ReachabilityStrategy.ICMP_ONLY:
        return f"{device.name} is polled icmp_only, without SNMP, so there is nothing to discover"
    if collectors and reads_from(device, collectors, None) is None:
        return f"{device.name} is not On at any collector, so there is nothing to discover"
    return None


def check_refusal(device: Device) -> str | None:
    """Say why no collector would check a device, if none would (MPOS-011, E.85).

    Args:
        device: The device.

    Returns:
        str | None: The reason for a retired device; ``None`` for every other one, also where
        nothing polls it: a check is how a person finds out what would answer.

    Raises:
        None
    """
    if device.admin_state is AdminState.RETIRED:
        return f"{device.name} is retired; a check runs only for a device that is not"
    return None
