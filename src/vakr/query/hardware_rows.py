"""The device list's hardware columns, and its filter by the recognized model (E.46 #67, E.49).

``with_observed`` adds to a page of the device list the maker's one name (E.76), the
PID and serial number that each device reports, and the model that vakr recognizes from the
catalog (``observed_catalog_entry_hid`` and the model's name). ``types_seen`` gives
the type of each recognized model, and ``of_model`` keeps the devices whose recognized
model is the one asked for, by the same rule. All three ask one ``HardwareMemory``,
which the query service keeps: it derives a device's hardware once for each read of
the device, and it reads the catalog at most every 5 minutes (E.49 #1, E.61 #23).
A device with no
recognized model shows a dash with its reason: never a guess, and never
hirdir's declared model (E.46 #14).

Dependencies:
    vakr.query.hardware_memory: What is recognized of each device.
    vakr.ports.metadata: The store of object-set values and the catalog.
    vakr.query.views: The rows.

Safety:
    Read-only and blocking: async callers use a worker thread. A model's name comes
    from hirdir and is untrusted: every front end escapes it where it shows it.

Example:
    >>> with_observed(lambda: None, (), HardwareMemory())
    ()
"""

from collections.abc import Sequence
from dataclasses import replace
from uuid import UUID

from vakr.domain.errors import StorageError
from vakr.domain.ids import DeviceId
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.query.hardware_memory import HardwareMemory, SeenHardware
from vakr.query.views import DeviceRow


def _read(metadata: MetadataUnitOfWorkFactory, rows: Sequence[DeviceRow], memory: HardwareMemory
          ) -> dict[DeviceId, SeenHardware]:  # fmt: skip
    """Return what is seen of the rows' hardware.

    Args:
        metadata: Opens a metadata unit of work; only reads are made.
        rows: The rows: at most the inventory's 5,000 (E.29).
        memory: What the process knows already.

    Returns:
        dict[DeviceId, SeenHardware]: One for each row.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    with metadata() as uow:
        return memory.of(uow, [r.device_id for r in rows])


def with_observed(metadata: MetadataUnitOfWorkFactory, rows: Sequence[DeviceRow],
                  memory: HardwareMemory) -> tuple[DeviceRow, ...]:  # fmt: skip
    """Add the hardware columns and the kind to a page of rows.

    Args:
        metadata: Opens a metadata unit of work; only reads are made.
        rows: One page of the device list: at most 500 rows (E.19).
        memory: What the process knows already.

    Returns:
        tuple[DeviceRow, ...]: The rows, in the same order.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    if not rows:
        return ()
    seen = _read(metadata, rows, memory)
    return tuple(replace(r, **seen[r.device_id].cells, kind=seen[r.device_id].type or r.kind)
                 for r in rows)  # fmt: skip


def types_seen(metadata: MetadataUnitOfWorkFactory, rows: Sequence[DeviceRow],
               memory: HardwareMemory) -> dict[DeviceId, str]:  # fmt: skip
    """Return the type of each device's recognized model, such as ``switch`` (E.60 #17).

    Args:
        metadata: Opens a metadata unit of work; only reads are made.
        rows: The rows: at most the inventory's 5,000 (E.29).
        memory: What the process knows already.

    Returns:
        dict[DeviceId, str]: The types; a device without a recognized model, or whose model
        has no type, is left out.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    if not rows:
        return {}
    seen = _read(metadata, rows, memory)
    return {key: found.type for key, found in seen.items() if found.type}


def of_model(metadata: MetadataUnitOfWorkFactory, rows: Sequence[DeviceRow],
             model: UUID, memory: HardwareMemory) -> list[DeviceRow]:  # fmt: skip
    """Keep the rows whose recognized model is this catalog entry (E.49 #2).

    Args:
        metadata: Opens a metadata unit of work; only reads are made.
        rows: The rows that pass the other filters.
        model: The catalog entry's ``hid``.
        memory: What the process knows already.

    Returns:
        list[DeviceRow]: Those rows, in the same order.

    Raises:
        StorageError: If the metadata store cannot be read, or this process has read
            no copy of the catalog yet: the filter can't tell, so it answers nothing.
    """
    if not rows:
        return []
    seen = _read(metadata, rows, memory)
    if not all(s.catalog_read for s in seen.values()):
        # an empty list would say that no device has this model (E.49 #4)
        raise StorageError("the model catalog can't be read yet", retryable=True)
    return [r for r in rows if seen[r.device_id].entry == model]
