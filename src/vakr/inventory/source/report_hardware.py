"""What vakr saw of a device's hardware, in the columns of hirdir's report (P-336, E.46).

An item's row gives the vendor, the PID and the serial number of its chassis, or
of a stack's active member, with ``hardware_observed_at``. A stack's row gives
``observed_members``, what was seen at each switch number, with
``members_observed_at``. hirdir takes these since 0.9.20.

Only what was seen is sent: a value that is missing is left out, never sent
blank (DISC-008), and the vendor is the device's own words, never the name that
vakr works out (``vakr.domain.maker``, E.46 #38, E.76). A read counts while the device
still has the address and the hirdir key that it had when the read began (E.46
#39). New hardware comes with a new key or a new address, so a read of the old
hardware never counts for the new. A rename, a change of state or a pull that
changes other fields keeps it.

Dependencies:
    vakr.domain.observed_identity: What is derived from the stored sets.
    vakr.domain.inventory: The device as it is now.
    vakr.inventory.source.kept: How a moment is written.

Safety:
    Pure. A value comes from a device and is untrusted. One that is longer than
    hirdir takes, or holds a character that cannot be printed or seen, is left out:
    hirdir would refuse the whole row.

Example:
    >>> _text("  FOC0000A101 ", 100), _text("", 100)
    ('FOC0000A101', None)
"""

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from vakr.domain.hardware import StackMember, StackRole
from vakr.domain.hidden import hidden_problem
from vakr.domain.ids import DeviceId
from vakr.domain.inventory import Device
from vakr.domain.model_catalog import ModelIndex, recognized
from vakr.domain.object_sets import ENTITY_SET, STACKWISE_SET
from vakr.domain.observed_identity import device_hardware
from vakr.domain.set_values import ReadOutcome, StoredSet
from vakr.inventory.source.kept import stamp
from vakr.query.hardware_model import model_differences

GROUPS = "device_groups"
"""hirdir's file of device groups, where a stack's row goes."""
LIMITS = {"vendor": 200, "pid": 100, "serial_number": 100}
"""The longest text that hirdir takes in each field of what was seen."""
_ROLES = {StackRole.MASTER: "master", StackRole.STANDBY: "standby", StackRole.MEMBER: "member"}
"""hirdir's word for each role. A switch that is not a member is not sent (E.46 #37)."""
_COUNTED = frozenset({ReadOutcome.COMPLETE, ReadOutcome.PARTIAL})


def seen_columns(sets: Mapping[str, StoredSet], entity: str, device: Device) -> dict[str, Any]:
    """Return what a row says of the hardware that vakr saw.

    Args:
        sets: The device's stored sets by name.
        entity: The file that the row goes in: ``items`` or ``device_groups``.
        device: The device as it is now.

    Returns:
        dict[str, Any]: hirdir's columns; empty when nothing that counts was seen.

    Raises:
        None
    """
    entity_at = _counted_at(sets.get(ENTITY_SET), device)
    if entity_at is None:
        return {}
    found = device_hardware(sets)
    if entity == GROUPS:
        stack_at = _counted_at(sets.get(STACKWISE_SET), device)
        members = [seen for one in found.members if (seen := _member(one)) is not None]
        if stack_at is None or not members:
            return {}
        return {"observed_members": members, "members_observed_at": stamp(min(entity_at, stack_at))}
    said = found.identity
    item = {"observed_vendor": _text(said.vendor, LIMITS["vendor"]),
            "observed_pid": _text(said.pid, LIMITS["pid"]),
            "observed_serial_number": _text(said.serial_number,
                                            LIMITS["serial_number"])}  # fmt: skip
    item = {name: value for name, value in item.items() if value is not None}
    return item | {"hardware_observed_at": stamp(entity_at)} if item else {}


def _counted_at(stored: StoredSet | None, device: Device) -> datetime | None:
    """Say when a read began, if it counts for the report (E.46 #39).

    Args:
        stored: The stored set, or ``None`` when it was never read.
        device: The device as it is now.

    Returns:
        datetime | None: The moment; ``None`` for a read that failed in part or whole or
        found nothing the device has, for a device with no hirdir key, and for a read made
        at another address or with another key, or with either not known.

    Raises:
        None
    """
    read = None if stored is None else stored.read
    if read is None or read.outcome not in _COUNTED or read.failed or device.hid is None:
        return None
    return read.read_at if read.polled_as == device.polled_as else None


def _member(one: StackMember) -> dict[str, Any] | None:
    """Write what was seen at one switch number.

    Args:
        one: The member.

    Returns:
        dict[str, Any] | None: ``{position, serial_number, vendor, pid, role}``, each value
        that was seen; ``None`` for a switch that is not a member now, such as one only
        provisioned (E.46 #37).

    Raises:
        None
    """
    if one.role is StackRole.NOT_MEMBER:
        return None
    said = {"position": one.switch_number,
            "serial_number": _text(one.serial_number, LIMITS["serial_number"]),
            "vendor": _text(one.vendor, LIMITS["vendor"]), "pid": _text(one.model, LIMITS["pid"]),
            "role": _ROLES.get(one.role) if one.role is not None else None}  # fmt: skip
    return {name: value for name, value in said.items() if value is not None}


def _text(value: str | None, limit: int) -> str | None:
    """Return a text that hirdir takes, or ``None``.

    Args:
        value: The text that the device gave.
        limit: The longest text that hirdir takes there.

    Returns:
        str | None: The text without surrounding space; ``None`` when it is blank, longer,
        or holds a character that cannot be printed or seen.

    Raises:
        None
    """
    text = (value or "").strip()
    # hirdir refuses a character that shows nothing (P-390), which can still print:
    # E.41 #19's rule is the same as hirdir's.
    fits = text and len(text) <= limit and text.isprintable() and hidden_problem(text) is None
    return text if fits else None


def model_notes(devices: Sequence[Device], sets: Mapping[DeviceId, Mapping[str, StoredSet]],
                index: ModelIndex) -> list[dict[str, str]]:  # fmt: skip
    """List where hirdir's model or vendor is not the one that vakr recognizes (E.47 #4, E.49 #6).

    The same differences that the device's hardware view lists, from the same
    function. The report to hirdir stays as it is (E.47 #5): ``--dry-run`` shows them.

    Args:
        devices: The devices of the report.
        sets: Each device's stored hardware sets.
        index: The catalog, indexed once.

    Returns:
        list[dict[str, str]]: ``{device, field, declared, observed}`` for each difference.

    Raises:
        None
    """
    out = []
    for d in devices:
        seen = device_hardware(sets.get(d.id, {}))
        found = recognized(index, seen)
        out += [{"device": d.name, "field": one.field, "declared": one.declared,
                 "observed": one.observed}
                for one in model_differences(d.from_source.hardware, seen, found)]  # fmt: skip
    return out
