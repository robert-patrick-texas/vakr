"""Read what discovery stored of many devices, a page at a time (ADR-038, E.46).

The store answers for at most ``MAX_DEVICES_PER_READ`` devices in one query. A
plan and a report may speak of 5,000 (E.43), so these read a page at a time:
a query for each thousand devices, never one for each device.

Dependencies:
    vakr.domain.observed: What is derived from the values.
    vakr.ports.metadata: The store of object sets.

Safety:
    Reads only, inside the caller's unit of work. A value that a device reported
    is untrusted: the store bounds its length, and a caller compares it or sends
    it, and never logs it.

Example:
    >>> first_label("Core-1.Example.NET")
    'core-1'
"""

from collections.abc import Collection, Sequence

from vakr.domain.ids import DeviceId
from vakr.domain.object_sets import SYSTEM_SET
from vakr.domain.observed import system_group
from vakr.domain.set_values import StoredSet
from vakr.ports.metadata import MetadataUnitOfWork
from vakr.ports.metadata.inventory_values import MAX_DEVICES_PER_READ


def stored_sets(uow: MetadataUnitOfWork, ids: Sequence[DeviceId], names: Collection[str]
                ) -> dict[DeviceId, dict[str, StoredSet]]:  # fmt: skip
    """Read some sets of many devices, a page at a time.

    Args:
        uow: The open unit of work.
        ids: The devices.
        names: The sets.

    Returns:
        dict[DeviceId, dict[str, StoredSet]]: Each device's sets by name; a device or a set never
        read is absent.

    Raises:
        StorageError: If the store fails.
    """
    found: dict[DeviceId, dict[str, StoredSet]] = {}
    for start in range(0, len(ids), MAX_DEVICES_PER_READ):
        page = ids[start : start + MAX_DEVICES_PER_READ]
        found |= uow.inventory_values.sets(page, tuple(names))
    return found


def sys_names(uow: MetadataUnitOfWork, ids: Sequence[DeviceId]) -> dict[DeviceId, str]:
    """Read the ``sysName`` that each device reported, for the first match (E.43 #8).

    Args:
        uow: The open unit of work.
        ids: The devices.

    Returns:
        dict[DeviceId, str]: The name in small letters, without a dot at its end; a device
        whose ``sysName`` is blank or was never read is absent.

    Raises:
        StorageError: If the store fails.
    """
    found = stored_sets(uow, ids, (SYSTEM_SET,))
    names = {key: system_group(sets.get(SYSTEM_SET)).name for key, sets in found.items()}
    return {key: name.casefold().rstrip(".") for key, name in names.items() if name}


def first_label(name: str) -> str:
    """Return the first label of a DNS name, in small letters.

    Args:
        name: A name such as ``sysName``.

    Returns:
        str: The part before the first dot.

    Raises:
        None
    """
    return name.casefold().split(".", 1)[0]
