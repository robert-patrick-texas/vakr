"""What vakr recognizes of each device, kept while the device reports the same (E.61 #23).

The hardware columns, the filter by model and the kind of every device come from the
object sets that discovery stored: some dozens of values for each device. ``HardwareMemory``
derives them once for each read of a device, and keeps only what the lists show. It asks
the store for the time and the outcome of each device's last reads with every answer, so a
new read, or a new copy of the catalog, is seen at once.

Dependencies:
    vakr.domain: The derivation and the recognition.
    vakr.inventory.catalog_watch: The process's copy of the catalog, indexed once.
    vakr.inventory.source.seen: ``stored_sets``, a page of 1,000 devices to a query.

Safety:
    Thread-safe, and bounded: at most one small record for each of ``most`` devices. The text
    comes from the devices and from hirdir and is untrusted: every front end escapes it.

Example:
    >>> from vakr.adapters.memory import memory_uow_factory
    >>> with memory_uow_factory()() as uow:
    ...     HardwareMemory().of(uow, ())
    {}
"""

import threading
from collections.abc import Hashable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from vakr.domain.ids import DeviceId
from vakr.domain.maker import maker
from vakr.domain.model_catalog import ModelIndex, model_label
from vakr.domain.observed_identity import HARDWARE_SETS, DeviceHardware, device_hardware
from vakr.domain.set_values import MissingReason
from vakr.inventory.catalog_watch import CatalogWatch
from vakr.inventory.source.seen import stored_sets
from vakr.ports.metadata import MetadataUnitOfWork
from vakr.ports.metadata.inventory_values import MAX_DEVICES_PER_READ
from vakr.query.hardware_model import seen_model
from vakr.query.labels import REASON_WORDS
from vakr.query.settings import QueryLimits
from vakr.query.views import Reading, missing

CATALOG_UNREAD = "catalog not read"
"""The Model cell's reason while this process has no copy of the catalog (E.49 #4)."""


@dataclass(frozen=True, slots=True)
class SeenHardware:
    """What the lists show of one device's hardware.

    Attributes:
        cells: The fields of ``DeviceRow`` that start with ``observed_``.
        entry: The recognized model's key in the catalog; ``None`` when none is recognized.
        type: That model's type, such as ``switch``; ``None`` without one.
        catalog_read: False while this process has no copy of the catalog (E.49 #4), so
            that nothing can be said of the model.
    """

    cells: Mapping[str, Any]
    entry: UUID | None = None
    type: str | None = None
    catalog_read: bool = True


def observed(seen: DeviceHardware, index: ModelIndex | None) -> SeenHardware:
    """Return a row's hardware columns: what the device reports, and the model recognized.

    Args:
        seen: The derived hardware.
        index: The catalog, indexed; ``None`` while this process has read no copy.

    Returns:
        SeenHardware: The maker by the one rule (E.76), PID, serial number and model, each
        a reading ("—" with its reason in words when missing), and the model.

    Raises:
        None
    """
    i, made = seen.identity, maker(seen, index)
    why = {**i.reasons, "vendor": made.reason or MissingReason.NOT_FOUND}
    found = {"vendor": made.name, "pid": i.pid, "serial_number": i.serial_number}
    out: dict[str, Any] = {
        f"observed_{key}": Reading(value, value) if value is not None
        else missing(REASON_WORDS[why.get(key, MissingReason.NOT_FOUND)])
        for key, value in found.items()
    }  # fmt: skip
    if index is None and made.name is None and i.number is not None and not i.two_makers:
        out["observed_vendor"] = missing(CATALOG_UNREAD)  # the catalog may name the number
    if index is None:  # storage trouble, never "not found" on every row (blueprint 4.3)
        out |= {"observed_model": missing(CATALOG_UNREAD), "observed_catalog_entry_hid": None}
        return SeenHardware(out, catalog_read=False)
    recognized, model = seen_model(index, seen)
    label = model_label(model.model_name, model.pid)
    gone = model.reasons.get("catalog_entry_hid", MissingReason.NOT_FOUND)
    out["observed_model"] = Reading(label, label) if label else missing(REASON_WORDS[gone])
    out["observed_catalog_entry_hid"] = model.catalog_entry_hid
    entry = recognized.entry
    return SeenHardware(out, entry.hid if entry else None, entry.type or None if entry else None)


class HardwareMemory:
    """What each device was last seen to be, by the stamp of its reads."""

    def __init__(self, catalog: CatalogWatch | None = None,
                 most: int = QueryLimits().max_devices) -> None:  # fmt: skip
        """Start with nothing seen.

        Args:
            catalog: The process's copy of the catalog; a private one when ``None``.
            most: Most devices to keep (E.29).

        Returns:
            None

        Raises:
            None
        """
        self._catalog, self._most = catalog or CatalogWatch(), most
        self._lock = threading.Lock()
        self._index: ModelIndex | None = None
        self._seen: dict[DeviceId, tuple[Hashable, SeenHardware]] = {}

    def of(self, uow: MetadataUnitOfWork, ids: Sequence[DeviceId]
           ) -> dict[DeviceId, SeenHardware]:  # fmt: skip
        """Return what is seen of some devices, deriving only what is new.

        Args:
            uow: An open unit of work; only reads are made.
            ids: The devices.

        Returns:
            dict[DeviceId, SeenHardware]: One for each device, in the same order.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        stamps: dict[DeviceId, Hashable] = dict.fromkeys(ids)
        for start in range(0, len(ids), MAX_DEVICES_PER_READ):
            page = ids[start : start + MAX_DEVICES_PER_READ]
            stamps |= uow.inventory_copy.set_stamps(page, HARDWARE_SETS)
        index = self._catalog.index(uow)
        with self._lock:
            held = dict(self._seen) if index is self._index else {}
        known = {key: kept[1] for key, stamp in stamps.items()
                 if (kept := held.get(key)) is not None and kept[0] == stamp}  # fmt: skip
        new = [key for key in stamps if key not in known]
        stored = stored_sets(uow, new, HARDWARE_SETS)
        known |= {key: observed(device_hardware(stored.get(key, {})), index) for key in new}
        self._keep(index, held | {key: (stamps[key], known[key]) for key in new})
        return {key: known[key] for key in stamps}

    def _keep(
        self, index: ModelIndex | None, seen: dict[DeviceId, tuple[Hashable, SeenHardware]]
    ) -> None:
        """Hold what is seen for the next answer, the newest devices of ``most``.

        Args:
            index: The catalog that it was recognized with.
            seen: What is seen, by device.

        Returns:
            None

        Raises:
            None
        """
        for key in list(seen)[: max(len(seen) - self._most, 0)]:
            del seen[key]
        with self._lock:
            self._index, self._seen = index, seen
