"""What keeps a process's copy of the inventory true, over SQLite (E.61 #22).

A version only grows, and no record is ever deleted, so an interface whose version is the
one in the copy is the one in the copy, and only the others are decoded. One thing breaks
that rule: a demoted primary's resync puts the new primary's records in the place of its
own (``replica_replace``), and two edits made apart can carry the same version. It drops the
guard triggers for that and creates them again, which moves SQLite's ``schema_version``,
and so ``InventoryStamp.replaced``.

Dependencies:
    vakr.adapters.sqlite.metadata.reader, reviews, transaction: Records, counter, queries.

Safety:
    Read-only. Fixed statements with bound values; one read of rows by key names at most
    ``_CHUNK`` of them.

Example:
    >>> uow.inventory_copy.stamp().counter  # doctest: +SKIP
    0
"""

from collections.abc import Hashable, Mapping, Sequence
from itertools import batched

from vakr.adapters.sqlite.encoding import blob_to_uuid
from vakr.adapters.sqlite.metadata.reader import SqliteReader
from vakr.adapters.sqlite.metadata.reviews import change_counter
from vakr.adapters.sqlite.metadata.specs_interface import INTERFACE
from vakr.adapters.sqlite.metadata.transaction import SqliteTransaction
from vakr.domain.enums import InterfaceLifecycle
from vakr.domain.errors import ValidationError
from vakr.domain.ids import DeviceId, InterfaceId
from vakr.domain.interfaces import Interface
from vakr.ports.metadata.filters import InterfaceFilter
from vakr.ports.metadata.inventory_copy import InventoryStamp
from vakr.ports.metadata.inventory_values import MAX_DEVICES_PER_READ

_ORDER = "ORDER BY device_id, if_name, id LIMIT ?"
_VERSIONS = f"SELECT id, version FROM interface {_ORDER}"  # noqa: S608  # a constant
_COUNTS = (
    "SELECT device_id, sum(lifecycle = ?) AS active, count(*) AS total FROM ("  # noqa: S608
    f"SELECT device_id, lifecycle FROM interface WHERE lifecycle <> ? {_ORDER}"
    ") GROUP BY device_id"
)
_HOW_MANY = "SELECT count(*) FROM interface WHERE lifecycle <> ?"
_READS = ("SELECT device_id, set_name, read_at, outcome, unsupported, failed FROM inventory_read "
          "WHERE device_id IN ({}) AND set_name IN ({}) ORDER BY device_id, set_name")  # fmt: skip
_CHUNK = 500
"""Interfaces read by key in one query."""


class SqliteInventoryCopyReader:
    """The stamp, the changed interfaces, and the counts, in one unit of work."""

    def __init__(self, tx: SqliteTransaction) -> None:
        """Bind to a unit of work's transaction.

        Args:
            tx: The transaction.

        Returns:
            None

        Raises:
            None
        """
        self._tx = tx
        self._records: SqliteReader[Interface, InterfaceId, InterfaceFilter] = SqliteReader(
            tx, INTERFACE
        )

    def stamp(self) -> InventoryStamp:
        """Return the inventory's stamp; see ``InventoryCopyReader``.

        Args:
            None

        Returns:
            InventoryStamp: The stamp.

        Raises:
            StorageError: If the database cannot be read.
        """
        replaced = int(self._tx.query("PRAGMA schema_version")[0][0])
        return InventoryStamp(change_counter(self._tx), replaced)

    def interfaces(self, held: Sequence[Interface], limit: int
                   ) -> tuple[tuple[Interface, ...], bool]:  # fmt: skip
        """Return the interfaces, decoding those that changed; see ``InventoryCopyReader``.

        Args:
            held: What the caller read before.
            limit: Most interfaces.

        Returns:
            tuple[tuple[Interface, ...], bool]: The interfaces, and True when more exist.

        Raises:
            StorageError: If the database cannot be read, or a row is damaged.
        """
        rows = [(r[0], r[1]) for r in self._tx.query(_VERSIONS, (limit + 1,))]
        wanted, known = rows[:limit], {i.id.bytes: i for i in held}
        changed = [key for key, version in wanted
                   if (i := known.get(key)) is None or i.version != version]  # fmt: skip
        for chunk in batched(changed, _CHUNK, strict=False):
            known |= self._records.by_keys(chunk)
        return tuple(known[key] for key, _ in wanted), len(rows) > limit

    def interface_counts(self, limit: int) -> tuple[dict[DeviceId, tuple[int, int]], bool]:
        """Count each device's interfaces; see ``InventoryCopyReader``.

        Args:
            limit: Most interfaces to count.

        Returns:
            tuple[dict[DeviceId, tuple[int, int]], bool]: ``(active, total)`` by device, and
            True when there were more.

        Raises:
            StorageError: If the database cannot be read.
        """
        retired, active = InterfaceLifecycle.RETIRED.value, InterfaceLifecycle.ACTIVE.value
        more = int(self._tx.query(_HOW_MANY, (retired,))[0][0]) > limit
        rows = self._tx.query(_COUNTS, (active, retired, limit))
        return {DeviceId(blob_to_uuid(r["device_id"])): (r["active"], r["total"])
                for r in rows}, more  # fmt: skip

    def set_stamps(
        self, device_ids: Sequence[DeviceId], set_names: Sequence[str]
    ) -> Mapping[DeviceId, Hashable]:
        """Return the last reads of some devices' sets; see ``InventoryCopyReader``.

        A read replaces a set whole, in one transaction, so its time and its outcome tell
        one state of the set from another.

        Args:
            device_ids: 0 to ``MAX_DEVICES_PER_READ`` devices.
            set_names: The object sets that count.

        Returns:
            Mapping[DeviceId, Hashable]: A stamp for each device with a read.

        Raises:
            ValidationError: For too many devices.
            StorageError: If the database cannot be read.
        """
        if len(device_ids) > MAX_DEVICES_PER_READ:
            raise ValidationError(f"read at most {MAX_DEVICES_PER_READ} devices at once",
                                  field="device_ids")  # fmt: skip
        if not device_ids or not set_names:
            return {}
        marks = (", ".join("?" * len(asked)) for asked in (device_ids, set_names))
        keys = {d.bytes: d for d in device_ids}
        found: dict[DeviceId, tuple[object, ...]] = {}
        for r in self._tx.query(_READS.format(*marks), (*keys, *set_names)):
            key = keys[r[0]]
            found[key] = (*found.get(key, ()), *r[1:])
        return found
