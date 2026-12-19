"""In-memory object-set values: current values, last reads and history (ADR-038, META-001).

The reference implementation of ``InventoryValueRepository``. Reads and
values are unversioned rows keyed by a UUID derived from their natural key,
so the shared ``Transaction`` can stage, replace and delete them. The rules
of a read are ``vakr.domain.set_changes``, as in SQLite.

Dependencies:
    hashlib, uuid: The derived row keys.
    vakr.adapters.memory.metadata_store: The transaction.
    vakr.domain: The stored records and their rules.

Safety:
    Values are what devices report about themselves; nothing here logs.

Example:
    >>> from vakr.adapters.memory.metadata_store import MemoryMetadataStore, Transaction
    >>> MemoryInventoryValueRepository(Transaction(MemoryMetadataStore())).sets([])
    {}
"""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from vakr.adapters.memory.metadata_store import Transaction
from vakr.domain.errors import ValidationError
from vakr.domain.ids import DeviceId
from vakr.domain.object_sets import MAX_CHANGES_PER_DEVICE
from vakr.domain.set_changes import apply_read
from vakr.domain.set_values import SetRead, SetValue, StoredSet, ValueChange
from vakr.domain.timestamps import to_epoch_us
from vakr.ports.metadata.inventory_values import MAX_DEVICES_PER_READ


@dataclass(frozen=True, slots=True)
class _Row:
    """A read or a value wrapped with the derived key the shared transaction stages by.

    Attributes:
        id: UUID derived from the natural key.
        item: The read or the value.
    """

    id: UUID
    item: SetRead | SetValue


def _row_key(*parts: object) -> UUID:
    """Derive the staging key of a natural key.

    Args:
        *parts: The key's parts.

    Returns:
        UUID: A stable key; the NUL separator keeps the parts apart.

    Raises:
        None
    """
    text = "\0".join(str(p) for p in parts)
    return UUID(bytes=hashlib.sha256(text.encode()).digest()[:16])


class MemoryInventoryValueRepository:
    """Object-set values in one unit of work."""

    def __init__(self, tx: Transaction) -> None:
        """Bind the repository to a transaction.

        Args:
            tx: The unit of work's transaction.

        Returns:
            None

        Raises:
            None
        """
        self._tx = tx

    def sets(
        self, device_ids: Sequence[DeviceId], set_names: Sequence[str] | None = None
    ) -> dict[DeviceId, dict[str, StoredSet]]:
        """Return the stored sets of some devices; see ``InventoryValueRepository``.

        Args:
            device_ids: 0 to ``MAX_DEVICES_PER_READ`` devices.
            set_names: The sets to read; ``None`` reads every set.

        Returns:
            dict[DeviceId, dict[str, StoredSet]]: Device to set name to what is stored.

        Raises:
            ValidationError: For too many devices.
        """
        if len(device_ids) > MAX_DEVICES_PER_READ:
            raise ValidationError(f"read at most {MAX_DEVICES_PER_READ} devices at once",
                                  field="device_ids")  # fmt: skip
        wanted = set(device_ids)

        def taken(item: SetRead | SetValue) -> bool:
            """Tell whether the caller asked for this item.

            Args:
                item: A read or a value.

            Returns:
                bool: True for a wanted device and set.

            Raises:
                None
            """
            return item.device_id in wanted and (set_names is None or item.set_name in set_names)

        values: dict[tuple[DeviceId, str], list[SetValue]] = {}
        for row in self._tx.records("inventory_value"):
            if taken(row.item):
                values.setdefault((row.item.device_id, row.item.set_name), []).append(row.item)
        found: dict[DeviceId, dict[str, StoredSet]] = {}
        for row in self._tx.records("inventory_read"):
            read = row.item
            if taken(read):
                mine = sorted(values.get((read.device_id, read.set_name), ()),
                              key=lambda v: (v.object_name, v.row_index))  # fmt: skip
                found.setdefault(read.device_id, {})[read.set_name] = StoredSet(read, tuple(mine))
        return found

    def replace_set(
        self, read: SetRead, values: Sequence[SetValue], *, source: str
    ) -> tuple[ValueChange, ...]:
        """Store a read of one set on one device; see ``InventoryValueRepository``.

        Args:
            read: The read.
            values: What it read.
            source: What read it.

        Returns:
            tuple[ValueChange, ...]: The changes appended to the history.

        Raises:
            ValidationError: If a value is of another device or set, or too many.
        """
        old = self.sets([read.device_id], [read.set_name]).get(read.device_id, {})
        stored = old.get(read.set_name)
        before = stored.values if stored else ()
        after, found = apply_read(stored is None, before, read, values, source)
        self._tx.put("inventory_read", _Row(_row_key(read.device_id, read.set_name), read), None)
        for value in before:
            self._tx.delete("inventory_value", _value_key(value))
        for value in after:
            self._tx.put("inventory_value", _Row(_value_key(value), value), None)
        for change in found:
            self._tx.put("inventory_change", change, None)
        for change in self._changes(read.device_id)[MAX_CHANGES_PER_DEVICE:]:
            self._tx.delete("inventory_change", change.id)
        return found

    def drop_set(self, device_id: DeviceId, set_name: str) -> None:
        """Remove a set from a device; see ``InventoryValueRepository``.

        Args:
            device_id: The device.
            set_name: The set.

        Returns:
            None

        Raises:
            None
        """
        stored = self.sets([device_id], [set_name]).get(device_id, {}).get(set_name)
        if stored is None:
            return
        for value in stored.values:
            self._tx.delete("inventory_value", _value_key(value))
        self._tx.delete("inventory_read", _row_key(device_id, set_name))

    def _changes(self, device_id: DeviceId) -> list[ValueChange]:
        """Return a device's changes, newest first.

        Args:
            device_id: The device.

        Returns:
            list[ValueChange]: The changes.

        Raises:
            None
        """
        mine = [c for c in self._tx.records("inventory_change") if c.device_id == device_id]
        return sorted(mine, key=lambda c: (to_epoch_us(c.changed_at), c.id.int), reverse=True)

    def history(
        self, device_id: DeviceId, *, limit: int = MAX_CHANGES_PER_DEVICE
    ) -> tuple[ValueChange, ...]:
        """Return a device's changes, newest first; see ``InventoryValueRepository``.

        Args:
            device_id: The device.
            limit: Most changes, 1 to ``MAX_CHANGES_PER_DEVICE``.

        Returns:
            tuple[ValueChange, ...]: The changes.

        Raises:
            ValidationError: For a limit out of range.
        """
        if not 1 <= limit <= MAX_CHANGES_PER_DEVICE:
            raise ValidationError(f"limit must be 1 to {MAX_CHANGES_PER_DEVICE}", field="limit")
        return tuple(self._changes(device_id)[:limit])


def _value_key(value: SetValue) -> UUID:
    """Derive a value's staging key.

    Args:
        value: The value.

    Returns:
        UUID: The key of its device, set, object and row.

    Raises:
        None
    """
    return _row_key(value.device_id, value.set_name, value.object_name, value.row_index)
