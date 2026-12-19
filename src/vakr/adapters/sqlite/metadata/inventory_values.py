"""Object-set values in SQLite: current values, last reads and history (ADR-038, META-001).

Three tables of metadata schema 18: ``inventory_read`` (the last read of each set on each
device, with the device's address and key when it began), ``inventory_value`` (the current
values) and ``inventory_change`` (the history, the newest ``MAX_CHANGES_PER_DEVICE`` of each
device). All three replicate to the peer (``replica_set.TABLES``); ``set_changes`` has the rules.

Dependencies:
    vakr.adapters.sqlite.encoding, metadata.transaction: Values and the transaction.
    vakr.domain: The stored records and their rules.

Safety:
    Every value is bound; table and column names are constants.

Example:
    >>> uow.inventory_values.sets([device_id], ["entity-physical"])  # doctest: +SKIP
"""

import sqlite3
from collections.abc import Callable, Sequence

from vakr.adapters.sqlite.encoding import (
    blob_to_uuid,
    decode_time,
    encode_time,
    optional_blob,
    optional_uuid,
)
from vakr.adapters.sqlite.metadata.transaction import SqliteTransaction
from vakr.domain.errors import StorageError, ValidationError
from vakr.domain.ids import DeviceId, ValueChangeId
from vakr.domain.object_sets import MAX_CHANGES_PER_DEVICE
from vakr.domain.set_changes import apply_read
from vakr.domain.set_values import ReadOutcome, SetRead, SetValue, StoredSet, ValueChange
from vakr.ports.metadata.inventory_values import MAX_DEVICES_PER_READ

_VALUE = "device_id, set_name, object_name, row_index, value, since"
_CHANGE = ("id, device_id, set_name, object_name, row_index, old_value, new_value, source, "
           "changed_at")  # fmt: skip
_READ = "device_id, set_name, read_at, outcome, unsupported, failed, poll_address, hid"
_CHUNK = 500
"""Rows of one multi-row insert: 3,000 bound values, well inside SQLite's limit."""


def _marks(count: int) -> str:
    """Return ``?, ?, ...`` for a list of bound values.

    Args:
        count: How many.

    Returns:
        str: The placeholders.

    Raises:
        None
    """
    return ", ".join("?" * count)


def _valid[T](build: Callable[[], T], what: str) -> T:
    """Build a record from a row, as a storage error when it is no longer valid.

    Args:
        build: Builds the record.
        what: The record's kind, for the error.

    Returns:
        T: The record.

    Raises:
        StorageError: If a stored value breaks a domain rule.
    """
    try:
        return build()
    except ValueError:
        raise StorageError(f"a stored {what} is not valid", retryable=False) from None


def _device(r: sqlite3.Row) -> DeviceId:
    """Read a row's device.

    Args:
        r: The row.

    Returns:
        DeviceId: The device.

    Raises:
        StorageError: If the ID is not valid.
    """
    return DeviceId(blob_to_uuid(r["device_id"]))


def _read(r: sqlite3.Row) -> SetRead:
    """Decode a read row.

    Args:
        r: The row.

    Returns:
        SetRead: The read.

    Raises:
        StorageError: If the row is not valid.
    """
    return _valid(lambda: SetRead(_device(r), r["set_name"], decode_time(r["read_at"]),
                                  ReadOutcome(r["outcome"]), tuple(r["unsupported"].split()),
                                  tuple(r["failed"].split()), r["poll_address"],
                                  optional_uuid(r["hid"])), "set read")  # fmt: skip


def _value(r: sqlite3.Row) -> SetValue:
    """Decode a value row.

    Args:
        r: The row.

    Returns:
        SetValue: The value.

    Raises:
        StorageError: If the row is not valid.
    """
    return _valid(lambda: SetValue(_device(r), r["set_name"], r["object_name"], r["row_index"],
                                   r["value"], decode_time(r["since"])), "set value")  # fmt: skip


def _change(r: sqlite3.Row) -> ValueChange:
    """Decode a history row.

    Args:
        r: The row.

    Returns:
        ValueChange: The change.

    Raises:
        StorageError: If the row is not valid.
    """
    return _valid(lambda: ValueChange(
        ValueChangeId(blob_to_uuid(r["id"])), _device(r), r["set_name"], r["object_name"],
        r["row_index"], r["old_value"], r["new_value"], r["source"],
        decode_time(r["changed_at"])), "value change")  # fmt: skip


class SqliteInventoryValueRepository:
    """Object-set values in one unit of work."""

    def __init__(self, tx: SqliteTransaction) -> None:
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
            StorageError: If the store cannot be read.
        """
        if len(device_ids) > MAX_DEVICES_PER_READ:
            raise ValidationError(f"read at most {MAX_DEVICES_PER_READ} devices at once",
                                  field="device_ids")  # fmt: skip
        if not device_ids or set_names == []:
            return {}
        where = f"device_id IN ({_marks(len(device_ids))})"
        params: tuple[object, ...] = tuple(d.bytes for d in device_ids)
        if set_names is not None:
            where += f" AND set_name IN ({_marks(len(set_names))})"
            params += tuple(set_names)
        reads = self._tx.query(f"SELECT {_READ} FROM inventory_read WHERE {where}", params)  # noqa: S608
        order = "ORDER BY device_id, set_name, object_name, row_index"
        rows = self._tx.query(f"SELECT {_VALUE} FROM inventory_value WHERE {where} {order}", params)  # noqa: S608
        values: dict[tuple[DeviceId, str], list[SetValue]] = {}
        for value in map(_value, rows):
            values.setdefault((value.device_id, value.set_name), []).append(value)
        found: dict[DeviceId, dict[str, StoredSet]] = {}
        for read in map(_read, reads):
            stored = StoredSet(read, tuple(values.get((read.device_id, read.set_name), ())))
            found.setdefault(read.device_id, {})[read.set_name] = stored
        return found

    def replace_set(self, read: SetRead, values: Sequence[SetValue], *,
                    source: str) -> tuple[ValueChange, ...]:  # fmt: skip
        """Store a read of one set on one device; see ``InventoryValueRepository``.

        Args:
            read: The read.
            values: What it read.
            source: What read it.

        Returns:
            tuple[ValueChange, ...]: The changes appended to the history.

        Raises:
            ValidationError: If a value is of another device or set, or too many.
            StorageError: If the store cannot be written.
        """
        self._tx.begin_write()
        before = self.sets([read.device_id], [read.set_name]).get(read.device_id, {})
        old = before.get(read.set_name)
        after, found = apply_read(old is None, old.values if old else (), read, values, source)
        key = (read.device_id.bytes, read.set_name)
        self._tx.execute(
            f"INSERT INTO inventory_read ({_READ}) VALUES ({_marks(8)}) "  # noqa: S608
            "ON CONFLICT (device_id, set_name) DO UPDATE SET read_at = excluded.read_at, "
            "outcome = excluded.outcome, unsupported = excluded.unsupported, "
            "failed = excluded.failed, poll_address = excluded.poll_address, hid = excluded.hid",
            (*key, encode_time(read.read_at), read.outcome.value, " ".join(read.unsupported),
             " ".join(read.failed), read.poll_address, optional_blob(read.hid)))  # fmt: skip
        self._tx.execute("DELETE FROM inventory_value WHERE device_id = ? AND set_name = ?", key)
        for start in range(0, len(after), _CHUNK):
            chunk = after[start : start + _CHUNK]
            rows = ", ".join(f"({_marks(6)})" for _ in chunk)
            params = tuple(x for v in chunk for x in (
                *key, v.object_name, v.row_index, v.value, encode_time(v.since)))  # fmt: skip
            self._tx.execute(f"INSERT INTO inventory_value ({_VALUE}) VALUES {rows}", params)  # noqa: S608
        for c in found:
            self._tx.execute(
                f"INSERT INTO inventory_change ({_CHANGE}) VALUES ({_marks(9)})",  # noqa: S608
                (c.id.bytes, *key, c.object_name, c.row_index, c.old_value, c.new_value,
                 c.source, encode_time(c.changed_at)))  # fmt: skip
        if found:
            self._prune(read.device_id)
        return found

    def drop_set(self, device_id: DeviceId, set_name: str) -> None:
        """Remove a set from a device; see ``InventoryValueRepository``.

        Args:
            device_id: The device.
            set_name: The set.

        Returns:
            None

        Raises:
            StorageError: If the store cannot be written.
        """
        self._tx.begin_write()
        for table in ("inventory_value", "inventory_read"):  # the values point at the read
            self._tx.execute(f"DELETE FROM {table} WHERE device_id = ? AND set_name = ?",  # noqa: S608
                             (device_id.bytes, set_name))  # fmt: skip

    def _prune(self, device_id: DeviceId) -> None:
        """Keep a device's newest ``MAX_CHANGES_PER_DEVICE`` changes (E.46).

        Args:
            device_id: The device.

        Returns:
            None

        Raises:
            StorageError: If the store cannot be written.
        """
        self._tx.execute(
            "DELETE FROM inventory_change WHERE device_id = ? AND id NOT IN (SELECT id FROM "
            "inventory_change WHERE device_id = ? ORDER BY changed_at DESC, id DESC LIMIT ?)",
            (device_id.bytes, device_id.bytes, MAX_CHANGES_PER_DEVICE))  # fmt: skip

    def history(self, device_id: DeviceId, *,
                limit: int = MAX_CHANGES_PER_DEVICE) -> tuple[ValueChange, ...]:  # fmt: skip
        """Return a device's changes, newest first; see ``InventoryValueRepository``.

        Args:
            device_id: The device.
            limit: Most changes, 1 to ``MAX_CHANGES_PER_DEVICE``.

        Returns:
            tuple[ValueChange, ...]: The changes.

        Raises:
            ValidationError: For a limit out of range.
            StorageError: If the store cannot be read.
        """
        if not 1 <= limit <= MAX_CHANGES_PER_DEVICE:
            raise ValidationError(f"limit must be 1 to {MAX_CHANGES_PER_DEVICE}", field="limit")
        rows = self._tx.query(f"SELECT {_CHANGE} FROM inventory_change WHERE device_id = ? "  # noqa: S608
                              "ORDER BY changed_at DESC, id DESC LIMIT ?",
                              (device_id.bytes, limit))  # fmt: skip
        return tuple(map(_change, rows))
