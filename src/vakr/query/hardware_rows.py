"""The device list's hardware columns, and its filter by the recognized model (E.46 #67, E.49).

``with_observed`` adds to a page of the device list what each device reports
(vendor, PID, serial number) and the model that vakr recognizes from the
catalog (``observed_catalog_entry_hid`` and the model's name). It reads the
page's stored sets in one query and the catalog once, and indexes the catalog
once (``ModelIndex``), so a page of 500 rows makes no query per row and no
pass over the catalog per row. The query service keeps one ``CatalogWatch``, so
the catalog is read at most every 5 minutes, not at every list (E.49 #1).
``of_model`` keeps the devices whose recognized model is the one asked for, by
the same rule. A device with no
recognized model shows a dash with its reason: never a guess, and never
hirdir's declared model (E.46 #14).

Dependencies:
    vakr.domain: The derivation and the recognition.
    vakr.inventory.source.seen: ``stored_sets``, a page of 1,000 devices to a query.
    vakr.inventory.catalog_watch: The process's copy of the catalog, indexed once.
    vakr.ports.metadata: The store of object-set values and the catalog.
    vakr.query.hardware, hardware_model, views: Reasons in words, the model's shape, the rows.

Safety:
    Read-only and blocking: async callers use a worker thread. A model's name comes
    from hirdir and is untrusted: every front end escapes it where it shows it.

Example:
    >>> with_observed(lambda: None, (), CatalogWatch())
    ()
"""

from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any
from uuid import UUID

from vakr.domain.errors import StorageError
from vakr.domain.ids import DeviceId
from vakr.domain.model_catalog import ModelIndex, model_label, recognized
from vakr.domain.observed_identity import HARDWARE_SETS, DeviceHardware, device_hardware
from vakr.domain.set_values import MissingReason
from vakr.inventory.catalog_watch import CatalogWatch
from vakr.inventory.source.seen import stored_sets
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.query.hardware_model import seen_model
from vakr.query.labels import REASON_WORDS
from vakr.query.views import DeviceRow, Reading, missing

CATALOG_UNREAD = "catalog not read"
"""The Model cell's reason while this process has no copy of the catalog (E.49 #4)."""


def observed_readings(seen: DeviceHardware, index: ModelIndex | None) -> dict[str, Any]:
    """Return a row's hardware columns: what the device reports, and the model recognized.

    Args:
        seen: The derived hardware.
        index: The catalog, indexed; ``None`` while this process has read no copy.

    Returns:
        dict[str, Any]: ``observed_vendor``, ``observed_pid``, ``observed_serial_number``
        and ``observed_model``, each a reading ("—" with its reason in words when missing),
        and ``observed_catalog_entry_hid``.

    Raises:
        None
    """
    i = seen.identity
    found = {"vendor": i.vendor, "pid": i.pid, "serial_number": i.serial_number}
    out: dict[str, Any] = {
        f"observed_{key}": Reading(value, value) if value is not None
        else missing(REASON_WORDS[i.reasons.get(key, MissingReason.NOT_FOUND)])
        for key, value in found.items()
    }  # fmt: skip
    if index is None:  # storage trouble, never "not found" on every row (blueprint 4.3)
        return out | {"observed_model": missing(CATALOG_UNREAD), "observed_catalog_entry_hid": None}
    model = seen_model(index, seen)[1]
    label = model_label(model.model_name, model.pid)
    why = model.reasons.get("catalog_entry_hid", MissingReason.NOT_FOUND)
    out["observed_model"] = Reading(label, label) if label else missing(REASON_WORDS[why])
    return out | {"observed_catalog_entry_hid": model.catalog_entry_hid}


def _read(metadata: MetadataUnitOfWorkFactory, rows: Sequence[DeviceRow], catalog: CatalogWatch
          ) -> tuple[dict[DeviceId, DeviceHardware], ModelIndex | None]:  # fmt: skip
    """Read the rows' hardware sets, one query for each 1,000 devices, and the catalog's index.

    Args:
        metadata: Opens a metadata unit of work; only reads are made.
        rows: The rows: at most the inventory's 5,000 (E.29).
        catalog: The process's copy of the catalog, read again when due.

    Returns:
        tuple: Each row's derived hardware by device, and the catalog, indexed once;
        ``None`` for the catalog while this process has read no copy (E.49 #4).

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    with metadata() as uow:
        found = stored_sets(uow, [r.device_id for r in rows], HARDWARE_SETS)
        index = catalog.index(uow)
    return {r.device_id: device_hardware(found.get(r.device_id, {})) for r in rows}, index


def _types(seen: Mapping[DeviceId, DeviceHardware], index: ModelIndex | None
           ) -> dict[DeviceId, str]:  # fmt: skip
    """Name the type of each recognized model, such as ``switch`` (E.60 #17).

    Args:
        seen: The derived hardware by device.
        index: The catalog, indexed; ``None`` while this process has read no copy.

    Returns:
        dict[DeviceId, str]: The types; a device without a recognized model, or whose model
        has no type, is left out.

    Raises:
        None
    """
    if index is None:
        return {}
    found = ((key, recognized(index, hardware).entry) for key, hardware in seen.items())
    return {key: entry.type for key, entry in found if entry is not None and entry.type}


def with_observed(metadata: MetadataUnitOfWorkFactory, rows: Sequence[DeviceRow],
                  catalog: CatalogWatch) -> tuple[DeviceRow, ...]:  # fmt: skip
    """Add the hardware columns and the kind to a page of rows: one read of the sets, one index.

    Args:
        metadata: Opens a metadata unit of work; only reads are made.
        rows: One page of the device list: at most 500 rows (E.19).
        catalog: The process's copy of the catalog, read again when due.

    Returns:
        tuple[DeviceRow, ...]: The rows, in the same order.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    if not rows:
        return ()
    seen, index = _read(metadata, rows, catalog)
    types = _types(seen, index)
    return tuple(replace(r, **observed_readings(seen[r.device_id], index),
                         kind=types.get(r.device_id) or r.kind) for r in rows)  # fmt: skip


def types_seen(metadata: MetadataUnitOfWorkFactory, rows: Sequence[DeviceRow],
               catalog: CatalogWatch) -> dict[DeviceId, str]:  # fmt: skip
    """Return the type of each device's recognized model, such as ``switch`` (E.60 #17).

    Args:
        metadata: Opens a metadata unit of work; only reads are made.
        rows: The rows: at most the inventory's 5,000 (E.29).
        catalog: The process's copy of the catalog, read again when due.

    Returns:
        dict[DeviceId, str]: The types; a device without a recognized model, or whose model
        has no type, is left out.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    if not rows:
        return {}
    return _types(*_read(metadata, rows, catalog))


def of_model(metadata: MetadataUnitOfWorkFactory, rows: Sequence[DeviceRow],
             model: UUID, catalog: CatalogWatch) -> list[DeviceRow]:  # fmt: skip
    """Keep the rows whose recognized model is this catalog entry (E.49 #2).

    Args:
        metadata: Opens a metadata unit of work; only reads are made.
        rows: The rows that pass the other filters.
        model: The catalog entry's ``hid``.
        catalog: The process's copy of the catalog, read again when due.

    Returns:
        list[DeviceRow]: Those rows, in the same order.

    Raises:
        StorageError: If the metadata store cannot be read, or this process has read
            no copy of the catalog yet: the filter can't tell, so it answers nothing.
    """
    if not rows:
        return []
    seen, index = _read(metadata, rows, catalog)
    if index is None:  # an empty list would say that no device has this model (E.49 #4)
        raise StorageError("the model catalog can't be read yet", retryable=True)
    return [r for r in rows
            if (e := recognized(index, seen[r.device_id]).entry) and e.hid == model]  # fmt: skip
