"""A device's history of hardware changes, newest first (ADR-038, E.46 #8, #63, #64).

Each later read of an object set that changes, adds or loses a value adds
one change to the store, which keeps the newest 200 of each device
(``MAX_CHANGES_PER_DEVICE``). ``GET /api/v1/devices/{uuid}/hardware/history``,
``vakr device hardware DEVICE --history`` and the Changes list of the device
page's Hardware part read them here, in one query.

An old value of ``null`` means the value appeared; a new value of ``null``
means it went. Neither is a missing reading: the change says what the device
reported before and after.

Dependencies:
    dataclasses, datetime, uuid: Frozen records.
    vakr.ports.metadata, vakr.query.detail: The store and the device lookup.

Safety:
    Read-only and blocking: async callers use a worker thread. One device, at
    most 200 changes. Each value is what a device reported: untrusted text of
    at most 1,024 characters (E.46), which every front end escapes.

Example:
    >>> from vakr.domain.object_sets import MAX_CHANGES_PER_DEVICE
    >>> MAX_CHANGES_PER_DEVICE
    200
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from vakr.domain.set_values import ValueChange
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.query.detail import find_device


@dataclass(frozen=True, slots=True)
class HardwareChangeOut:
    """One change of one value that a device reported.

    Attributes:
        id: The change's ID; time-ordered.
        set_name: The object set, such as ``entity-physical``.
        object_name: The object, such as ``serial_num``.
        row_index: Where the row was then (``0`` for a scalar); never identity.
        old_value: The value before; ``null`` when it appeared.
        new_value: The value after; ``null`` when it went.
        source: What read it, such as ``discovery``.
        changed_at: When the read that saw it ended (UTC).
    """

    id: UUID
    set_name: str
    object_name: str
    row_index: str
    old_value: str | None
    new_value: str | None
    source: str
    changed_at: datetime


@dataclass(frozen=True, slots=True)
class HardwareHistory:
    """``GET /api/v1/devices/{uuid}/hardware/history``: a device's changes, newest first.

    Attributes:
        device_id: The device.
        name: Its display name.
        changes: At most 200 (E.46); empty for a device whose values never changed.
    """

    device_id: UUID
    name: str
    changes: tuple[HardwareChangeOut, ...]


def _change(c: ValueChange) -> HardwareChangeOut:
    """Copy a stored change into its shape.

    Args:
        c: The stored change.

    Returns:
        HardwareChangeOut: The shape, without the device.

    Raises:
        None
    """
    return HardwareChangeOut(c.id, c.set_name, c.object_name, c.row_index, c.old_value,
                             c.new_value, c.source, c.changed_at)  # fmt: skip


def read_hardware_history(metadata: MetadataUnitOfWorkFactory, key: str) -> HardwareHistory | None:
    """Read one device's hardware changes, newest first.

    Args:
        metadata: Opens a metadata unit of work; only reads are made.
        key: The device's exact name, UUID, or key in hirdir.

    Returns:
        HardwareHistory | None: The changes; ``None`` when no device matches.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    with metadata() as uow:
        device = find_device(uow, key)
        if device is None:
            return None
        changes = uow.inventory_values.history(device.id)
    return HardwareHistory(device.id, device.name, tuple(map(_change, changes)))
